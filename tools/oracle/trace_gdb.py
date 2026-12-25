import hashlib
import json
import os
import zlib
from pathlib import Path

import gdb

ROOT = Path(__file__).resolve().parents[2]
RAM_MAP = json.loads((ROOT / 'docs/ram-map.json').read_text())
TARGET = os.environ['ORACLE_TARGET']
OUTPUT = open(os.environ['ORACLE_OUTPUT'], 'w', buffering=1)
FRAMES = int(os.environ['ORACLE_FRAMES'])
EVERY = int(os.environ['ORACLE_EVERY'])
COUNTER = int(next(g for g in RAM_MAP['globals'] if g['name'] == 'frame_counter')['address'], 16)
PAGE = 4096
MAX_MISSED = 8
DUMP = int(os.environ.get('ORACLE_DUMP', '0'))


class Watch(gdb.Breakpoint):
    def __init__(self, base):
        super().__init__(f'*(unsigned int*){base + COUNTER:#x}', gdb.BP_WATCHPOINT, gdb.WP_WRITE)
        self.base = base
        self.last = 0

    def stop(self):
        memory = gdb.selected_inferior()
        value = int.from_bytes(memory.read_memory(self.base + COUNTER, 4).tobytes(), 'little')
        if not self.last < value <= self.last + MAX_MISSED:
            return False
        self.last = value
        if value == DUMP:
            for section in RAM_MAP['sections']:
                data = memory.read_memory(self.base + int(section['start'], 16), int(section['size'], 16))
                Path(f"{os.environ['ORACLE_OUTPUT']}{section['name']}.bin").write_bytes(data.tobytes())
        if value % EVERY == 0:
            record = {'frame': value, 'sections': {}}
            for section in RAM_MAP['sections']:
                if not section['lockstep']:
                    continue
                start, size = int(section['start'], 16), int(section['size'], 16)
                data = memory.read_memory(self.base + start, size).tobytes()
                record['sections'][section['name']] = {
                    'sha256': hashlib.sha256(data).hexdigest(),
                    'pages': [zlib.crc32(data[i:i + PAGE]) for i in range(0, size, PAGE)],
                }
            OUTPUT.write(json.dumps(record) + '\n')
        return value >= FRAMES


class RecompStart(gdb.Breakpoint):
    base = None

    def stop(self):
        self.base = int(gdb.parse_and_eval('$rdi'))
        return True


class EmulatorStart(gdb.Breakpoint):
    base = None

    def stop(self):
        self.base = int(gdb.parse_and_eval("*(unsigned long*)&'EEmem'"))
        return self.base != 0


gdb.execute('set pagination off')
gdb.execute('set confirm off')
gdb.execute('set breakpoint pending on')
for name in ('SIGSEGV', 'SIGUSR1', 'SIGUSR2', 'SIGPIPE', 'SIG34', 'SIG35', 'SIG36'):
    gdb.execute(f'handle {name} nostop noprint pass')
if TARGET == 'recomp':
    start = RecompStart('FUN_003a2460_0x3a2460')
    gdb.execute('run')
else:
    gdb.execute('starti')
    start = EmulatorStart("*(unsigned long*)&'EEmem'", gdb.BP_WATCHPOINT, gdb.WP_WRITE)
    gdb.execute('continue')
if start.base:
    start.enabled = False
    Watch(start.base)
    gdb.execute('continue')
OUTPUT.close()
gdb.execute('kill')
