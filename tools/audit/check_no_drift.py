#!/usr/bin/env python3
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STAMP = ROOT / '.cache/generated.sha256'
RULES = {
    'relógio do host': r'steady_clock|system_clock|high_resolution_clock|clock_gettime|gettimeofday|\btime\(',
    'RNG do host': r'\brand\(|\bsrand\(|std::random_device|mt19937|uniform_(int|real)_distribution',
    'passo de tempo variável': r'(?i)\bdelta_?time\b|GetFrameTime\(',
    'exceção por fase': r'(?i)if\s*\([^)]*\b(stage|level)(_?(id|num|index))?\s*==\s*\d',
}
DIAGNOSTIC_USES = {
    ('runtime/overrides/dra2_overrides.cpp', 'relógio do host'): 2,
    ('runtime/parallel_gs/dra2_parallel_gs.cpp', 'relógio do host'): 1,
}


def generated_digest():
    digest = hashlib.sha256()
    for path in sorted((ROOT / 'generated').glob('*')):
        if path.name == 'vu1_recompiled.cpp' or not path.is_file():
            continue
        digest.update(path.name.encode() + b'\0')
        digest.update(path.read_bytes())
    return digest.hexdigest()


def main():
    if sys.argv[1:] == ['--stamp']:
        STAMP.parent.mkdir(exist_ok=True)
        STAMP.write_text(generated_digest() + '\n')
        return 0
    errors = []
    for path in sorted((ROOT / 'runtime').rglob('*')):
        if path.suffix not in ('.cpp', '.h', '.inc'):
            continue
        name = path.relative_to(ROOT).as_posix()
        text = path.read_text()
        for rule, pattern in RULES.items():
            lines = [n for n, line in enumerate(text.splitlines(), 1) if re.search(pattern, line)]
            if len(lines) > DIAGNOSTIC_USES.get((name, rule), 0):
                errors.append(f'{name}: {rule} nas linhas {lines}')
    if STAMP.exists() and STAMP.read_text().strip() != generated_digest():
        errors.append('generated/ difere da saída registrada do ps2_recomp')
    for error in errors:
        print(error, file=sys.stderr)
    print(f'check_no_drift: {len(errors)} erros')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main())
