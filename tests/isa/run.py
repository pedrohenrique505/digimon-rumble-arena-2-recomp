#!/usr/bin/env python3
import argparse
import json
import random
import shutil
import struct
import subprocess
import sys
from pathlib import Path

from unicorn import UC_ARCH_MIPS, UC_MODE_LITTLE_ENDIAN, UC_MODE_MIPS64, Uc
from unicorn import mips_const as mips

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / '.cache/isa'
BASE = 0x100000
STRIDE = 16
JR_RA = 0x03E00008
RS, RT, RD = 4, 5, 2


def r_type(funct, rs=RS, rt=RT, rd=RD, sa=0):
    return rs << 21 | rt << 16 | rd << 11 | sa << 6 | funct


def i_type(op, imm, rs=RS, rt=RD):
    return op << 26 | rs << 21 | rt << 16 | (imm & 0xFFFF)


def instructions():
    out = []
    for name, funct, kind in (('addu', 0x21, 's32'), ('subu', 0x23, 's32'), ('and', 0x24, 'u64'),
                              ('or', 0x25, 'u64'), ('xor', 0x26, 'u64'), ('nor', 0x27, 'u64'),
                              ('slt', 0x2A, 'u64'), ('sltu', 0x2B, 'u64'), ('daddu', 0x2D, 'u64'),
                              ('dsubu', 0x2F, 'u64'), ('sllv', 0x04, 's32'), ('srlv', 0x06, 's32'),
                              ('srav', 0x07, 's32'), ('dsllv', 0x14, 'u64'), ('dsrlv', 0x16, 'u64'),
                              ('dsrav', 0x17, 'u64')):
        out.append((name, r_type(funct), kind))
    for name, funct, kind in (('sll', 0x00, 's32'), ('srl', 0x02, 's32'), ('sra', 0x03, 's32'),
                              ('dsll', 0x38, 'u64'), ('dsrl', 0x3A, 'u64'), ('dsra', 0x3B, 'u64'),
                              ('dsll32', 0x3C, 'u64'), ('dsrl32', 0x3E, 'u64'), ('dsra32', 0x3F, 'u64')):
        for sa in (0, 1, 13, 31):
            out.append((f'{name} {sa}', r_type(funct, rs=0, sa=sa), kind))
    for name, op, kind in (('addiu', 0x09, 's32'), ('slti', 0x0A, 'u64'), ('sltiu', 0x0B, 'u64'),
                           ('andi', 0x0C, 'u64'), ('ori', 0x0D, 'u64'), ('xori', 0x0E, 'u64'),
                           ('daddiu', 0x19, 'u64')):
        for imm in (0, 1, 0x7FFF, 0x8000, 0xFFFF):
            out.append((f'{name} {imm:#x}', i_type(op, imm), kind))
    for imm in (0, 1, 0x7FFF, 0x8000, 0xFFFF):
        out.append((f'lui {imm:#x}', i_type(0x0F, imm, rs=0), 'u64'))
    for name, funct in (('mult', 0x18), ('multu', 0x19)):
        out.append((name, r_type(funct, rd=0), 'hilo'))
    for name, funct in (('div', 0x1A), ('divu', 0x1B)):
        out.append((name, r_type(funct, rd=0), 'div'))
    return out


def sext32(value):
    return (value & 0xFFFFFFFF | (0xFFFFFFFF00000000 if value & 0x80000000 else 0))


EDGES = (0, 1, 2, 0x7F, 0x80, 0x7FFF, 0x8000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
         0x100000000, 0x7FFFFFFFFFFFFFFF, 0x8000000000000000, 0xFFFFFFFFFFFFFFFF)


def operands(kind, rng, count):
    pairs = [(a, b) for a in EDGES for b in EDGES]
    pairs += [(rng.getrandbits(64), rng.getrandbits(64)) for _ in range(count)]
    if kind in ('s32', 'hilo', 'div'):
        pairs = [(sext32(a), sext32(b)) for a, b in pairs]
    if kind == 'div':
        pairs = [(a, b) for a, b in pairs
                 if b and not (a == sext32(0x80000000) and b == sext32(0xFFFFFFFF))]
    return pairs


def write_elf(path, words):
    text = b''.join(struct.pack('<4I', word, JR_RA, 0, 0) for word in words)
    names = b'\0.text\0.shstrtab\0'
    shoff = 0x1000 + len(text) + len(names)
    header = struct.pack('<4sBBBB8xHHIIIIIHHHHHH', b'\x7fELF', 1, 1, 1, 0, 2, 8, 1, BASE, 52,
                         shoff, 0x20920000, 52, 32, 1, 40, 3, 2)
    program = struct.pack('<8I', 1, 0x1000, BASE, BASE, len(text), len(text), 5, 0x1000)
    sections = bytes(40)
    sections += struct.pack('<10I', 1, 1, 6, BASE, 0x1000, len(text), 0, 0, 16, 0)
    sections += struct.pack('<10I', 7, 3, 0, 0, 0x1000 + len(text), len(names), 0, 0, 1, 0)
    path.write_bytes((header + program).ljust(0x1000, b'\0') + text + names + sections)


