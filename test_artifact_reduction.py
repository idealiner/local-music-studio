"""Targeted pitch repair, voicing, and the simple C-profile UI contract."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import numpy as np
import artifact_reduction as ar
from pitch_smoothing import SmoothPitchTracker
import worker
import test_app

class Repair(unittest.TestCase):
    def test_vibrato_and_only_short_octave_burst(self):
        clean=(220*2**(.8*np.sin(2*np.pi*6*np.arange(400)*.01)/12)).astype('float32')
        np.testing.assert_array_equal(ar.repair_octave_bursts(clean)[0],clean)
        broken=clean.copy();broken[180:189]*=2
        fixed,events=ar.repair_octave_bursts(broken)
        np.testing.assert_array_equal(fixed,clean);self.assertEqual(len(events),1)
        for f in [np.geomspace(110,440,400),np.r_[np.full(100,220.),np.full(50,440.),np.full(250,220.)]]:
            np.testing.assert_array_equal(ar.repair_octave_bursts(f)[0],f)

    def test_breath_boundaries_and_small_detuning_unchanged(self):
        f=np.full(200,220.);f[80:89]=440.;f[78]=0
        np.testing.assert_array_equal(ar.repair_octave_bursts(f)[0],f)
        f=np.full(200,226.);f[80:89]=240.
        np.testing.assert_array_equal(ar.repair_octave_bursts(f)[0],f)

    def test_voicing_copy_survives_upstream_in_place_gap_fill(self):
        with tempfile.TemporaryDirectory() as directory:
            raw=np.r_[np.zeros(20),np.full(100,220.),np.zeros(20)]
            tracker=SmoothPitchTracker(SimpleNamespace(infer_from_audio=lambda *a,**kw:raw.copy()),Path(directory),True)
            def original(*args,**kwargs):
                f=tracker.infer_from_audio(None)
                mask=f==0;f[mask]=np.interp(np.flatnonzero(mask),np.flatnonzero(~mask),f[~mask])
                return np.full(len(f),90),f
            pipe=SimpleNamespace(get_f0=original)
            ar.install_voicing_aware_pitch(pipe,tracker)
            coarse,continuous=pipe.get_f0(None)
            np.testing.assert_array_equal(continuous,raw)
            self.assertTrue(np.all(coarse[raw==0]==1))
            np.testing.assert_array_equal(tracker.last_pitch,raw)
            self.assertEqual(ar.INDEX_RATE,.45);self.assertEqual(ar.PROTECT,.20)

    def test_worker_rejects_invalid_or_unused_artifact_option(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source.wav';source.touch()
            r={'source':str(source),'style':'Conversion','preservation':1,'mode':'preview','limit_seconds':60,
               'vocal_mode':'convert','reduce_voice_artifacts':True}
            worker.validate_request(r)
            for value in ('true',1,None):
                with self.assertRaises(ValueError):worker.validate_request({**r,'reduce_voice_artifacts':value})
            with self.assertRaises(ValueError):worker.validate_request({**r,'vocal_mode':'instrumental'})

class OptionUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_app.SimpleWorkflows.setUpClass();cls.qt=test_app.SimpleWorkflows.qt
    setUp=test_app.SimpleWorkflows.setUp
    tearDown=test_app.SimpleWorkflows.tearDown
    write_settings=test_app.SimpleWorkflows.write_settings
    make_window=test_app.SimpleWorkflows.make_window
    add_voice=test_app.SimpleWorkflows.add_voice
    def test_artifact_option_saved_routed_and_separate_from_music(self):
        self.add_voice();w=self.make_window();w.choose_saved_voice(1)
        self.assertFalse(w.reduce_artifacts.isChecked());self.assertTrue(w.reduce_artifacts.isVisible())
        w.reduce_artifacts.setChecked(True)
        self.assertFalse(w.smooth_pitch.isEnabled())
        self.assertTrue(json.loads(w.settings_path.read_text())['reduce_voice_artifacts'])
        self.assertTrue(w.production_settings()['reduce_voice_artifacts'])
        audio=self.root/'melody.wav';audio.touch()
        with patch.object(test_app.studio,'probe',return_value=30):w.load_source(audio)
        with patch.object(test_app.studio.QProcess,'start'):
            w.begin();self.assertTrue(json.loads((w.job/'request.json').read_text())['reduce_voice_artifacts'])
            w.process.deleteLater();w.process=None;w.timer.stop()
        w.tabs.setCurrentIndex(1)
        self.assertFalse(w.production_settings()['reduce_voice_artifacts'])
        w.tabs.setCurrentIndex(0);self.assertTrue(w.reduce_artifacts.isChecked())
        w.reduce_artifacts.setChecked(False);self.assertTrue(w.smooth_pitch.isEnabled())
        with patch.object(w,'save_settings'):
            w.restore_voice_settings({'vocal_mode':'convert','reduce_voice_artifacts':True})
        self.assertTrue(w.reduce_artifacts.isChecked());self.assertFalse(w.smooth_pitch.isEnabled())

if __name__=='__main__':unittest.main()
