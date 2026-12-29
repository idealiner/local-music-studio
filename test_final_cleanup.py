"""Final vocal fades: timing, natural notes, conservative detection and reuse."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from final_cleanup import cleanup_vocal,_isolated_regions
from cleanup_reuse import cached_cleanup_source,CACHE_FILES
from pitch_smoothing import SmoothPitchTracker
from types import SimpleNamespace
import test_app
import worker

class Finishing(unittest.TestCase):
    def setUp(self):
        self.sr=16000;self.t=np.arange(self.sr*3)/self.sr
        self.pitch=220*2**(.6*np.sin(2*np.pi*6*self.t)/12)
        self.audio=(.1*np.sin(2*np.pi*np.cumsum(self.pitch)/self.sr)).astype('float32')

    def test_adjacent_detections_cannot_swallow_a_word(self):
        regions=[{'start_seconds':1.,'end_seconds':1.1,'confidence':.98},
                 {'start_seconds':1.09,'end_seconds':1.2,'confidence':.97}]
        kept,rejected=_isolated_regions(regions)
        self.assertEqual(kept,[]);self.assertEqual(rejected,2)
        kept,rejected=_isolated_regions([regions[0],{'start_seconds':2.,'end_seconds':2.08,'confidence':.97}])
        self.assertEqual(len(kept),2);self.assertEqual(rejected,0)

    def test_vibrato_unchanged(self):
        out,m,d=cleanup_vocal(self.audio,self.audio,self.sr,self.pitch[::160])
        np.testing.assert_array_equal(out,self.audio);self.assertEqual(m['glitch_regions'],[])
        self.assertTrue(m['duration_unchanged']);self.assertTrue(m['outside_fades_bit_identical'])

    def test_residual_octave_burst_fades_only_short_interval(self):
        f=self.pitch.copy();f[16000:17440]*=2
        bad=(.1*np.sin(2*np.pi*np.cumsum(f)/self.sr)).astype('float32')
        out,m,d=cleanup_vocal(bad,self.audio,self.sr,self.pitch[::160])
        self.assertEqual(len(m['glitch_regions']),1)
        self.assertLessEqual(m['glitch_regions'][0]['end_seconds']-m['glitch_regions'][0]['start_seconds'],.12001)
        np.testing.assert_array_equal(out[d['gain']==1],bad[d['gain']==1])
        self.assertTrue((d['gain']>=0).all());self.assertTrue((d['gain']<=1).all())
        self.assertLess(float(abs(np.diff(d['gain'])).max()),.02)
        self.assertEqual(len(out),len(bad))

    def test_intentional_notes_slides_and_long_mismatches_not_muted(self):
        for pitch in [np.r_[np.full(16000,220.),np.full(1600,440.),np.full(30400,220.)],np.geomspace(110,660,48000)]:
            audio=(.1*np.sin(2*np.pi*np.cumsum(pitch)/self.sr)).astype('float32')
            out,m,_=cleanup_vocal(audio,audio,self.sr,pitch[::160])
            np.testing.assert_array_equal(out,audio)
        higher=(.1*np.sin(2*np.pi*np.cumsum(self.pitch*2)/self.sr)).astype('float32')
        out,m,_=cleanup_vocal(higher,self.audio,self.sr,self.pitch[::160])
        self.assertEqual(m['glitch_regions'],[]);np.testing.assert_array_equal(out,higher)

    def test_quiet_gap_muted_with_guards_and_breaths_kept(self):
        reference=self.audio.copy();reference[16000:32000]=0
        pitch=self.pitch[::160].copy();pitch[100:200]=0
        noisy=reference.copy();noisy[16000:32000]=.0005*np.sin(2*np.pi*1000*self.t[16000:32000])
        out,m,d=cleanup_vocal(noisy,reference,self.sr,pitch)
        self.assertEqual(len(m['phrase_gaps']),1);self.assertEqual(abs(out[18000:30000]).max(),0)
        np.testing.assert_array_equal(out[:16000],noisy[:16000]);np.testing.assert_array_equal(out[32000:],noisy[32000:])
        breath=self.audio.copy();breath[16000:32000]=.003*np.sin(2*np.pi*1300*self.t[16000:32000])
        out,m,_=cleanup_vocal(breath,breath,self.sr,pitch)
        np.testing.assert_array_equal(out,breath)

    def test_pitch_observer_does_not_smooth_when_only_cleanup_selected(self):
        with tempfile.TemporaryDirectory() as d:
            raw=np.full(300,220.);raw[180:189]*=2
            tracker=SmoothPitchTracker(SimpleNamespace(infer_from_audio=lambda *a,**kw:raw.copy()),Path(d),apply_smoothing=False)
            np.testing.assert_array_equal(tracker.infer_from_audio(None),raw)
            self.assertFalse(tracker.metrics['enabled']);np.testing.assert_array_equal(tracker.last_pitch,raw)

    def test_bad_alignment_and_bad_option_rejected(self):
        with self.assertRaises(ValueError):cleanup_vocal(self.audio,self.audio,self.sr,np.full(20,220.))
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'source.wav';p.touch()
            r={'source':str(p),'style':'Conversion','preservation':1,'mode':'preview','limit_seconds':60,'vocal_mode':'convert','final_voice_cleanup':True}
            worker.validate_request(r)
            with self.assertRaises(ValueError):worker.validate_request({**r,'final_voice_cleanup':'yes'})
            with self.assertRaises(ValueError):worker.validate_request({**r,'vocal_mode':'instrumental'})

class FinishingUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_app.SimpleWorkflows.setUpClass();cls.qt=test_app.SimpleWorkflows.qt
    setUp=test_app.SimpleWorkflows.setUp
    tearDown=test_app.SimpleWorkflows.tearDown
    write_settings=test_app.SimpleWorkflows.write_settings
    make_window=test_app.SimpleWorkflows.make_window
    add_voice=test_app.SimpleWorkflows.add_voice

    def test_cleanup_is_a_second_step_and_never_changes_conversion_button(self):
        self.add_voice();w=self.make_window();w.choose_saved_voice(1);w.change_voice.setChecked(True)
        self.assertFalse(w.cleanup_panel.isVisible())
        source=self.root/'source.wav';source.touch()
        with patch.object(test_app.studio,'probe',return_value=30):w.load_source(source)
        base=self.root/'data/jobs/base';base.mkdir(parents=True)
        old={'source':str(source),'mode':'preview','start_seconds':0,**w.production_settings()}
        (base/'request.json').write_text(json.dumps(old));(base/'report.json').write_text(json.dumps({'status':'complete'}))
        for name in CACHE_FILES:(base/name).touch()
        (base/'voice.index').touch();w.result=base/'result.wav';w.update_cleanup_controls()
        self.assertTrue(w.cleanup_panel.isVisible());self.assertTrue(w.cleanup_button.isEnabled())
        self.assertIn('Change voice',w.generate.text())
        candidate={**old,'final_voice_cleanup':True}
        self.assertEqual(cached_cleanup_source(candidate,w.result,self.root),base)
        self.assertIsNone(cached_cleanup_source({**candidate,'voice_pitch':1},w.result,self.root))
        with patch.object(test_app.studio.QProcess,'start'):
            w.begin_cleanup();request=json.loads((w.job/'request.json').read_text())
            self.assertEqual(request['cleanup_from_job'],str(base));self.assertTrue(request['final_voice_cleanup'])
            self.assertFalse(w.cleanup_button.isEnabled())
            w.process.deleteLater();w.process=None;w.timer.stop()
        w.tabs.setCurrentIndex(1);self.assertFalse(w.cleanup_panel.isVisible())
        w.tabs.setCurrentIndex(0);w.clear_current_result();self.assertFalse(w.cleanup_panel.isVisible())

    def test_missing_cached_vocal_never_falls_back_to_conversion(self):
        w=self.make_window()
        with patch.object(w,'show_error') as error,patch.object(w,'start_worker') as start:
            w.begin_cleanup();error.assert_called_once();start.assert_not_called()

if __name__=='__main__':unittest.main()
