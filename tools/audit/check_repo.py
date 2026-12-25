#!/usr/bin/env python3
import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAGIC = {b'\x7fELF': 'executável ELF', b'RESET\0': 'imagem de IOP', b'\x01CD001': 'imagem de disco'}
MAX_BYTES = 1 << 20


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split('\0')[:-1]


def main():
    errors = [f'{name}: versionado, mas proibido pelo .gitignore'
              for name in git('ls-files', '-z', '-ci', '--exclude-standard')]
    tracked = [name for name in git('ls-files', '-z') if (ROOT / name).is_file()]
    for name in tracked:
        path = ROOT / name
        data = path.read_bytes()
        errors += [f'{name}: parece {kind}' for magic, kind in MAGIC.items() if data.startswith(magic)]
        if len(data) > MAX_BYTES:
            errors.append(f'{name}: {len(data)} bytes, acima do limite de {MAX_BYTES}')
        if path.suffix == '.py':
            try:
                ast.parse(data, name)
            except SyntaxError as error:
                errors.append(f'{name}: {error}')
        elif data.startswith(b'#!') and b'bash' in data.split(b'\n', 1)[0]:
            result = subprocess.run(['bash', '-n', path], capture_output=True, text=True)
            if result.returncode:
                errors.append(f'{name}: {result.stderr.strip()}')
    for error in errors:
        print(error, file=sys.stderr)
    print(f'check_repo: {len(tracked)} arquivos, {len(errors)} erros')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
