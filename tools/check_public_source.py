"""Audit the public allowlist and any Git index for private or oversized files."""
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from build_source import source_files


def check():
    files = source_files()
    allowed = {path.relative_to(ROOT).as_posix() for path in files}
    errors = []
    for path in files:
        if not path.is_file() or path.is_symlink():
            errors.append('Missing file or unexpected symlink: ' + str(path.relative_to(ROOT)))
            continue
        if path.stat().st_size > 5 * 1024 ** 2:
            errors.append('Unexpectedly large source file: ' + path.name)
            continue
        text = path.read_text()
        if re.search('/' + 'home' + r'/[^/\s]+/', text):
            errors.append('Personal home path in ' + str(path.relative_to(ROOT)))
        if re.search(r'(?i)(?:sk-[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,})', text):
            errors.append('Credential-like text in ' + str(path.relative_to(ROOT)))
    if (ROOT / '.git').exists():
        result = subprocess.run(['git', '-C', str(ROOT), 'ls-files', '--cached', '-z'],
                                check=True, capture_output=True, text=True)
        unexpected = set(filter(None, result.stdout.split('\0'))) - allowed
        errors.extend('File outside public allowlist in Git index: ' + name for name in sorted(unexpected))
    if errors:
        raise ValueError('\n'.join(errors))
    return len(files)


if __name__ == '__main__':
    print(f'Public source audit passed: {check()} allowlisted files; no private runtime data selected.')
