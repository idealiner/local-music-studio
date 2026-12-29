"""Isolated finishing pass over cached vocal audio. Does not load any voice model."""
import os,json,socket,time
from pathlib import Path
from math import gcd
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from final_cleanup import cleanup_vocal
job=Path(os.environ['LMS_JOB']);base=Path(os.environ.get('LMS_CLEANUP_SOURCE','/tmp/cleanup-source'))
if os.name=='nt':
 from windows_security import offline_check
 offline_check()
else:
 if any(n!='lo' for _,n in socket.if_nameindex()):raise RuntimeError('Offline protection is required.')
 with socket.socket() as s:
  if s.connect_ex(('1.1.1.1',443))!=101:raise RuntimeError('Offline protection could not be verified.')
start=time.monotonic()
request=json.loads((job/'request.json').read_text());old=json.loads((base/'report.json').read_text())
voice=old['voice'];vocal,rate=sf.read(base/'converted-vocals.wav',dtype='float32')
reference,sr=sf.read(base/'guide-vocals.wav',dtype='float32')
if reference.ndim!=1 or vocal.ndim!=1:raise ValueError('Cached vocal stems must be mono.')
d=gcd(rate,sr);vocal=resample_poly(vocal,sr//d,rate//d).astype('float32')
vocal=np.pad(vocal,(0,max(0,len(reference)-len(vocal))))[:len(reference)]
frames=int(np.ceil(len(vocal)/sr*100))
with np.load(base/'pitch-tracks.npz',allow_pickle=False) as tracks:
 expected=tracks['smoothed'][100:100+frames]*2**(int(request.get('voice_pitch',0))/12)
cleaned,metrics,diagnostics=cleanup_vocal(vocal,reference,sr,expected,strength=request.get('cleanup_strength','gentle'))
# Apply only the change in the vocal to the existing master: backing stays intact.
delta=(cleaned-vocal)*voice['voice_gain']*voice['output_gain']
d=gcd(sr,48000);delta=resample_poly(delta,48000//d,sr//d).astype('float32')
original,out_sr=sf.read(base/'result.wav',dtype='float32',always_2d=True)
if out_sr!=48000 or len(delta)!=len(original):raise ValueError('Cached audio is not aligned.')
if voice.get('final_cleanup',{}).get('enabled'):
 # Recover the pre-cleanup mix from older releases that finished inline.
 backing,backing_sr=sf.read(base/'backing.wav',dtype='float32',always_2d=True)
 if backing_sr!=sr or len(backing)!=len(vocal):raise ValueError('Cached backing is not aligned.')
 original=(backing+vocal[:,None]*voice['voice_gain'])*voice['output_gain']
 original=resample_poly(original,48000//d,sr//d,axis=0).astype('float32')
sf.write(job/'before-cleanup.wav',original,48000,subtype='PCM_16')
if request.get('cleanup_strength','gentle')=='gentle' and request.get('dry_vocal') and request['vocal_mode']=='convert' and sr==48000:
 output=original*diagnostics['gain'][:,None]
else:
 output=original+delta[:,None]
 if request.get('dry_vocal') and request['vocal_mode']=='convert' and sr==48000:
  output[diagnostics['gain']==0]=0
if np.max(np.abs(output))>=1:raise ValueError('Cleanup would clip this mix. Use a new conversion with more headroom.')
sf.write(job/'production-voiced.wav',output,48000,subtype='PCM_16')
np.savez_compressed(job/'final-cleanup-tracks.npz',expected_pitch=diagnostics['expected_pitch'],observed_pitch=diagnostics['observed_pitch'],confidence=diagnostics['confidence'])
voice={**voice,'final_cleanup':metrics,'reused_conversion':True,'postprocess_elapsed_seconds':time.monotonic()-start}
(job/'voice-report.json').write_text(json.dumps(voice,indent=2))
print('VOICE: final cleanup complete',flush=True)
