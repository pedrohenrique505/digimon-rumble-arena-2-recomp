#!/usr/bin/env python3
import argparse
import json
import os
import random
import re
import struct
import subprocess
import sys
from pathlib import Path

import run

ROOT = run.ROOT
WORK = ROOT / '.cache/fpu'
FIXTURE = ROOT / 'tests/isa/fpu.oracle.jsonl'
CASES = 661
CODE, FLAG, INPUTS, OUTPUTS = 0x100000, 0x180000, 0x200000, 0x300000
EDGES = (0x00000000, 0x80000000, 0x00000001, 0x807FFFFF, 0x00800000, 0x3F800000, 0xBF800000,
         0x3F800001, 0x40400000, 0x3EAAAAAB, 0x4B800000, 0x7F7FFFFF, 0xFF7FFFFF, 0x7F800000,
         0xFF800000, 0x7FC00000, 0xFFFFFFFF, 0x4F000000, 0xCF000000)
OPS = {'abs.s': 0x05, 'neg.s': 0x07, 'cvt.w.s': 0x24, 'max.s': 0x28, 'min.s': 0x29}
HARDWARE_OPS = {'add': 0x00, 'sub': 0x01, 'mul': 0x02, 'div': 0x03, 'sqrt': 0x04, 'rsqrt': 0x16}
HARDWARE = ROOT / 'external/PS2Recomp/ps2xTest/src/ps2_float_hw_vectors.inc'
CVT_S_W = 0x11 << 26 | 0x14 << 21 | 12 << 11 | 0x20
VU0 = {'vadd': 0x28, 'vmul': 0x2A, 'vsub': 0x2C}


def encode(funct):
    fs = 0 if funct == 0x04 else 12
    ft = 0 if funct in (0x05, 0x07, 0x24) else 13
    return 0x11 << 26 | 0x10 << 21 | ft << 16 | fs << 11 | funct


def cases():
    tests = [(name, encode(funct)) for name, funct in OPS.items()]
    tests += [(f'{name}.s', encode(HARDWARE_OPS[name])) for name in ('add', 'sub', 'mul')]
    tests += [('cvt.s.w', CVT_S_W)]
    tests += [(name, 0x12 << 26 | 0x1F << 21 | 2 << 16 | 1 << 11 | 3 << 6 | funct) for name, funct in VU0.items()]
    return tests


def normal(rng, exponent):
    return rng.getrandbits(1) << 31 | exponent << 23 | rng.getrandbits(23)


def operands(name):
    rng = random.Random(21067)
    if name in OPS:
        pairs = [(a, b) for a in EDGES for b in EDGES]
        return pairs + [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(300)]
    if name == 'cvt.s.w':
        return [(rng.getrandbits(32), 0) for _ in range(CASES)]
    pairs = []
    for _ in range(CASES):
        exponent = rng.randint(70, 150)
        pairs.append((normal(rng, exponent), normal(rng, exponent + rng.randint(-30, 30))))
    return pairs


def lui(rt, value):
    return 0x0F << 26 | rt << 16 | value >> 16


def itype(op, rs, rt, imm):
    return op << 26 | rs << 21 | rt << 16 | (imm & 0xFFFF)


def driver():
    words = []
    for index, (name, word) in enumerate(cases()):
        load = [itype(0x31, 8, 12, 0), itype(0x31, 8, 13, 4), 0]
        store = [0, itype(0x39, 9, 0, 0)]
        if name in VU0:
            load = [itype(0x23, 8, 11, 0), itype(0x23, 8, 12, 4), 0x48A00000 | 11 << 16 | 1 << 11,
                    0x48A00000 | 12 << 16 | 2 << 11]
            store = [0x48200000 | 11 << 16 | 3 << 11, itype(0x2B, 9, 11, 0)]
        body = [*load, word, *store, itype(0x09, 8, 8, 8), itype(0x09, 9, 9, 4), itype(0x09, 10, 10, -1)]
        words += [lui(8, INPUTS + index * 0x10000), lui(9, OUTPUTS + index * 0x10000), itype(0x09, 0, 10, CASES),
                  *body, itype(0x05, 10, 0, -len(body) - 1), 0]
    words += [lui(8, FLAG), lui(9, 0x600D0000), itype(0x0D, 9, 9, 0xC0DE), itype(0x2B, 8, 9, 0),
              0x1000FFFF, 0]
    return words


def write_driver_elf(path):
    code = struct.pack(f'<{len(driver())}I', *driver())
    data = b''.join(b''.join(struct.pack('<2I', *pair) for pair in operands(name)).ljust(0x10000, b'\0')
                    for name, _ in cases())
    header = struct.pack('<4sBBBB8xHHIIIIIHHHHHH', b'\x7fELF', 1, 1, 1, 0, 2, 8, 1, CODE, 52,
                         0, 0x20920000, 52, 32, 2, 40, 0, 0)
    programs = struct.pack('<8I', 1, 0x1000, CODE, CODE, len(code), len(code), 5, 0x1000)
    programs += struct.pack('<8I', 1, 0x2000, INPUTS, INPUTS, len(data), len(data), 6, 0x1000)
    path.write_bytes((header + programs).ljust(0x1000, b'\0') + code.ljust(0x1000, b'\0') + data)


