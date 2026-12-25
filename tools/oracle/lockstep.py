#!/usr/bin/env python3
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / '.cache/oracle'
GDB_SCRIPT = ROOT / 'tools/oracle/trace_gdb.py'
SETTLE = 30


def pcsx2_setup(appimage, bios, recompiler=True):
    extracted = CACHE / 'pcsx2'
    binary = extracted / 'squashfs-root/usr/bin/pcsx2-qt'
    if not binary.exists():
        extracted.mkdir(parents=True, exist_ok=True)
        subprocess.run([appimage, '--appimage-extract'], cwd=extracted, check=True, stdout=subprocess.DEVNULL)
    data = CACHE / 'pcsx2-data'
    shutil.rmtree(data, ignore_errors=True)
    config = data / 'PCSX2/inis'
    config.mkdir(parents=True)
    (data / 'bios').mkdir()
    shutil.copy(bios, data / 'bios' / bios.name)
    ini = f'''[UI]
SettingsVersion = 1
SetupWizardIncomplete = false
ConfirmShutdown = false
[Folders]
Bios = {data / 'bios'}
[Filenames]
BIOS = {bios.name}
[EmuCore]
EnableFastBoot = true
[EmuCore/CPU/Recompiler]
EnableEE = {str(recompiler).lower()}
EnableFastmem = false
[EmuCore/GS]
Renderer = 12
[SPU2/Output]
Backend = Null
[MemoryCards]
Slot1_Enable = false
Slot2_Enable = false
[Pad]
MultitapPort1 = false
MultitapPort2 = false
[Pad1]
Type = DualShock2
[Pad2]
Type = DualShock2
[AutoUpdater]
CheckAtStartup = false
'''
    (config / 'PCSX2.ini').write_text(ini)
    return binary, data


