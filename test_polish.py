"""Real DSP regression checks: pitch, frame count, alignment and model bypass."""
import json
import math
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import wave
import numpy as np
import worker
from polish import polish_audio

class PolishOriginal(unittest.TestCase):
 def test_real_audio_preserves_pitch_length_and_alignment(self):
  with tempfile.TemporaryDirectory() as value:
   root=Path(value);source=root/'original.wav';output=root/'polished.wav';sr=48000
   t=np.arange(sr*2)/sr
   audio=.28*np.sin(2*np.pi*220*t)+.05*np.sin(2*np.pi*440*t)
   audio*=np.minimum(1,t*100)*np.minimum(1,(2-t)*100)
   stereo=np.repeat(audio[:,None],2,axis=1)
   with wave.open(str(source),'wb') as f:
    f.setparams((2,2,sr,0,'NONE','none'));f.writeframes((stereo*32767).astype('<i2').tobytes())
   original=source.read_bytes()
   result=polish_audio(source,output,time.monotonic()+30,worker.run_command)
   self.assertEqual(source.read_bytes(),original)
   with wave.open(str(output)) as f:
    self.assertEqual(f.getnframes(),len(t));after=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').reshape(-1,2)[:,0].astype(float)
   spectrum=np.abs(np.fft.rfft(after));hz=np.fft.rfftfreq(len(after),1/sr)
   self.assertEqual(hz[np.argmax(spectrum)],220.)
   self.assertLessEqual(result['loudness_difference_lu'],.3)
   self.assertFalse(result['pitch_shift']);self.assertFalse(result['time_stretch'])
   # A multi-frequency transient avoids ambiguous whole-period tone correlation.
   rng=np.random.default_rng(7);pulse=np.zeros(sr)
   pulse[10000:10200]=rng.normal(0,.1,200);pulse[30000:30400]=rng.normal(0,.1,400)
   with wave.open(str(source),'wb') as f:
    f.setparams((2,2,sr,0,'NONE','none'));f.writeframes((np.repeat(pulse[:,None],2,axis=1)*32767).astype('<i2').tobytes())
   polish_audio(source,output,time.monotonic()+30,worker.run_command)
   with wave.open(str(output)) as f:after=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').reshape(-1,2)[:,0]
   length=len(after)+len(pulse)-1;fft_size=1<<(length-1).bit_length()
   correlation=np.fft.irfft(np.fft.rfft(after,fft_size)*np.fft.rfft(pulse[::-1],fft_size),fft_size)[:length]
   lag=int(np.argmax(correlation))-(len(pulse)-1)
   self.assertLessEqual(abs(lag),1)

 def test_polish_works_without_ai_models_and_rejects_transposition(self):
  with tempfile.TemporaryDirectory() as value:
   root=Path(value);source=root/'source.wav';sr=48000;t=np.arange(sr)/sr
   with wave.open(str(source),'wb') as f:
    f.setparams((2,2,sr,0,'NONE','none'));f.writeframes((np.repeat((.2*np.sin(2*np.pi*220*t))[:,None],2,axis=1)*32767).astype('<i2').tobytes())
   request={'source':str(source),'music_process':'polish','vocal_mode':'instrumental','style':'',
            'preservation':1.,'mode':'preview','limit_seconds':60}
   with self.assertRaises(ValueError):worker.validate_request({**request,'keyscale':'D minor'})
   job=root/'job';job.mkdir();worker.write_json(job/'request.json',request)
   with patch.object(worker,'offline_check',return_value={'interfaces':[(1,'lo')],'outbound_connect_errno':101}),patch.object(worker,'BASE',root/'missing-engine'),patch.object(worker,'native_command',side_effect=AssertionError('AI must not run')):
    self.assertEqual(worker.run_job(job),0)
   report=json.loads((job/'report.json').read_text())
   self.assertTrue(report['original_unchanged']);self.assertEqual(report['music_process'],'polish')
   self.assertTrue((job/'comparison-original.wav').is_file())
   self.assertFalse((job/'production.json').exists())

if __name__=='__main__':unittest.main()
