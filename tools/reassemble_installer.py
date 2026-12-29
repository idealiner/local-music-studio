"""Verify release parts and reconstruct an installer without executing it."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def reassemble(directory):
    directory = Path(directory)
    manifest = json.loads((directory / 'parts.json').read_text())
    name = manifest['installer']
    if not re.fullmatch(r'LocalMusicStudio-[0-9A-Za-z.+-]+-(?:Linux-x86_64\.run|Windows-x86_64\.zip)', name):
        raise ValueError('Unexpected installer filename')
    target = directory / name
    partial = target.with_suffix(target.suffix + '.partial')
    if target.exists() or partial.exists():
        raise FileExistsError('An installer or incomplete output already exists; inspect it first')
    full = hashlib.sha256()
    total = 0
    try:
        with partial.open('xb') as out:
            for number, row in enumerate(manifest['parts'], 1):
                expected_name = name + f'.part{number:03d}'
                if row['file'] != expected_name:
                    raise ValueError('Unexpected or out-of-order part filename')
                part_sha = hashlib.sha256()
                size = 0
                with (directory / expected_name).open('rb') as source:
                    while data := source.read(8 * 1024 ** 2):
                        part_sha.update(data)
                        full.update(data)
                        out.write(data)
                        size += len(data)
                if size != row['bytes'] or part_sha.hexdigest() != row['sha256']:
                    raise ValueError('Part failed integrity verification: ' + expected_name)
                total += size
        if total != manifest['bytes'] or full.hexdigest() != manifest['sha256']:
            raise ValueError('Reconstructed installer failed integrity verification')
        partial.chmod(0o755)
        partial.rename(target)
        return target
    except Exception:
        partial.unlink(missing_ok=True)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    print('Verified installer:', reassemble(args.directory))
    print('The installer has not been run. Follow START-HERE.txt to install.')
