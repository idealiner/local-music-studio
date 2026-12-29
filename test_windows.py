"""Native Windows routing, offline-policy and process-tree regression checks."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import config
import worker
import windows_security


class WindowsRouting(unittest.TestCase):
    def test_native_checkpoint_identity_uses_windows_executable(self):
        with patch.object(worker, "IS_WINDOWS", True):
            self.assertEqual(worker.native_engine().name, "ace-synth.exe")
        with patch.object(worker, "IS_WINDOWS", False):
            self.assertEqual(worker.native_engine().name, "ace-synth")

    def test_protected_programs_cover_python_engines_and_audio(self):
        paths = windows_security.protected_programs(Path('app'))
        self.assertEqual(len(paths), 6)
        self.assertEqual({p.name for p in paths},
                         {'python.exe', 'pythonw.exe', 'ffmpeg.exe', 'ffprobe.exe', 'ffplay.exe', 'ace-synth.exe'})

    def test_windows_voice_command_uses_explicit_script_not_linux_tools(self):
        with patch.object(worker, 'IS_WINDOWS', True):
            command = worker.voice_command(Path('job with spaces'))
        self.assertIn('voice', command)
        self.assertIn(str(worker.APP / 'windows_engine.py'), command)
        self.assertNotIn('--unshare-net', command)

    def test_windows_arguments_preserve_unicode_and_spaces(self):
        with patch.object(config, 'IS_WINDOWS', True):
            args = config.script_arguments('script name.py', 'audio café.wav')
        self.assertEqual(args, ['-X', 'utf8', 'script name.py', 'audio café.wav'])


@unittest.skipUnless(os.name == 'nt', 'Real Windows Job Object tests')
class WindowsJobs(unittest.TestCase):
    def test_publish_waits_for_a_brief_reader_lock(self):
        import threading
        import win32con
        import win32file
        from lms_files import publish
        with tempfile.TemporaryDirectory() as temporary:
            target=Path(temporary)/'progress.json'
            pending=Path(temporary)/'progress.tmp'
            target.write_text('old');pending.write_text('complete')
            handle=win32file.CreateFile(str(target),win32con.GENERIC_READ,
                win32con.FILE_SHARE_READ|win32con.FILE_SHARE_WRITE,None,win32con.OPEN_EXISTING,0,None)
            release=threading.Timer(.2,handle.Close)
            release.start()
            try:publish(pending,target)
            finally:release.join()
            self.assertEqual(target.read_text(),'complete')

    def test_engine_runs_in_its_job_directory(self):
        from windows_process import WindowsProcess
        with tempfile.TemporaryDirectory(prefix='LMS job space ') as temporary:
            folder=Path(temporary)
            with (folder/'engine.log').open('w+') as log:
                process=WindowsProcess([sys.executable,'-c','import os;print(os.getcwd())'],log)
                self.assertEqual(process.wait(timeout=15),0)
                log.seek(0)
                self.assertEqual(Path(log.read().strip()).resolve(),folder.resolve())

    def test_cancel_terminates_the_job(self):
        from windows_process import WindowsProcess
        with tempfile.TemporaryFile(mode='w+') as log:
            process = WindowsProcess([sys.executable, '-c', 'import time;time.sleep(60)'], log)
            self.assertIsNone(process.poll())
            process.terminate()
            self.assertNotEqual(process.wait(timeout=10), 0)

    def test_descendants_die_when_controller_exits(self):
        from windows_process import WindowsProcess
        import win32api
        import win32event
        code = ('import subprocess,sys,time; p=subprocess.Popen([sys.executable,"-c",'
                '"import time;time.sleep(60)"]); print(p.pid,flush=True); time.sleep(1)')
        with tempfile.TemporaryFile(mode='w+') as log:
            process = WindowsProcess([sys.executable, '-c', code], log)
            self.assertEqual(process.wait(timeout=15), 0)
            log.seek(0)
            pid = int(log.read().strip())
            try:
                handle = win32api.OpenProcess(0x100000, False, pid)
            except Exception:
                return
            try:
                self.assertEqual(win32event.WaitForSingleObject(handle, 5000), win32event.WAIT_OBJECT_0)
            finally:
                handle.Close()


if __name__ == '__main__':
    unittest.main()
