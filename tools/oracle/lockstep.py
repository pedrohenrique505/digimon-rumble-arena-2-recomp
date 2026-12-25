#!/usr/bin/env python3
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / '.cache/oracle'
GDB_SCRIPT = ROOT / 'tools/oracle/trace_gdb.py'


def pcsx2_setup(appimage, bios):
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
EnableEE = true
EnableFastmem = false
[EmuCore/GS]
Renderer = 12
[SPU2/Output]
Backend = Null
[MemoryCards]
Slot1_Enable = false
Slot2_Enable = false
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
               ORACLE_FRAMES=str(args.frames), ORACLE_EVERY=str(args.verify), ORACLE_DUMP=str(args.dump))
    log = output.with_suffix('.log')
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


def compare(expected, actual, ram_map, samples):
    starts = {s['name']: int(s['start'], 16) for s in ram_map['sections']}
    results = {r['frame']: r for r in actual}
    common = [r for r in expected if r['frame'] in results]
    if not common or len(common) < samples * 0.9:
        return f'poucos quadros em comum: {len(common)} de {samples}', len(common)
    for reference in common:
        for name, section in reference['sections'].items():
            other = results[reference['frame']]['sections'][name]
            if section['sha256'] == other['sha256']:
                continue
            pages = [i for i, (a, b) in enumerate(zip(section['pages'], other['pages'])) if a != b]
            return (f"divergência no quadro {reference['frame']}, {name}: {len(pages)} páginas, "
                    f"primeira em {starts[name] + pages[0] * 4096:#x}"), len(common)
    return None, len(common)


def show_bytes(oracle, recomp, ram_map, limit=40):
    for section in ram_map['sections']:
        paths = [Path(f"{p}{section['name']}.bin") for p in (oracle, recomp)]
        if not all(p.exists() for p in paths):
            continue
        a, b = (p.read_bytes() for p in paths)
        words = [i for i in range(0, len(a), 4) if a[i:i + 4] != b[i:i + 4]]
        print(f"{section['name']}: {len(words)} palavras diferentes")
        for i in words[:limit]:
            address = int(section['start'], 16) + i
            print(f'  {address:#x}: oráculo {a[i:i + 4][::-1].hex()} recomp {b[i:i + 4][::-1].hex()}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--frames', type=int, default=300)
    parser.add_argument('--verify', type=int, default=1)
    parser.add_argument('--timeout', type=int, default=600)
    parser.add_argument('--dump', type=int, default=0)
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
        capture('oracle', oracle, [str(binary), '-batch', '-nogui', '-fastboot', '--', str(args.iso.resolve())],
                binary.parent, env, args)
    if args.only in (None, 'recomp'):
        discard(recomp)
        game = game_sandbox()
        env = dict(os.environ)
        env.pop('WAYLAND_DISPLAY', None)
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
        print(problem or f'lockstep: {common} amostras idênticas')
        return 1 if problem else 0
    return 0


if __name__ == '__main__':
    sys.exit(main())
