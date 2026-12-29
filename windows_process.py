"""Start suspended Windows children in a bounded, kill-on-close Job Object."""
import math
import msvcrt
import os
from pathlib import Path
import subprocess
import win32api
import win32con
import win32event
import win32file
import win32job
import win32process
import pywintypes


class WindowsProcess:
    def __init__(self, command, log):
        self.args = list(map(str, command))
        self.returncode = None
        self.process = None
        self.job = win32job.CreateJobObject(None, '')
        limits = win32job.QueryInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation)
        limits['BasicLimitInformation']['LimitFlags'] |= (
            win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | win32job.JOB_OBJECT_LIMIT_JOB_MEMORY)
        limits['JobMemoryLimit'] = 18 * 1024 ** 3
        win32job.SetInformationJobObject(self.job, win32job.JobObjectExtendedLimitInformation, limits)
        owner = win32api.GetCurrentProcess()
        stdout = win32api.DuplicateHandle(owner, msvcrt.get_osfhandle(log.fileno()), owner, 0, True,
                                          win32con.DUPLICATE_SAME_ACCESS)
        security = pywintypes.SECURITY_ATTRIBUTES()
        security.bInheritHandle = True
        stdin = win32file.CreateFile('NUL', win32con.GENERIC_READ, win32con.FILE_SHARE_READ |
                                     win32con.FILE_SHARE_WRITE, security, win32con.OPEN_EXISTING, 0, None)
        startup = win32process.STARTUPINFO()
        startup.dwFlags |= win32con.STARTF_USESTDHANDLES
        startup.hStdInput, startup.hStdOutput, startup.hStdError = stdin, stdout, stdout
        thread = None
        try:
            flags = win32con.CREATE_SUSPENDED | win32con.CREATE_NO_WINDOW | win32process.BELOW_NORMAL_PRIORITY_CLASS
            # Native ACE writes its final WAV in its working directory. Every
            # real engine log lives in that job; anonymous test logs have no path.
            cwd = str(Path(log.name).resolve().parent) if isinstance(log.name, (str, os.PathLike)) else None
            self.process, thread, self.pid, _ = win32process.CreateProcess(
                self.args[0], subprocess.list2cmdline(self.args), None, None, True,
                flags, os.environ.copy(), cwd, startup)
            win32job.AssignProcessToJobObject(self.job, self.process)
            win32process.ResumeThread(thread)
        except Exception:
            if self.process:
                win32api.TerminateProcess(self.process, 1)
                self.process.Close()
            self.job.Close()
            self.job = None
            raise
        finally:
            if thread:
                thread.Close()
            stdin.Close()
            stdout.Close()

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        code = win32process.GetExitCodeProcess(self.process)
        if code != win32con.STILL_ACTIVE:
            self.returncode = code
            self.process.Close()
            self.process = None
            self.job.Close()  # Also terminate descendants left after the controller exits.
            self.job = None
        return self.returncode

    def wait(self, timeout=None):
        if self.returncode is not None:
            return self.returncode
        milliseconds = win32event.INFINITE if timeout is None else math.ceil(timeout * 1000)
        if win32event.WaitForSingleObject(self.process, milliseconds) == win32con.WAIT_TIMEOUT:
            raise subprocess.TimeoutExpired(self.args, timeout)
        return self.poll()

    def terminate(self):
        if self.poll() is None:
            win32job.TerminateJobObject(self.job, 1)

    kill = terminate
