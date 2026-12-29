"""Check real Windows firewall enforcement and fail-closed repair behavior on CI."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
assert os.name == 'nt'
with tempfile.TemporaryDirectory(prefix='LMS firewall café ') as temporary:
    app = Path(temporary)
    runtime = app / 'runtime'
    shutil.copytree(Path(sys.base_prefix), runtime, ignore=shutil.ignore_patterns('__pycache__', 'test', 'tests', 'Scripts'))
    shutil.copy2(ROOT / 'windows_security.py', app / 'windows_security.py')
    (runtime / 'python312._pth').write_text('python312.zip\n.\nLib\nDLLs\nLib\\site-packages\n..\nimport site\n')
    for relative in ['runtime/tools/ffmpeg.exe', 'runtime/tools/ffprobe.exe', 'runtime/tools/ffplay.exe',
                     'engines/ace-step/native/checkpoint-engine/ace-synth.exe']:
        path = app / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command',
                    'Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled True'], check=True)
    subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                    str(ROOT / 'packaging/windows/firewall.ps1'), '-Root', str(app)], check=True)
    command = [str(runtime / 'python.exe'), '-X', 'utf8', str(app / 'windows_security.py')]
    subprocess.run(command, check=True)
    try:
        subprocess.run(['powershell', '-NoProfile', '-Command',
                        "Get-NetFirewallRule -Group 'Local Music Studio Offline' | Select-Object -First 1 | Disable-NetFirewallRule"], check=True)
        result = subprocess.run(command, capture_output=True, text=True)
        assert result.returncode != 0 and 'Offline protection' in result.stderr, result
        print('Missing offline rule correctly blocked startup.')
    finally:
        subprocess.run(['powershell', '-NoProfile', '-Command',
                        "Get-NetFirewallRule -Group 'Local Music Studio Offline' | Remove-NetFirewallRule"], check=True)
print('Native Windows firewall positive and negative checks passed.')
