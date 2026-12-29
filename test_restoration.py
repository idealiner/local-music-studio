"""Stronger restoration tests: clicks, profiled noise, spectral repair, timing."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from final_cleanup import cleanup_vocal
from restoration import remove_clicks,spectral_restore
from cleanup_reuse import CACHE_FILES,cached_cleanup_source
import worker
import test_app

class StrongRestoration(unittest.TestCase):
    def test_regular_harmonic_peaks_are_not_clicks(self):
        sr=48000;t=np.arange(sr)/sr
        x=(.12*np.sin(2*np.pi*1600*t)+.04*np.sin(2*np.pi*3200*t)).astype('float32')
        out,report=remove_clicks(x,sr)
        self.assertEqual(report['changed_samples'],0)
        np.testing.assert_array_equal(out,x)

    def test_click_repair_is_local_and_keeps_timing(self):
        sr=16000;t=np.arange(sr*2)/sr;x=(.1*np.sin(2*np.pi*220*t)).astype('float32')
        bad=x.copy();bad[16000]=.9
        out,report=remove_clicks(bad,sr)
        self.assertGreater(len(report['events']),0);self.assertLess(abs(out[16000]),.15)
        self.assertEqual(len(out),len(x));np.testing.assert_array_equal(out[:15990],bad[:15990])
        np.testing.assert_array_equal(out[16010:],bad[16010:])

    def test_profiled_noise_reduced_without_shifting_a_note(self):
        sr=16000;n=sr*3;t=np.arange(n)/sr;rng=np.random.default_rng(42)
        ref=np.zeros(n,dtype='float32');ref[sr:2*sr]=.1*np.sin(2*np.pi*220*t[sr:2*sr])
        audio=(ref+rng.normal(0,.003,n)).astype('float32')
        expected=np.r_[np.zeros(100),np.full(100,220.),np.zeros(100)]
        db=np.r_[np.full(100,-90.),np.full(100,-23.),np.full(100,-90.)]
        out,m=spectral_restore(audio,sr,expected,expected,db,-60,[])
        self.assertTrue(m['noise_profile_used']);self.assertEqual(len(out),n)
        self.assertLess(np.sqrt(np.mean(out[1000:12000]**2)),np.sqrt(np.mean(audio[1000:12000]**2))*.65)
        freq=np.fft.rfftfreq(sr,1/sr);peak=freq[np.argmax(abs(np.fft.rfft(out[sr:2*sr])))]
        self.assertLess(abs(peak-220),2)

    def test_targeted_spectral_cut_leaves_lower_fundamental(self):
        sr=16000;t=np.arange(sr*2)/sr
        tone=(.08*np.sin(2*np.pi*220*t)+.07*np.sin(2*np.pi*440*t)).astype('float32')
        expected=np.full(200,220.);observed=np.full(200,440.);db=np.full(200,-20.)
        out,m=spectral_restore(tone,sr,expected,observed,db,-60,[{'start_seconds':.8,'end_seconds':1.1}])
        window=slice(round(.85*sr),round(1.05*sr));a=tone[window];b=out[window]
        def component(x,hz):return abs(np.sum(x*np.exp(-2j*np.pi*hz*np.arange(len(x))/sr)))
        self.assertLess(component(b,440),component(a,440)*.45)
        self.assertGreater(component(b,220),component(a,220)*.9)
        self.assertGreater(m['max_targeted_reduction_db'],8)
        self.assertEqual(len(out),len(tone));self.assertFalse(m['pitch_shift'])

    def test_strong_keeps_frame_count_and_records_real_effects(self):
        sr=16000;t=np.arange(sr*3)/sr
        ref=(.1*np.sin(2*np.pi*220*t)).astype('float32');ref[:sr//2]=0
        expected=np.full(300,220.);expected[:50]=0
        audio=ref+np.random.default_rng(1).normal(0,.001,len(ref)).astype('float32');audio[16000]=.8
        out,m,_=cleanup_vocal(audio,ref,sr,expected,strength='strong')
        self.assertEqual(len(out),len(audio));self.assertTrue(np.isfinite(out).all())
        self.assertEqual(m['strength'],'strong');self.assertTrue(m['restoration']['enabled'])
        self.assertGreater(m['restoration']['click_repair']['changed_samples'],0)
        with self.assertRaises(ValueError):cleanup_vocal(audio,ref,sr,expected,strength='invalid')

    def test_worker_validates_strength(self):
        with tempfile.TemporaryDirectory() as d:
            source=Path(d)/'source.wav';source.touch()
            r={'source':str(source),'style':'Voice','preservation':1,'mode':'preview','limit_seconds':60,'vocal_mode':'convert','final_voice_cleanup':True}
            for mode in ('gentle','strong'):worker.validate_request({**r,'cleanup_strength':mode})
            for mode in ('extreme',None,True):
                with self.assertRaises(ValueError):worker.validate_request({**r,'cleanup_strength':mode})

class StrengthUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_app.SimpleWorkflows.setUpClass();cls.qt=test_app.SimpleWorkflows.qt
    setUp=test_app.SimpleWorkflows.setUp
    tearDown=test_app.SimpleWorkflows.tearDown
    write_settings=test_app.SimpleWorkflows.write_settings
    make_window=test_app.SimpleWorkflows.make_window
    add_voice=test_app.SimpleWorkflows.add_voice
    def test_strength_saved_and_cleanup_lineage_reuses_original(self):
        self.add_voice();w=self.make_window();w.choose_saved_voice(1);w.change_voice.setChecked(True)
        self.assertEqual(w.cleanup_strength.currentData(),'gentle');self.assertFalse(w.cleanup_panel.isVisible())
        source=self.root/'source.wav';source.touch()
        with patch.object(test_app.studio,'probe',return_value=30):w.load_source(source)
        base=self.root/'data/jobs/base';base.mkdir(parents=True)
        old={'source':str(source),'mode':'preview','start_seconds':0,**w.production_settings()}
        (base/'request.json').write_text(json.dumps(old));(base/'report.json').write_text(json.dumps({'status':'complete'}))
        for name in CACHE_FILES:(base/name).touch()
        (base/'voice.index').touch()
        processed=self.root/'data/jobs/gentle';processed.mkdir()
        (processed/'request.json').write_text(json.dumps({**old,'final_voice_cleanup':True}))
        (processed/'report.json').write_text(json.dumps({'status':'complete','postprocess_only':True,'reused_conversion':str(base)}))
        (processed/'result.wav').touch();w.result=processed/'result.wav'
        w.cleanup_strength.setCurrentIndex(1);w.update_cleanup_controls()
        self.assertTrue(w.cleanup_strength.isEnabled());self.assertEqual(w.cleanup_candidate(),base)
        self.assertEqual(json.loads(w.settings_path.read_text())['cleanup_strength'],'strong')
        with patch.object(test_app.studio.QProcess,'start'):
            w.begin_cleanup();r=json.loads((w.job/'request.json').read_text())
            self.assertEqual(r['cleanup_from_job'],str(base));self.assertEqual(r['cleanup_strength'],'strong')
            w.process.deleteLater();w.process=None;w.timer.stop()
        with patch.object(w,'save_settings'):w.restore_voice_settings({'vocal_mode':'convert','cleanup_strength':'strong','final_voice_cleanup':True,'voice_model':str(w.voice_model),'voice_index':str(w.voice_index)})
        self.assertEqual(w.cleanup_strength.currentData(),'strong')
        self.assertFalse(w.production_settings()['final_voice_cleanup'])
        w.preview.setChecked(True)
        with patch.object(test_app.studio.QProcess,'start'):
            w.begin();r=json.loads((w.job/'request.json').read_text())
            self.assertFalse(r['final_voice_cleanup']);self.assertNotIn('cleanup_from_job',r)
            w.process.deleteLater();w.process=None;w.timer.stop()

if __name__=='__main__':unittest.main()