def capture(args, recompiler):
    sys.path.insert(0, str(ROOT / 'tools/oracle'))
    import lockstep

    lockstep.CACHE.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    elf, dump = WORK / 'driver.elf', WORK / 'dump.bin'
    write_driver_elf(elf)
    dump.unlink(missing_ok=True)
    binary, data = lockstep.pcsx2_setup(args.pcsx2, args.bios.resolve(), recompiler)
    env = dict(os.environ, XDG_CONFIG_HOME=str(data), QT_QPA_PLATFORM='xcb',
               LD_LIBRARY_PATH=str(binary.parents[1] / 'lib'), ORACLE_FLAG=hex(FLAG),
               ORACLE_START=hex(OUTPUTS), ORACLE_SIZE=str(len(cases()) * 0x10000), ORACLE_OUTPUT=str(dump))
    env.pop('WAYLAND_DISPLAY', None)
    with open(WORK / 'pcsx2.log', 'w') as log:
        subprocess.run(['xvfb-run', '-a', 'gdb', '-q', '-nx', '-batch', '-x',
                        str(ROOT / 'tools/oracle/dump_gdb.py'), '--args', str(binary), '-batch',
                        '-nogui', '-fastboot', '--', str(elf)],
                       env=env, cwd=binary.parent, stdout=log, stderr=subprocess.STDOUT, timeout=600)
    return dump.read_bytes()


def record(args):
    interpreter, recompiler = capture(args, False), capture(args, True)
    with open(FIXTURE, 'w') as out:
        for index, (name, _) in enumerate(cases()):
            raw = interpreter if name in OPS else recompiler
            values = struct.unpack_from(f'<{CASES}I', raw, index * 0x10000)
            out.write(json.dumps({'op': name, 'results': ''.join(f'{v:08x}' for v in values)}) + '\n')
    print(f'fpu: {len(cases())} instruções x {CASES} casos gravados em {FIXTURE}')
    return 0


def hardware_vectors():
    pattern = re.compile(r'\{"(\w+)", 0x(\w+)u, 0x(\w+)u, 0x(\w+)u, (\d)\}')
    vectors = [(op, int(a, 16), int(b, 16), int(r, 16), int(known))
               for op, a, b, r, known in pattern.findall(HARDWARE.read_text())]
    if {op for op, *_ in vectors} != set(HARDWARE_OPS):
        sys.exit(f'fpu: vetores de hardware ausentes ou em outro formato em {HARDWARE}')
    return vectors


def check():
    recorded = {r['op']: r['results'] for r in map(json.loads, FIXTURE.read_text().splitlines())}
    tests = [(name, word, 'fpu') for name, word in cases()]
    tests += [(name, encode(funct), 'fpu') for name, funct in HARDWARE_OPS.items()]
    names = [name for name, _, _ in tests]
    rows = [(name, a, b, int(recorded[name][n * 8:n * 8 + 8], 16), 0)
            for name, _ in cases() for n, (a, b) in enumerate(operands(name))]
    rows += hardware_vectors()
    out = run.recompile(tests, WORK)
    run.build_harness(out, tests, WORK)
    inputs = [(names.index(op), 0, a) if op == 'sqrt' else (names.index(op), a, b) for op, a, b, _, _ in rows]
    raw = subprocess.run([WORK / 'harness'], input=b''.join(struct.pack('<3Q', *t) for t in inputs),
                         check=True, capture_output=True).stdout
    failures, known_gaps = {}, {}
    for n, (op, a, b, want, known) in enumerate(rows):
        got = struct.unpack_from('<2I', raw, n * 32 + 24)[op in VU0]
        if want == got:
            continue
        if known == 2 or known == 1 and abs(want - got) == 1:
            known_gaps[known] = known_gaps.get(known, 0) + 1
        else:
            failures.setdefault(op, [0, a, b, want, got])[0] += 1
    for name, (count, a, b, want, got) in failures.items():
        print(f'{name}: {count} divergências; fs={a:08x} ft={b:08x} esperado={want:08x} obtido={got:08x}')
    for known, label in ((1, 'arredondamento do último bit'), (2, 'operando denormal')):
        if known in known_gaps:
            print(f'lacuna conhecida ({label}): {known_gaps[known]} casos')
    print(f'fpu: {len(rows)} casos, {len(failures)} instruções divergentes')
    return 1 if failures else 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--bios', type=Path, default=os.environ.get('DRA2_BIOS'))
    parser.add_argument('--pcsx2', type=Path, default=Path.home() / 'Applications/PCSX2.AppImage')
    args = parser.parse_args()
    if args.record and not args.bios:
        parser.error('informe --bios (ou DRA2_BIOS)')
    return record(args) if args.record else check()


if __name__ == '__main__':
    sys.exit(main())
