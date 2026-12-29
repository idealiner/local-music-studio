"""Exercise the no-Python Windows download helper and its corruption refusal."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory(prefix='LMS reassembly café ') as temporary:
    folder = Path(temporary)
    name = 'LocalMusicStudio-0.4.0-beta.1-Windows-x86_64.zip'
    payload = b'Windows release reassembly fixture\x00' * 3000
    rows = []
    for number, start in enumerate(range(0, len(payload), 16000), 1):
        data = payload[start:start + 16000]
        filename = name + f'.part{number:03d}'
        (folder / filename).write_bytes(data)
        rows.append({'file': filename, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    manifest = {'installer': name, 'bytes': len(payload), 'sha256': hashlib.sha256(payload).hexdigest(), 'parts': rows}
    (folder / 'parts.json').write_text(json.dumps(manifest))
    script = folder / 'Reassemble-Windows.ps1'
    shutil.copy2(ROOT / 'packaging/windows/Reassemble-Windows.ps1', script)
    command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script), '-NoOpen']
    subprocess.run(command, check=True)
    target = folder / name
    assert target.read_bytes() == payload
    target.unlink()
    damaged = folder / rows[0]['file']
    damaged.write_bytes(b'X' + damaged.read_bytes()[1:])
    result = subprocess.run(command, capture_output=True)
    assert result.returncode != 0, 'Corrupt release part was accepted'
    assert not target.exists() and not Path(str(target) + '.partial').exists()
print('Native Windows PowerShell reassembly and corruption refusal passed.')