def kill_session(session):
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if os.getsid(int(entry.name)) == session:
                os.kill(int(entry.name), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def game_sandbox():
    sandbox = CACHE / 'game'
    shutil.rmtree(sandbox, ignore_errors=True)
    sandbox.mkdir(parents=True)
    for entry in (ROOT / 'game').iterdir():
        if entry.name not in ('mc0', 'mc1', 'imgui.ini'):
            (sandbox / entry.name).symlink_to(entry)
    return sandbox


def discard(output):
    for path in CACHE.glob(output.name + '*'):
        path.unlink()


def capture(target, output, command, cwd, env, args):
    env = dict(env, ORACLE_TARGET=target, ORACLE_OUTPUT=str(output),
               ORACLE_FRAMES=str(args.frames), ORACLE_EVERY=str(args.verify), ORACLE_DUMP=str(args.dump),
               ORACLE_PAD=env.get('ORACLE_PAD', ''))
    log = Path(f'{output}.log')
    with open(log, 'w') as stream:
        process = subprocess.Popen(
            ['xvfb-run', '-a', 'gdb', '-q', '-nx', '-batch', '-x', str(GDB_SCRIPT), '--args', *command],
            cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            process.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            print(f'{target}: tempo esgotado, veja {log}', file=sys.stderr)
        finally:
            kill_session(process.pid)
    records = load(output)
    print(f'{target}: {len(records)} amostras em {output}')
    return records


def load(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.endswith('}')]


def merge(outputs, target):
    frames, counts, disc = {}, {}, {}
    for output in outputs:
        frames.update({r['frame']: r for r in load(output)})
        for line in Path(f'{output}.count').read_text().splitlines():
            frame, pc, value = line.split()
            counts.setdefault((int(frame), int(value)), pc)
        reads = {}
        for line in Path(f'{output}.disc').read_text().splitlines():
            reads.setdefault(int(line.split()[0]), []).append(line)
        for frame, found in reads.items():
            disc[frame] = max(disc.get(frame, []), found, key=len)
    records = [frames[f] for f in sorted(frames)]
    target.write_text(''.join(json.dumps(r) + '\n' for r in records))
    Path(f'{target}.count').write_text(''.join(f'{f} {counts[f, v]} {v}\n' for f, v in counts_in_order(counts)))
    Path(f'{target}.disc').write_text(''.join(f'{f}\n' for frame in sorted(disc) for f in disc[frame]))
    print(f'oracle: {len(records)} quadros e {len(counts)} leituras de Count em {target}')


def counts_in_order(counts):
    start = min(v for f, v in counts if f == 0)
    return sorted(counts, key=lambda key: (key[0], key[1] - start & 0xFFFFFFFF))


def compare(expected, actual, ram_map, samples):
    starts = {s['name']: int(s['start'], 16) for s in ram_map['sections']}
    results = {r['frame']: r for r in actual}
    common = [r for r in expected if r['frame'] in results]
    if not common or len(common) < samples * 0.9:
        return f'poucos quadros em comum: {len(common)} de {samples}', len(common)
    since, transient, last = {}, {}, common[-1]['frame']
    deadline = {int(e['page'], 16): e['until_frame'] for e in ram_map['settling']}
    for reference in common:
        frame, different = reference['frame'], set()
        for name, section in reference['sections'].items():
            other = results[frame]['sections'][name]
            different |= {starts[name] + i * 4096
                          for i, (a, b) in enumerate(zip(section['pages'], other['pages'])) if a != b}
        for page in since.keys() - different:
            transient.setdefault(page, []).append((since.pop(page), frame))
        for page in different:
            since.setdefault(page, frame)
        stuck = sorted((first, page) for page, first in since.items()
                       if frame > deadline.get(page, 0) and (frame - first >= SETTLE or frame == last))
        if stuck:
            return f'divergência desde o quadro {stuck[0][0]}: páginas {[hex(p) for _, p in stuck]}', len(common)
    for page, spans in sorted(transient.items()):
        print(f'passageira em {page:#x}: ' + ', '.join(f'{a} a {b - 1}' for a, b in spans[:8]))
    return None, len(common)


def show_bytes(oracle, recomp, ram_map, limit=40):
    for section in ram_map['sections']:
        sources = [f'{oracle}.0', f'{oracle}.1']
        found = [p for p in sources if Path(f"{p}{section['name']}.bin").exists()]
        paths = [Path(f"{p}{section['name']}.bin") for p in (*found[:1], recomp)]
        if not found or not all(p.exists() for p in paths):
            continue
        a, b = (p.read_bytes() for p in paths)
        start = int(section['start'], 16)
        skip = [(int(e['start'], 16), int(e['end'], 16)) for e in ram_map['excluded']]
        words = [i for i in range(0, len(a), 4) if a[i:i + 4] != b[i:i + 4]
                 and not any(low <= start + i < high for low, high in skip)]
        print(f"{section['name']}: {len(words)} palavras diferentes")
        for i in words[:limit]:
            print(f'  {start + i:#x}: oráculo {a[i:i + 4][::-1].hex()} recomp {b[i:i + 4][::-1].hex()}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--frames', type=int, default=300)
    parser.add_argument('--verify', type=int, default=1)
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--dump', type=int, default=0)
    parser.add_argument('--pad', type=Path, help='roteiro de controle: "quadro botões_hex" por linha')
    parser.add_argument('--only', choices=('oracle', 'recomp', 'compare'))
    parser.add_argument('--iso', type=Path, default=os.environ.get('DRA2_ISO'))
    parser.add_argument('--bios', type=Path, default=os.environ.get('DRA2_BIOS'))
    parser.add_argument('--pcsx2', type=Path, default=Path.home() / 'Applications/PCSX2.AppImage')
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    oracle = CACHE / 'pcsx2.oracle.jsonl'
    recomp = CACHE / 'recomp.jsonl'
    if args.only in (None, 'oracle'):
        if not args.iso or not args.bios:
            parser.error('informe --iso e --bios (ou DRA2_ISO e DRA2_BIOS)')
        binary, data = pcsx2_setup(args.pcsx2, args.bios.resolve())
        discard(oracle)
        env = dict(os.environ, XDG_CONFIG_HOME=str(data), QT_QPA_PLATFORM='xcb',
                   LD_LIBRARY_PATH=str(binary.parents[1] / 'lib'))
        env.pop('WAYLAND_DISPLAY', None)
        if args.pad:
            env['ORACLE_PAD'] = str(args.pad.resolve())
        parts = [oracle.with_name(f'{oracle.name}.{i}') for i in range(2)]
        command = [str(binary), '-batch', '-nogui', '-fastboot', '--', str(args.iso.resolve())]
        with ThreadPoolExecutor() as pool:
            list(pool.map(lambda part: capture('oracle', part, command, binary.parent, env, args), parts))
        merge(parts, oracle)
    if args.only in (None, 'recomp'):
        discard(recomp)
        game = game_sandbox()
        env = dict(os.environ)
        env.pop('WAYLAND_DISPLAY', None)
        env['DRA2_COUNT_REPLAY'] = f'{oracle}.count'
        env['DRA2_DISC_REPLAY'] = f'{oracle}.disc'
        if args.pad:
            env['DRA2_PAD_FRAMES'] = str(args.pad.resolve())
        if args.iso:
            env['DRA2_ISO'] = str(args.iso.resolve())
        capture('recomp', recomp, [str(ROOT / 'build/dra2'), str(game / 'SLUS_210.67')],
                game, env, args)
    if args.only in (None, 'compare'):
        expected, actual = load(oracle), load(recomp)
        if not expected:
            print('sem traço do oráculo', file=sys.stderr)
            return 2
        ram_map = json.loads((ROOT / 'docs/ram-map.json').read_text())
        problem, common = compare(expected, actual, ram_map, args.frames // args.verify)
        if args.dump:
            show_bytes(oracle, recomp, ram_map)
        print(problem or f'lockstep: {common} quadros sem divergência persistente')
        return 1 if problem else 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
