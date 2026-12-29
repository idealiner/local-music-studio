import os,sys,time,json
from pathlib import Path
ROOT=Path(os.environ['RVC_ROOT']);RUN=Path(os.environ['VOICE_RUN'])
sys.path.insert(0,str(ROOT/'rvc'))
import numpy as np
import torch
import soundfile as sf
import faiss
from types import SimpleNamespace
original_load=torch.load
def restricted_load(*args,**kwargs):
 kwargs['weights_only']=True
 return original_load(*args,**kwargs)
torch.load=restricted_load
torch.set_num_threads(6);torch.set_num_interop_threads(1);faiss.omp_set_num_threads(6)
from infer.module.models import SynthesizerTrnMs768NSFsid
from infer.hubert import load_hubert_model
from infer.vc.pipeline import Pipeline
from infer.rmvpe import RMVPE
started=time.monotonic()
checkpoint=torch.load(RUN/'models/voice-test-v1.pth',map_location='cpu')
assert checkpoint['training_batches']>0
params=list(checkpoint['config']);params[-3]=checkpoint['weight']['emb_g.weight'].shape[0];rate=params[-1]
net=SynthesizerTrnMs768NSFsid(*params,is_half=False);del net.enc_q
assert not net.load_state_dict(checkpoint['weight'],strict=False).missing_keys
net=net.eval().float().to('cpu');hubert=load_hubert_model('cpu',False)
pipe=Pipeline(rate,SimpleNamespace(x_pad=1,x_query=6,x_center=38,x_max=41,is_half=False,device='cpu'))
pipe.model_rmvpe=RMVPE(str(ROOT/'models/rmvpe.pt'),is_half=False,device='cpu')
import subprocess
subprocess.run([os.environ.get('LMS_FFMPEG','/usr/bin/ffmpeg'),'-nostdin','-v','error','-y','-i',os.environ['VOICE_TEST_INPUT'],'-t','12','-ac','1','-ar','16000',str(RUN/'test16.wav')],check=True)
source,sr=sf.read(RUN/'test16.wav',dtype='float32');assert sr==16000 and source.ndim==1
torch.manual_seed(1234);np.random.seed(1234);timings=[0.,0.,0.]
t=time.monotonic()
with torch.inference_mode():
 converted=pipe.pipeline(hubert,net,0,source.copy(),timings,0,'rmvpe',str(RUN/'models/voice-test-v1.index'),.75,1,rate,0,.25,'v2',.33)
seconds=time.monotonic()-t
assert np.isfinite(converted).all() and len(converted)/rate>11.5
sf.write(RUN/'converted-test-raw.wav',converted,rate,subtype='PCM_16')
sf.write(RUN/'public-test-input.wav',source,sr,subtype='PCM_16')
for name,audio,sample_rate in [('listen-source.wav',source,sr),('listen-test-model.wav',converted.astype('float32')/32768,rate)]:
 rms=float(np.sqrt(np.mean(audio.astype('float64')**2)))
 if rms<1e-5:raise RuntimeError('Silent conversion test output')
 gain=min(.1/rms,.97/max(float(np.max(np.abs(audio))),1e-9))
 sf.write(RUN/name,audio*gain,sample_rate,subtype='PCM_16')
report={'public_test_input':'Separate user-selected singing test input','conversion_seconds':seconds,'total_inference_process_seconds':time.monotonic()-started,'output_seconds':len(converted)/rate,'sample_rate':rate,'trained_batches':checkpoint['training_batches'],'pitch_shift_semitones':0,'index_rate':.75,'timings':timings}
(RUN/'inference-report.json').write_text(json.dumps(report,indent=2));print('INFERENCE COMPLETE',json.dumps(report),flush=True)
