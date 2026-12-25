#!/usr/bin/env python3
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha256(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    manifest = json.loads((ROOT / 'docs/binary-manifest.json').read_text())
    ram_map = json.loads((ROOT / 'docs/ram-map.json').read_text())
    errors = []
    checked = 0
    for name, expected in manifest['files'].items():
        if name == 'iso' and not os.environ.get('DRA2_ISO'):
            print('check_inputs: ISO não conferida (defina DRA2_ISO)')
            continue
        path = Path(os.environ['DRA2_ISO']) if name == 'iso' else ROOT / name
        if not path.is_file():
            errors.append(f'{name}: ausente')
            continue
        checked += 1
        if sha256(path) != expected['sha256']:
            errors.append(f'{name}: SHA-256 diferente do manifesto')
    elf = ROOT / 'game/SLUS_210.67'
    if elf.is_file():
        data = elf.read_bytes()
        gp = int(ram_map['gp'], 16)
        for entry in ram_map['globals']:
            for ins in entry['evidence']:
                pc = int(ins['pc'], 16)
                word = struct.unpack_from('<I', data, pc - 0x100000 + 0x1000)[0]
                imm = (word & 0xFFFF) - ((word & 0x8000) << 1)
                if word != int(ins['word'], 16):
                    errors.append(f"{entry['name']}: instrução em {ins['pc']} mudou")
                elif (word >> 21) & 31 != 28 or gp + imm != int(entry['address'], 16):
                    errors.append(f"{entry['name']}: {ins['pc']} não referencia {entry['address']}")
    for error in errors:
        print(error, file=sys.stderr)
    print(f'check_inputs: {checked} arquivos, {len(errors)} erros')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
