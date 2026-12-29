"""Assemble a native Windows CPU distribution using only public base assets."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from build_source import source_files
VERSION = '0.4.0-beta.1'
LINUX_SHA = '3169f488f36c9a864b3dfd7f6be93a647d2575be47dc73ee9df2f641e14422db'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def remove_tree(path):
    def writable(function, name, error):
        os.chmod(name, stat.S_IWRITE)
        function(name)
    shutil.rmtree(path, onexc=writable)


def api(path):
    headers = {'User-Agent': 'LocalMusicStudio-Windows-build'}
    if os.environ.get('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    request = urllib.request.Request('https://api.github.com/' + path, headers=headers)
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.load(response)


def download(asset, target, expected=None):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    url = asset['browser_download_url'] if isinstance(asset, dict) else asset
    request = urllib.request.Request(url, headers={'User-Agent': 'LocalMusicStudio-Windows-build'})
    with urllib.request.urlopen(request, timeout=180) as source, target.open('wb') as out:
        shutil.copyfileobj(source, out, 8 * 1024 ** 2)
    expected = expected or (asset.get('digest', '').removeprefix('sha256:') if isinstance(asset, dict) else None)
    if expected and sha(target) != expected:
        raise RuntimeError('Download checksum mismatch: ' + target.name)
    return target


class Parts(io.RawIOBase):
    def __init__(self, paths):
        self.paths = iter(paths)
        self.file = None
    def readable(self):
        return True
    def read(self, size=-1):
        if size < 0:
            raise ValueError('Streaming reader requires a bounded read')
        out = bytearray()
        while len(out) < size:
            if self.file is None:
                path = next(self.paths, None)
                if path is None:
                    break
                self.file = path.open('rb')
            data = self.file.read(size - len(out))
            if data:
                out.extend(data)
            else:
                self.file.close()
                self.file = None
        return bytes(out)
    def readinto(self, buffer):
        data=self.read(len(buffer));buffer[:len(data)]=data;return len(data)
    def close(self):
        if self.file:
            self.file.close()
        super().close()


def public_assets(package, work):
    release = api('repos/idealiner/local-music-studio/releases/tags/v0.3.3')
    assets = {row['name']: row for row in release['assets']}
    manifest_file = download(assets['parts.json'], work / 'parts.json')
    manifest = json.loads(manifest_file.read_text())
    assert manifest['sha256'] == LINUX_SHA
    paths = []
    full = hashlib.sha256()
    for row in manifest['parts']:
        path = download(assets[row['file']], work / row['file'], row['sha256'])
        with path.open('rb') as stream:
            while data := stream.read(8 * 1024 ** 2):
                full.update(data)
        paths.append(path)
    assert full.hexdigest() == LINUX_SHA
    sys.path.insert(0, str(ROOT / 'packaging'))
    import build_installer
    allowed_models = set(build_installer.MODEL_FILES)
    wanted_notices = {'LICENSES/PUBLIC-MODELS.json', 'LICENSES/RVC-MIT.txt', 'LICENSES/ACE-Step-source.txt',
                      'LICENSES/ACE-native-MIT.txt', 'LICENSES/GGML-MIT.txt'}
    extracted = set()
    with Parts(paths) as raw:
        stream = io.BufferedReader(raw, buffer_size=1024 * 1024)
        while stream.readline() != b'__LOCAL_MUSIC_STUDIO_PAYLOAD__\n':
            if stream.peek(1) == b'':
                raise ValueError('Missing trusted installer payload')
        with tarfile.open(fileobj=stream, mode='r|gz') as archive:
            for member in archive:
                relative = member.name.removeprefix('payload/')
                wanted = (relative in allowed_models or relative in wanted_notices or
                          relative.startswith('engines/rvc/rvc/'))
                if not wanted or not member.isfile():
                    continue
                assert not Path(relative).is_absolute() and '..' not in Path(relative).parts
                target = package / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.extractfile(member) as source, target.open('wb') as out:
                    shutil.copyfileobj(source, out, 1024 * 1024)
                if relative in allowed_models:
                    extracted.add(relative)
    assert extracted == allowed_models
    provenance = json.loads((package / 'LICENSES/PUBLIC-MODELS.json').read_text())
    for row in provenance:
        assert sha(package / row['path']) == row['sha256'], row['path']
    # FAISS's narrow Windows filename API does not handle every user-profile name.
    pipeline=package/'engines/rvc/rvc/infer/vc/pipeline.py'
    text=pipeline.read_text(encoding='utf-8')
    old='index = faiss.read_index(file_index)'
    assert old in text
    text=text.replace(old, 'index = faiss.deserialize_index(np.frombuffer(__import__("pathlib").Path(file_index).read_bytes(), dtype="uint8"))')
    pipeline.write_text(text,encoding='utf-8')
    for path in paths:
        path.unlink()
    print('Verified public base models and RVC source extracted; no personal models or recordings.', flush=True)


def runtime(package):
    target = package / 'runtime'
    target.mkdir()
    base = Path(sys.base_prefix)
    for path in base.iterdir():
        if path.is_file() and (path.suffix.lower() in {'.exe', '.dll', '.txt'}):
            shutil.copy2(path, target / path.name)
    for name in ['DLLs', 'Lib']:
        shutil.copytree(base / name, target / name, ignore=shutil.ignore_patterns(
            'site-packages', '__pycache__', 'test', 'tests', 'ensurepip', 'idlelib', 'turtledemo', 'tkinter'))
    site = target / 'Lib/site-packages'
    subprocess.run([sys.executable, '-m', 'pip', '--isolated', 'install', '--disable-pip-version-check',
                    '--no-cache-dir', '--no-compile', '--target', str(site), '-r', str(ROOT / 'requirements-windows.txt')], check=True)
    (target / 'python312._pth').write_text(
        'python312.zip\n.\nDLLs\nLib\nLib\\site-packages\n..\n..\\training\nimport site\n')
    subprocess.run([str(target / 'python.exe'), '-X', 'utf8', '-c',
                    'import sys,torch,scipy,PySide6,faiss,win32com.client;print(sys.prefix);print(torch.__version__)'], check=True)


def native(package, work):
    source = work / 'ace-source'
    build = work / 'ace-build'
    subprocess.run(['git', 'clone', '-c', 'core.autocrlf=false', '--filter=blob:none', '--no-checkout',
                    'https://github.com/ace-step/acestep.vst3.git', str(source)], check=True)
    subprocess.run(['git', '-C', str(source), 'checkout', '47c0b50dd77b32a3dfc481586a7df8c20e6735aa'], check=True)
    subprocess.run(['git', '-C', str(source), 'submodule', 'update', '--init', '--depth', '1'], check=True)
    revision = subprocess.check_output(['git', '-C', str(source / 'ggml'), 'rev-parse', 'HEAD'], text=True).strip()
    assert revision == '4d74a9a872510faeeb62eaf44e00b373160b3e57'
    patch = work / 'checkpoint-engine.patch'
    patch.write_bytes((ROOT / 'engine/checkpoint-engine.patch').read_bytes().replace(b'\r\n', b'\n'))
    subprocess.run(['git', '-C', str(source), 'apply', str(patch)], check=True)
    shutil.copy2(ROOT / 'engine/lms-checkpoint.h', source / 'src/lms-checkpoint.h')
    flags = f'/utf-8 /DNOMINMAX /DWIN32_LEAN_AND_MEAN /pathmap:{source}=. /pathmap:{build}=build'
    linker = '/MANIFEST:EMBED /MANIFESTINPUT:' + str(ROOT / 'engine/windows-utf8.manifest')
    subprocess.run(['cmake', '-S', str(source), '-B', str(build), '-A', 'x64',
        '-DCMAKE_CXX_FLAGS=' + flags + ' /EHsc', '-DCMAKE_C_FLAGS=' + flags,
        '-DCMAKE_EXE_LINKER_FLAGS=' + linker, '-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded',
        '-DGGML_CUDA=OFF', '-DGGML_VULKAN=OFF', '-DGGML_NATIVE=OFF', '-DGGML_OPENMP=OFF',
        '-DGGML_BACKEND_DL=ON', '-DGGML_CPU_ALL_VARIANTS=OFF', '-DGGML_AVX2=ON'], check=True)
    subprocess.run(['cmake', '--build', str(build), '--config', 'Release', '--target', 'ace-synth', '--parallel', '4'], check=True)
    target = package / 'engines/ace-step/native/checkpoint-engine'
    target.mkdir(parents=True)
    for pattern in ['ace-synth.exe', '*.dll']:
        for path in build.rglob(pattern):
            if 'Release' in path.parts and 'CMakeFiles' not in path.parts:
                shutil.copy2(path, target / path.name)
    assert (target / 'ace-synth.exe').is_file()
    remove_tree(source)
    remove_tree(build)


def external_tools(package, work):
    release = api('repos/BtbN/FFmpeg-Builds/releases/latest')
    asset = next(a for a in release['assets'] if a['name'] == 'ffmpeg-master-latest-win64-lgpl-shared.zip')
    downloaded = download(asset, work / 'ffmpeg.zip')
    with zipfile.ZipFile(downloaded) as archive:
        for name in archive.namelist():
            p = Path(name)
            if name.endswith('/'):
                continue
            if 'bin' in p.parts and (p.suffix.lower() == '.dll' or p.name in {'ffmpeg.exe', 'ffprobe.exe', 'ffplay.exe'}):
                target = package / 'runtime/tools' / p.name
            elif p.suffix.lower() in {'.txt', '.md'} or 'LICENSE' in p.name:
                target = package / 'LICENSES/FFmpeg' / p.name
            else:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))
    downloaded.unlink()
    for name in ['ffmpeg','ffprobe','ffplay']:
        subprocess.run([str(package/'runtime/tools'/(name+'.exe')),'-version'],check=True,stdout=subprocess.DEVNULL)
    prerequisites = package / 'prerequisites'
    download('https://aka.ms/vs/17/release/vc_redist.x64.exe', prerequisites / 'vc_redist.x64.exe')
    powershell_env = {key: value for key, value in os.environ.items() if key.casefold() != 'psmodulepath'}
    signature = subprocess.check_output(['powershell', '-NoProfile', '-Command',
        '$s=Get-AuthenticodeSignature -LiteralPath ' + "'" + str(prerequisites / 'vc_redist.x64.exe').replace("'", "''") +
        "'; if($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notlike '*Microsoft Corporation*'){exit 1};'verified'"], text=True, env=powershell_env)
    assert 'verified' in signature
    (package / 'LICENSES/WINDOWS-SOURCES.json').write_text(json.dumps({
        'python': {'version': sys.version, 'source': 'https://github.com/actions/python-versions'},
        'ffmpeg': {'asset': asset['browser_download_url'], 'sha256': asset.get('digest'),
                   'source': 'https://github.com/BtbN/FFmpeg-Builds'},
        'microsoft_vc_runtime': {'source': 'https://aka.ms/vs/17/release/vc_redist.x64.exe', 'signature': 'Microsoft Corporation, valid'}
    }, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--package', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args()
    assert os.name == 'nt' and sys.version_info[:2] == (3, 12)
    assert not args.package.exists()
    args.package.mkdir(parents=True)
    args.work.mkdir(parents=True, exist_ok=True)
    for path in source_files():
        target = args.package / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    native(args.package, args.work)
    public_assets(args.package, args.work)
    runtime(args.package)
    external_tools(args.package, args.work)
    for name in ['state', 'data/jobs', 'data/voices']:
        (args.package / name).mkdir(parents=True, exist_ok=True)
    print('Native Windows package assembled for validation:', args.package, flush=True)


if __name__ == '__main__':
    main()
