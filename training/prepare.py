"""Select a small distributed singing dataset and extract local RVC features."""
import os,sys,json,time,subprocess
from pathlib import Path
ROOT=Path(os.environ['RVC_ROOT']);RUN=Path(os.environ['VOICE_RUN'])
sys.path.insert(0,str(ROOT/'rvc'))
import numpy as np
import torch
import soundfile as sf
import faiss
from scipy.signal import butter,sosfiltfilt
original_load=torch.load
def restricted_load(*args,**kwargs):
 kwargs['weights_only']=True
 return original_load(*args,**kwargs)
torch.load=restricted_load
torch.set_num_threads(6);torch.set_num_interop_threads(1);faiss.omp_set_num_threads(6)
from infer.hubert import load_hubert_model,extract_hubert_features,hubert_audio_requires_normalization
from infer.rmvpe import RMVPE
t0=time.monotonic()
subprocess.run([os.environ.get('LMS_FFMPEG','/usr/bin/ffmpeg'),'-nostdin','-v','error','-y','-i',str(RUN/'source-input.wav'),'-ac','1','-ar','32000','-c:a','pcm_f32le',str(RUN/'source32.wav')],check=True)
audio,sr=sf.read(RUN/'source32.wav',dtype='float32');duration=len(audio)/sr
holdout=(min(310.,max(0,duration-18)),min(322.,duration))
sf.write(RUN/'target-reference.wav',audio[int(holdout[0]*sr):int(holdout[1]*sr)],sr,subtype='PCM_16')
audio=sosfiltfilt(butter(5,48,fs=sr,btype='highpass',output='sos'),audio).astype('float32')
candidates=[]
for start in np.arange(1,duration-3,3.5):
 if start < holdout[1] and start+3 > holdout[0]:continue
 clip=audio[int(start*sr):int((start+3)*sr)]
 rms=float(np.sqrt(np.mean(clip*clip)))
 if rms>.006:candidates.append((float(start),rms))
selected=[]
for bin_id in range(30):
 options=[p for p in candidates if int(p[0]/duration*30)==bin_id]
 if options:selected.append(max(options,key=lambda p:p[1]))
remaining=sorted([p for p in candidates if p not in selected],key=lambda p:p[1],reverse=True)
selected=(selected+remaining)[:30];selected.sort()
if len(selected)<8:raise RuntimeError('Not enough active audio for this test dataset')
exp=RUN/'work/logs/test';exp.mkdir(parents=True,exist_ok=True)
for name in ['audio','features','pitch','pitchf']:(exp/name).mkdir(exist_ok=True)
hubert=load_hubert_model('cpu',False);normalize=hubert_audio_requires_normalization()
rmvpe=RMVPE(str(ROOT/'models/rmvpe.pt'),is_half=False,device='cpu')
rows=[];segments=[];all_features=[]
from scipy.signal import resample_poly
with torch.inference_mode():
 for number,(start,rms) in enumerate(selected):
  clip=audio[int(start*sr):int((start+3)*sr)].copy()
  peak=float(np.max(np.abs(clip)));clip=clip/max(peak,.01)*.85
  a16=resample_poly(clip,1,2).astype('float32')
  f0=np.asarray(rmvpe.infer_from_audio(a16,thred=.03))
  voiced=f0>0
  if voiced.mean()<.15:
   print('SKIP mostly unvoiced',start,flush=True);continue
  f0[~voiced]=np.interp(np.where(~voiced)[0],np.where(voiced)[0],f0[voiced])
  mel=1127*np.log(1+f0/700);lo=1127*np.log(1+50/700);hi=1127*np.log(1+1100/700)
  coarse=np.rint(np.clip((mel-lo)*254/(hi-lo)+1,1,255)).astype('int64')
  tensor=torch.from_numpy(a16).unsqueeze(0)
  if normalize:tensor=torch.nn.functional.layer_norm(tensor,tensor.shape)
  features=extract_hubert_features(hubert,tensor,'v2').squeeze(0).float().numpy()
  assert np.isfinite(features).all() and features.shape[1]==768
  stem=f'{number:03d}'
  wav=exp/'audio'/f'{stem}.wav';feat=exp/'features'/f'{stem}.npy';pitch=exp/'pitch'/f'{stem}.npy';pitchf=exp/'pitchf'/f'{stem}.npy'
  sf.write(wav,clip,sr,subtype='FLOAT');np.save(feat,features);np.save(pitch,coarse);np.save(pitchf,f0.astype('float32'))
  rows.append('|'.join(map(str,[wav,feat,pitch,pitchf,0])))
  all_features.append(features)
  segments.append({'start_seconds':start,'seconds':len(clip)/sr,'voiced_fraction':float(voiced.mean()),'source_rms':rms})
  print('FEATURES',len(rows),'/',len(selected),'source',round(start,1),'voiced',round(float(voiced.mean()),2),flush=True)
if len(rows)<8:raise RuntimeError('Too few voiced clips after pitch analysis')
(exp/'filelist.txt').write_text('\n'.join(rows)+'\n')
config=json.loads((ROOT/'rvc/configs/v2/32k.json').read_text())
epochs=int(os.environ.get('VOICE_TRAIN_EPOCHS','5'))
assert 2<=epochs<=24
config['train'].update(epochs=epochs,batch_size=1,log_interval=5)
config['model']['spk_embed_dim']=1
(exp/'config.json').write_text(json.dumps(config,indent=2))
features=np.concatenate(all_features).astype('float32');index=faiss.IndexFlatL2(768);index.add(features)
(RUN/'models/voice-test-v1.index').write_bytes(faiss.serialize_index(index).tobytes())
report={'clips':len(rows),'training_audio_seconds':sum(p['seconds'] for p in segments),'segments':segments,'holdout_seconds':list(holdout),'feature_frames':len(features),'index':'IndexFlatL2','seconds':time.monotonic()-t0}
(RUN/'dataset-report.json').write_text(json.dumps(report,indent=2));print('DATASET READY',json.dumps(report),flush=True)
