"""Checkpoint integrity, controls and resume UI regression checks."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import wave

import checkpoints
import worker
import test_app


def fake_step(job,step=2):
    folder=job/'checkpoints';folder.mkdir(parents=True,exist_ok=True)
    (folder/'identity.json').write_text('{}')
    (folder/f'step-{step}.bin').write_bytes(struct.pack('<QQQ',0x4c4d534350303031,2,0)+b'\0'*8)
    wav=folder/f'step-{step}.wav'
    with wave.open(str(wav),'wb') as f:
        f.setparams((2,2,48000,0,'NONE','none'));f.writeframes(b'\1\0\1\0'*48000)
    return wav


class CheckpointFiles(unittest.TestCase):
    def test_only_published_steps_are_offered(self):
        with tempfile.TemporaryDirectory() as directory:
            job=Path(directory);wav=fake_step(job)
            self.assertTrue(checkpoints.resumable(job))
            self.assertEqual(checkpoints.saved_steps(job)[0]['audio'],str(wav))
            (wav.parent/'step-3.bin.tmp').write_bytes(b'unfinished')
            (wav.parent/'step-4.bin').write_bytes(b'broken')
            self.assertEqual(len(checkpoints.saved_steps(job)),1)
            wav.unlink()
            self.assertIsNone(checkpoints.saved_steps(job)[0]['audio'])

    def test_reference_tiles_can_resume_before_first_music_step(self):
        with tempfile.TemporaryDirectory() as directory:
            job=Path(directory);folder=job/'checkpoints';folder.mkdir()
            (folder/'identity.json').write_text('{}')
            (folder/'reference-tile-0.bin').touch()
            self.assertTrue(checkpoints.resumable(job))
            self.assertEqual(checkpoints.saved_steps(job),[])

    def test_dependency_changes_rejected_without_overwriting_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            job=Path(directory);original=job/'original.wav';original.write_bytes(b'audio')
            engine=job/'engine';engine.write_bytes(b'engine')
            model=job/'model';model.write_bytes(b'model')
            digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
            checkpoints.prepare_checkpoints(job,{'seed':1},[model],engine,digest)
            path=job/'checkpoints/identity.json';old=path.read_bytes()
            checkpoints.prepare_checkpoints(job,{'seed':1},[model],engine,digest)
            for dependency in (original,engine,model):
                data=dependency.read_bytes();dependency.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'different audio'):
                    checkpoints.prepare_checkpoints(job,{'seed':1},[model],engine,digest)
                self.assertEqual(path.read_bytes(),old);dependency.write_bytes(data)
            with self.assertRaises(ValueError):checkpoints.prepare_checkpoints(job,{'seed':2},[model],engine,digest)

    def test_no_limit_and_long_limits_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'source.wav';source.touch()
            request={'source':str(source),'style':'Rock','mode':'preview','preservation':1,'limit_seconds':None}
            self.assertIsNone(worker.validate_request(request)[-1])
            self.assertEqual(worker.validate_request({**request,'limit_seconds':14400})[-1],14400)
            worker.cancelled=False;worker.check_deadline(None)
            worker.cancelled=True
            try:
                with self.assertRaises(InterruptedError):worker.check_deadline(None)
            finally:worker.cancelled=False


class CheckpointUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_app.SimpleWorkflows.setUpClass();cls.qt=test_app.SimpleWorkflows.qt
    setUp=test_app.SimpleWorkflows.setUp
    tearDown=test_app.SimpleWorkflows.tearDown
    write_settings=test_app.SimpleWorkflows.write_settings
    make_window=test_app.SimpleWorkflows.make_window
    def test_export_keeps_selected_step_when_new_step_finishes(self):
        w=self.make_window();job=self.root/'data/jobs/steps'
        first=fake_step(job,1);second=fake_step(job,2)
        second.write_bytes(second.read_bytes()+b'new-step')
        w.result=first
        with tempfile.TemporaryDirectory() as outside:
            destination=Path(outside)/'saved-step.wav'
            def dialog(*args,**kwargs):
                w.result=second
                return str(destination),'WAV audio (*.wav)'
            with patch.object(test_app.studio.QFileDialog,'getSaveFileName',side_effect=dialog):w.save_result()
            self.assertEqual(destination.read_bytes(),first.read_bytes())

    def test_resume_uses_saved_settings_and_new_time_limit(self):
        w=self.make_window();job=self.root/'data/jobs/stopped';wav=fake_step(job)
        source=self.root/'source.wav';source.touch()
        request={'source':str(source),'style':'saved style','preservation':1,'mode':'preview','limit_seconds':2400,'seed':17}
        (job/'request.json').write_text(json.dumps(request))
        (job/'report.json').write_text(json.dumps({'status':'timed_out'}))
        w.tabs.setCurrentIndex(1);w.refresh_history()
        w.load_history(w.history.findData(str(job)))
        self.assertTrue(w.resume_button.isEnabled());self.assertEqual(w.result,wav)
        self.assertTrue(w.play_result.isEnabled());self.assertTrue(w.save.isEnabled())
        w.limit.setValue(0)
        with patch.object(w,'start_worker') as start:
            w.resume_render();start.assert_called_once_with(resume=True)
        saved=json.loads((job/'request.json').read_text())
        self.assertEqual(saved['style'],'saved style');self.assertEqual(saved['seed'],17)
        self.assertIsNone(saved['limit_seconds'])
        self.assertFalse(w.limit.isVisible());self.assertTrue(w.history.isVisible())
        w.more_options.setChecked(True)
        self.assertTrue(w.limit.isVisible())

if __name__=='__main__':unittest.main()