def recompile(cases, work=WORK):
    shutil.rmtree(work, ignore_errors=True)
    out = work / 'out'
    out.mkdir(parents=True)
    write_elf(work / 'isa.elf', [word for _, word, _ in cases])
    rows = ['Name,Start,End,Size']
    for i in range(len(cases)):
        start = BASE + i * STRIDE
        rows.append(f'isa_{i},0x{start:08X},0x{start + STRIDE:08X},{STRIDE}')
    (work / 'isa.csv').write_text('\n'.join(rows) + '\n')
    (work / 'isa.toml').write_text(
        f'[general]\ninput = "{work / "isa.elf"}"\noutput = "{out}/"\n'
        f'ghidra_output = "{work / "isa.csv"}"\nsingle_file_output = false\n'
        'patch_syscalls = false\npatch_cop0 = true\npatch_cache = true\nstubs = []\nskip = []\n')
    recompiler = ROOT / 'external/PS2Recomp/out/build/ps2xRecomp/ps2_recomp'
    subprocess.run([recompiler, work / 'isa.toml'], check=True, stdout=subprocess.DEVNULL)
    return out


HARNESS = '''#include <cstdio>
#include <cstring>
#include "ps2_runtime.h"
#include "ps2_recompiled_functions.h"
int main() {
    static R5900Context ctx;
    static uint8_t rdram[16];
    void (*const table[])(uint8_t *, R5900Context *, PS2Runtime *) = { @TABLE@ };
    uint64_t in[3], out[4];
    while (std::fread(in, sizeof(in), 1, stdin) == 1) {
        ctx = R5900Context{};
        ctx.pc = 0x100000u + static_cast<uint32_t>(in[0]) * 16u;
        ctx.r[4] = _mm_set_epi64x(0, static_cast<long long>(in[1]));
        ctx.r[5] = _mm_set_epi64x(0, static_cast<long long>(in[2]));
        std::memcpy(&ctx.f[12], &in[1], 4);
        std::memcpy(&ctx.f[13], &in[2], 4);
        ctx.vu0_vf[1] = _mm_set1_ps(ctx.f[12]);
        ctx.vu0_vf[2] = _mm_set1_ps(ctx.f[13]);
        table[in[0]](rdram, &ctx, nullptr);
        out[0] = static_cast<uint64_t>(_mm_cvtsi128_si64(ctx.r[2]));
        out[1] = ctx.lo;
        out[2] = ctx.hi;
        uint32_t bits;
        std::memcpy(&bits, &ctx.f[0], 4);
        uint32_t lane;
        std::memcpy(&lane, &ctx.vu0_vf[3], 4);
        out[3] = static_cast<uint64_t>(lane) << 32 | bits;
        std::fwrite(out, sizeof(out), 1, stdout);
    }
}
'''


def build_harness(out, cases, work=WORK):
    sources = sorted(p for p in out.glob('*.cpp') if p.name != 'register_functions.cpp')
    names = {}
    for source in sources:
        stem = source.stem
        if stem.startswith('isa_'):
            names[int(stem.split('_')[1])] = stem
    includes = ''.join(f'#include "{source.name}"\n' for source in sources)
    (out / 'harness.cpp').write_text(includes + HARNESS.replace('@TABLE@', ', '.join(names[i] for i in range(len(cases)))))
    runtime = ROOT / 'external/PS2Recomp/ps2xRuntime'
    command = ['g++', '-std=c++20', '-O1', '-march=x86-64-v3', '-fno-strict-aliasing', '-ffp-contract=off',
               f'-I{runtime / "include"}', f'-I{ROOT / "external/PS2Recomp/ps2xIOP/include"}', f'-I{runtime / "src/lib"}',
               f'-I{runtime / "src/lib/Kernel"}', f'-I{out}', str(out / 'harness.cpp'),
               '-o', str(work / 'harness')]
    subprocess.run(command, check=True)


def reference(uc, word, a, b):
    uc.mem_write(BASE, struct.pack('<I', word))
    for reg, value in ((mips.UC_MIPS_REG_2, 0), (mips.UC_MIPS_REG_4, a), (mips.UC_MIPS_REG_5, b),
                       (mips.UC_MIPS_REG_HI, 0), (mips.UC_MIPS_REG_LO, 0)):
        uc.reg_write(reg, value)
    uc.ctl_remove_cache(BASE, BASE + 8)
    uc.emu_start(BASE, BASE + 4, count=1)
    return tuple(uc.reg_read(r) for r in (mips.UC_MIPS_REG_2, mips.UC_MIPS_REG_LO, mips.UC_MIPS_REG_HI))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--random', type=int, default=500)
    parser.add_argument('--seed', type=int, default=21067)
    args = parser.parse_args()
    cases = instructions()
    build_harness(recompile(cases), cases)
    rng = random.Random(args.seed)
    inputs = [(i, a, b) for i, (_, _, kind) in enumerate(cases) for a, b in operands(kind, rng, args.random)]
    raw = subprocess.run([WORK / 'harness'], input=b''.join(struct.pack('<3Q', *t) for t in inputs),
                         check=True, capture_output=True).stdout
    uc = Uc(UC_ARCH_MIPS, UC_MODE_MIPS64 | UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(BASE, 0x1000)
    failures = {}
    for n, (i, a, b) in enumerate(inputs):
        name, word, kind = cases[i]
        expected = reference(uc, word, a, b)
        actual = struct.unpack_from('<3Q', raw, n * 32)[:3]
        if kind in ('hilo', 'div'):
            expected, actual = expected[1:], actual[1:]
        else:
            expected, actual = expected[:1], actual[:1]
        if expected != actual:
            failures.setdefault(name, [0, a, b, expected, actual])[0] += 1
    for name, (count, a, b, expected, actual) in failures.items():
        print(f'{name}: {count} divergências; a={a:#x} b={b:#x} '
              f'esperado={[hex(v) for v in expected]} obtido={[hex(v) for v in actual]}')
    mnemonics = {name.split()[0] for name, _, _ in cases}
    print(f'isa: {len(mnemonics)} instruções em {len(cases)} codificações, {len(inputs)} casos, '
          f'{len(failures)} codificações divergentes')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
