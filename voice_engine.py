"""Local singing conversion adapter. Run only inside the isolated job worker."""
import os,sys,json,time,hashlib,socket,gc
from pathlib import Path
JOB=Path(os.environ['LMS_JOB']);ROOT=Path(os.environ['LMS_RVC_ROOT'])
if os.name=='nt':
 from windows_security import offline_check
 protection=offline_check();interfaces=protection['interfaces'];error=protection['outbound_connect_errno']
else:
 interfaces=socket.if_nameindex()
 with socket.socket() as sock:
  sock.settimeout(1);error=sock.connect_ex(('1.1.1.1',443))
 assert all(name=='lo' for _,name in interfaces) and error==101
import numpy as np
import soundfile as sf
import torch
import faiss
from scipy.signal import resample_poly
from math import gcd
from types import SimpleNamespace
torch.set_num_threads(6);torch.set_num_interop_threads(1);faiss.omp_set_num_threads(6)
request=json.loads((JOB/'request.json').read_text())
source_path=JOB/('original.wav' if request['vocal_mode']=='convert' else 'production0.wav')
audio,sr=sf.read(source_path,dtype='float32',always_2d=True)
started=time.monotonic()
def resample(audio,old,new,axis=0):
 factor=gcd(old,new)
 return resample_poly(audio,new//factor,old//factor,axis=axis).astype('float32')
if request.get('dry_vocal',False) and request['vocal_mode']=='convert':
 print('VOICE: dry vocal input',flush=True)
 vocals=audio.mean(axis=1);backing=np.zeros_like(audio);mix_rate=sr
else:
 print('VOICE: separating singing and backing',flush=True)
 repo=Path(os.environ['LMS_DEMUCS_REPO']);weights=repo/'955717e8-8726e21a.th'
 expected='8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4'
 if hashlib.file_digest(weights.open('rb'),'sha256').hexdigest()!=expected:
  raise RuntimeError('The local Demucs weights do not match the verified release. No remote model was requested.')
 from demucs.pretrained import get_model
 from demucs.apply import apply_model
 model=get_model('955717e8',repo=repo).to('cpu').eval();mix_rate=model.samplerate
 mix=resample(audio,sr,mix_rate).T
 tensor=torch.from_numpy(mix);mean=tensor.mean();std=tensor.std().clamp(min=1e-6)
 with torch.inference_mode():
  stems=apply_model(model,((tensor-mean)/std)[None],device='cpu',shifts=0,split=True,overlap=.25,progress=True,num_workers=0)[0]*std
 vocal_stereo=stems[model.sources.index('vocals')].numpy().T
 backing=mix.T-vocal_stereo;vocals=vocal_stereo.mean(axis=1)
 del stems,model,tensor;gc.collect()
 rms=float(np.sqrt(np.mean(vocals**2)));mix_rms=float(np.sqrt(np.mean(mix**2)))
 if rms<.001 or rms/max(mix_rms,1e-8)<.03:
  raise RuntimeError('No clear singing was found in this section. Try an excerpt with audible vocals or a longer preview.')
sf.write(JOB/'guide-vocals.wav',vocals,mix_rate,subtype='PCM_16')
sf.write(JOB/'backing.wav',backing,mix_rate,subtype='PCM_16')
print('VOICE: converting with the selected local model',flush=True)
sys.path.insert(0,str(ROOT/'rvc'))
original_load=torch.load
def restricted_load(*args,**kwargs):
 kwargs['weights_only']=True
 return original_load(*args,**kwargs)
torch.load=restricted_load
from infer.module.models import SynthesizerTrnMs768NSFsid
from infer.hubert import load_hubert_model
from infer.vc.pipeline import Pipeline
from infer.rmvpe import RMVPE
checkpoint=torch.load(JOB/'voice.pth',map_location='cpu')
if checkpoint.get('version')!='v2' or checkpoint.get('f0')!=1:
 raise ValueError('Select a pitch-guided RVC v2 model. This version does not support other model formats.')
params=list(checkpoint['config']);params[-3]=checkpoint['weight']['emb_g.weight'].shape[0]
rate=params[-1]
if rate not in [32000,40000,48000]:raise ValueError('Unsupported RVC output sample rate')
net=SynthesizerTrnMs768NSFsid(*params,is_half=False);del net.enc_q
missing=net.load_state_dict(checkpoint['weight'],strict=False)
if missing.missing_keys:raise ValueError('Incomplete voice model weights')
net=net.eval().float().to('cpu');hubert=load_hubert_model('cpu',False)
pipe=Pipeline(rate,SimpleNamespace(x_pad=1,x_query=6,x_center=38,x_max=41,is_half=False,device='cpu'))
pipe.model_rmvpe=RMVPE(str(ROOT/'models/rmvpe.pt'),is_half=False,device='cpu')
reduce_artifacts=request.get('reduce_voice_artifacts',False)
# Retain the track for a later optional cleanup, even with no pitch repair.
from pitch_smoothing import SmoothPitchTracker
pipe.model_rmvpe=SmoothPitchTracker(pipe.model_rmvpe,JOB,reduce_artifacts=reduce_artifacts,apply_smoothing=request.get('smooth_pitch_slips',False) or reduce_artifacts)
if reduce_artifacts:
 from artifact_reduction import install_voicing_aware_pitch,INDEX_RATE,PROTECT
 install_voicing_aware_pitch(pipe,pipe.model_rmvpe)
index_rate=INDEX_RATE if reduce_artifacts else .75
protect=PROTECT if reduce_artifacts else .33
v16=resample(vocals,mix_rate,16000);timings=[0.,0.,0.]
# Identical synthesis noise allows meaningful optional-processing comparisons.
torch.manual_seed(1234);np.random.seed(1234)
index=str(JOB/'voice.index') if (JOB/'voice.index').exists() else ''
with torch.inference_mode():
 converted=pipe.pipeline(hubert,net,0,v16,timings,int(request.get('voice_pitch',0)),'rmvpe',index,index_rate if index else 0.,1,rate,0,.25,'v2',protect)
converted=converted.astype('float32')/32768
sf.write(JOB/'converted-vocals.wav',converted,rate,subtype='PCM_16')
print('VOICE: combining the converted singing and backing',flush=True)
vocal=resample(converted,rate,mix_rate)
vocal=np.pad(vocal,(0,max(0,len(backing)-len(vocal))))[:len(backing)]
original_rms=float(np.sqrt(np.mean(vocals**2)));converted_rms=float(np.sqrt(np.mean(vocal**2)))
if converted_rms<1e-5:raise RuntimeError('Voice conversion produced silent audio')
gain=min(original_rms/converted_rms,2.)
mixed=backing+vocal[:,None]*gain
peak=float(np.max(np.abs(mixed)));output_gain=min(1.,.97/max(peak,1e-9))
cleanup_report={'enabled':False}
mixed*=output_gain
mixed=resample(mixed,mix_rate,48000)
sf.write(JOB/'production-voiced.wav',mixed,48000,subtype='PCM_16')
report={'status':'complete','elapsed_seconds':time.monotonic()-started,'voice_model_sha256':hashlib.file_digest((JOB/'voice.pth').open('rb'),'sha256').hexdigest(),'voice_model_info':str(checkpoint.get('info','')),'voice_pitch_semitones':int(request.get('voice_pitch',0)),'restricted_weights_loader':True,'final_cleanup':cleanup_report,'artifact_reduction':{'enabled':reduce_artifacts,'index_rate':index_rate if index else 0.,'protect':protect,'restore_unvoiced':reduce_artifacts},'pitch_smoothing':getattr(pipe.model_rmvpe,'metrics',None) or {'enabled':False},'voice_gain':gain,'output_gain':output_gain,'mode':request['vocal_mode'],'input_duration_seconds':len(audio)/sr,'output_duration_seconds':len(mixed)/48000,'offline':{'interfaces':interfaces,'outbound_connect_errno':error}}
(JOB/'voice-report.json').write_text(json.dumps(report,indent=2));print('VOICE: complete',flush=True)
