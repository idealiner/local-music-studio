import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import wave

import worker
import config


class OfflineJobs(unittest.TestCase):
    def setUp(self):
        worker.cancelled = False

    def test_rejects_online_environment(self):
        if worker.IS_WINDOWS:
            with patch("windows_security.offline_check",side_effect=RuntimeError("Offline protection unavailable")):
                with self.assertRaisesRegex(RuntimeError,"Offline protection"):worker.offline_check()
            return
        with patch.object(worker.socket, "if_nameindex", return_value=[(1, "lo"), (2, "eth0")]):
            with self.assertRaisesRegex(RuntimeError, "Offline protection"):
                worker.offline_check()

    def test_virtual_environment_python_link_is_preserved(self):
        with tempfile.TemporaryDirectory() as value:
            link=Path(value)/'venv/bin/python';link.parent.mkdir(parents=True)
            link.symlink_to(sys.executable)
            with patch.dict('os.environ',{'LMS_QT_PYTHON':str(link)}):
                self.assertEqual(config.path('qt_python',sys.executable),link)

    def test_invalid_controls_and_literal_filename(self):
        with tempfile.TemporaryDirectory() as value:
            path = Path(value) / 'demo ; $(touch SHOULD_NOT_EXIST).wav'
            path.touch()
            request = {"source": str(path), "style": 'Heavy "wide" guitars\nwith space',
                       "preservation": 0.75, "start_seconds": 0, "mode": "preview", "limit_seconds": 60}
            self.assertEqual(worker.validate_request(request)[0], path.resolve())
            for bad in [-1, 1.1, float("nan")]:
                with self.assertRaises(ValueError):
                    worker.validate_request({**request, "preservation": bad})
            self.assertFalse((Path(value) / 'SHOULD_NOT_EXIST').exists())

    def test_timeout_kills_process(self):
        with tempfile.TemporaryFile() as log:
            started = time.monotonic()
            with self.assertRaises(TimeoutError):
                worker.run_command([sys.executable, "-c", "import time; time.sleep(30)"], log, started + 0.3)
            self.assertLess(time.monotonic() - started, 3)

    def test_cancel_stops_descendants(self):
        with tempfile.TemporaryDirectory() as value, tempfile.TemporaryFile() as log:
            sentinel = Path(value) / "child-survived"
            code = ("import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',"
                    + repr("import pathlib,time; time.sleep(1.5); pathlib.Path(" + repr(str(sentinel)) + ").touch()")
                    + "]); time.sleep(30)")
            def cancel():
                worker.cancelled = True
            with self.assertRaises(InterruptedError):
                worker.run_command([sys.executable, "-c", code], log, time.monotonic() + 10, cancel)
            time.sleep(1.7)
            self.assertFalse(sentinel.exists())

    def test_silent_and_truncated_outputs_rejected(self):
        with tempfile.TemporaryDirectory() as value:
            path = Path(value) / "silent.wav"
            with wave.open(str(path), "wb") as output:
                output.setparams((2, 2, 48000, 0, "NONE", "none"))
                output.writeframes(b"\0" * (48000 * 4))
            with self.assertRaisesRegex(RuntimeError, "silent"):
                worker.validate_audio(path, 1)
            with self.assertRaisesRegex(RuntimeError, "duration"):
                worker.validate_audio(path, 10)

    def test_saved_progress_never_claims_resumable_checkpoint(self):
        from render_recovery import generation_progress
        progress=generation_progress('[VAE-Enc] Tiled encode done\n[DiT] Step 1/8\n[DiT] Step 3/8')
        self.assertEqual(progress['current_step'],3)
        self.assertFalse(progress['resume_supported'])
        self.assertIn('Working on',progress['phase'])

    def test_rejects_invalid_take_tempo_and_key(self):
        with tempfile.TemporaryDirectory() as value:
            path=Path(value)/'input.wav';path.touch()
            request={'source':str(path),'style':'Rock','preservation':.75,'mode':'preview','limit_seconds':60,
                     'seed':123,'bpm':90,'keyscale':'C# minor'}
            worker.validate_request(request)
            for field,bad in [('seed',-1),('seed',True),('seed',2147483648),('bpm',301),('bpm',90.5),('keyscale','invalid')]:
                with self.assertRaises(ValueError):worker.validate_request({**request,field:bad})

    def test_singing_requires_lyrics_and_valid_mode(self):
        with tempfile.TemporaryDirectory() as value:
            path=Path(value)/'input.wav';path.touch()
            request={'source':str(path),'style':'Heavy rock','preservation':.75,'start_seconds':0,
                     'mode':'preview','limit_seconds':60,'vocal_mode':'my_voice','lyrics':''}
            with self.assertRaisesRegex(ValueError,'lyrics'):
                worker.validate_request(request)
            worker.validate_request({**request,'lyrics':'Original words to sing'})
            with self.assertRaises(ValueError):
                worker.validate_request({**request,'lyrics':'Original words','vocal_mode':'remote'})
            worker.validate_request({**request,'style':'','vocal_mode':'convert'})


if __name__ == "__main__":
    unittest.main()
