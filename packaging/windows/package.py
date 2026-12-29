"""Create the Windows distribution only after successful native validation."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
VERSION = '0.4.0-beta.1'
parser = argparse.ArgumentParser()
parser.add_argument('--package', type=Path, required=True)
parser.add_argument('--validation', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
runtime = json.loads((args.validation / 'runtime-verification.json').read_text())
training = json.loads((args.validation / 'training-verification.json').read_text())
assert runtime['version'] == VERSION and runtime['regression_tests']['passed']
assert runtime['windows_offline_firewall_verified'] and training['status'] == 'passed'
for name in ['data', 'state']:
    path = args.package / name
    if path.exists():
        shutil.rmtree(path)
for path in sorted(args.package.rglob('*'), key=lambda p: len(p.parts), reverse=True):
    if path.is_dir() and path.name in {'__pycache__', 'tests'}:
        shutil.rmtree(path)
    elif path.is_file() and path.suffix.lower() in {'.wav', '.mp3', '.flac', '.ogg', '.m4a', '.aiff', '.mp4', '.pyc'}:
        path.unlink()
model_rows = json.loads((args.package / 'LICENSES/PUBLIC-MODELS.json').read_text())
models = {row['path']: row['sha256'] for row in model_rows}
manifest = []
def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()
for path in sorted(args.package.rglob('*')):
    if not path.is_file():
        continue
    relative = path.relative_to(args.package).as_posix()
    assert relative.split('/')[0] not in {'data', 'state', '.git'}
    assert not path.is_symlink()
    if path.suffix.lower() in {'.pth', '.pt', '.th', '.bin', '.gguf', '.index', '.safetensors'} and not relative.startswith('runtime/'):
        assert relative in models and sha(path) == models[relative], relative
    manifest.append({'path': relative, 'bytes': path.stat().st_size, 'sha256': sha(path)})
report = {'version': VERSION, 'platform': 'Windows x86-64 AVX2',
          'tested_environment': 'GitHub Windows Server 2022 runner',
          'windows_11_manual_hardware_test': False, 'runtime_checks': runtime,
          'actual_synthetic_voice_training': training,
          'personal_recordings_included': False, 'personal_trained_voice_models_included': False,
          'offline_method': 'Windows Firewall program blocks; processing Job Objects',
          'linux_filesystem_namespace_protection': False}
args.output.mkdir(parents=True, exist_ok=True)
(args.package / 'WINDOWS-VERIFICATION.json').write_text(json.dumps(report, indent=2))
(args.package / 'WINDOWS-FILE-MANIFEST.json').write_text(json.dumps({'files': manifest}, indent=2))
archive_path = args.output / f'LocalMusicStudio-{VERSION}-Windows-x86_64.zip'
with zipfile.ZipFile(archive_path, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True) as archive:
    for path in sorted(args.package.rglob('*')):
        if path.is_file():
            archive.write(path, Path('LocalMusicStudio-Windows') / path.relative_to(args.package))
with zipfile.ZipFile(archive_path) as archive:
    assert archive.testzip() is None
(args.output / (archive_path.name + '.sha256')).write_text(sha(archive_path) + '  ' + archive_path.name + '\n')
(args.output / 'WINDOWS-VERIFICATION.json').write_text(json.dumps(report, indent=2))
# Free the uncompressed runtime before creating release parts on the runner's limited disk.
shutil.rmtree(args.package)
from tools.prepare_release_assets import prepare
parts = args.output / 'release-assets'
prepare(archive_path, parts)
for name in ['Reassemble-Windows.cmd', 'Reassemble-Windows.ps1']:
    shutil.copy2(ROOT / 'packaging/windows' / name, parts / name)
shutil.copy2(args.output / 'WINDOWS-VERIFICATION.json', parts / 'WINDOWS-VERIFICATION.json')
shutil.copy2(args.output / (archive_path.name + '.sha256'), parts / (archive_path.name + '.sha256'))
(parts / 'START-HERE-WINDOWS.txt').write_text(
    'Local Music Studio Windows beta 1\n\n'
    'Download all Windows ZIP parts, parts.json, Reassemble-Windows.cmd and Reassemble-Windows.ps1 into one folder.\n'
    'Double-click Reassemble-Windows.cmd. It verifies and creates the ZIP.\n'
    'Extract the ZIP completely, then double-click Install.cmd. Approve the Windows administrator prompt once.\n'
    'Open Local Music Studio Windows Beta from the Start menu. No Linux, WSL or external Python is needed.\n'
    'Target: Windows 11 x64 with AVX2. Automated testing used Windows Server 2022, not every Windows 11 device.\n'
    'Allow space for downloads, the extracted package, the installed copy and your own work.\n'
    'The app uses CPU processing and Windows Firewall offline blocks; test a short section first.\n'
    'Bring your own recordings and train/select your own voice. No personal voices or recordings are bundled.\n'
    'Windows does not provide this app with Linux filesystem namespace hiding. Use trusted models.\n')
hashes = {p.name: sha(p) for p in parts.iterdir() if p.is_file() and p.name != 'SHA256SUMS'}
(parts / 'SHA256SUMS').write_text(''.join(value + '  ' + name + '\n' for name, value in sorted(hashes.items())))
print('Windows package validated and prepared:', archive_path)
