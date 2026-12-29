"""Split a large offline installer into verified assets suitable for GitHub Releases."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil


def prepare(installer, output, part_bytes=1024 ** 3):
    installer, output = Path(installer), Path(output)
    if not re.fullmatch(r'LocalMusicStudio-[0-9A-Za-z.+-]+-(?:Linux-x86_64\.run|Windows-x86_64\.zip)', installer.name):
        raise ValueError('Select a versioned Local Music Studio Linux or Windows package')
    if not installer.is_file() or installer.stat().st_size == 0:
        raise ValueError('Installer is missing or empty')
    if not 1 <= part_bytes <= 1024 ** 3:
        raise ValueError('Part size must be between one byte and one GiB')
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    full = hashlib.sha256()
    before = installer.stat()
    try:
        with installer.open('rb') as source:
            number = 0
            while True:
                data = source.read(min(8 * 1024 ** 2, part_bytes))
                if not data:
                    break
                number += 1
                part = output / (installer.name + f'.part{number:03d}')
                part_sha = hashlib.sha256()
                size = 0
                with part.open('xb') as out:
                    while data:
                        out.write(data)
                        full.update(data)
                        part_sha.update(data)
                        size += len(data)
                        if size == part_bytes:
                            break
                        data = source.read(min(8 * 1024 ** 2, part_bytes - size))
                rows.append({'file': part.name, 'bytes': size, 'sha256': part_sha.hexdigest()})
        after = installer.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise RuntimeError('Installer changed while splitting; do not publish these parts')
        manifest = {'installer': installer.name, 'bytes': before.st_size,
                    'sha256': full.hexdigest(), 'parts': rows}
        (output / 'parts.json').write_text(json.dumps(manifest, indent=2) + '\n')
        shutil.copy2(Path(__file__).with_name('reassemble_installer.py'), output / 'reassemble-installer.py')
        (output / 'SHA256SUMS').write_text(''.join(row['sha256'] + '  ' + row['file'] + '\n' for row in rows))
        return manifest
    except Exception:
        # Retain incomplete parts for inspection; never remove the input installer.
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--installer', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    manifest = prepare(args.installer, args.output)
    print(f'Prepared {len(manifest["parts"])} verified parts in {args.output}')
