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
GLOBALS = {g['name']: int(g['address'], 16) for g in RAM_MAP['globals']}
COUNTER, LAST_COUNT = GLOBALS['frame_counter'], GLOBALS['last_count']
ENTRY, ENTRY_WORD = 0x100008, 0x70000C28
GUEST_PC = 680
READ_DONE = range(0x3EA170, 0x3EA1DC)
PAGE = 4096
MAX_MISSED = 8
DUMP = int(os.environ.get('ORACLE_DUMP', '0'))
PAD = [tuple(int(v, b) for v, b in zip(line.split(), (10, 16)))
       for line in Path(os.environ['ORACLE_PAD']).read_text().splitlines()] if os.environ.get('ORACLE_PAD') else []
EXCLUDED = [(int(e['start'], 16), int(e['end'], 16)) for e in RAM_MAP['excluded']]
BINDS = (8, 14, 15, 9, 0, 1, 2, 3, 11, 13, 10, 12, 4, 5, 6, 7)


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
                data = bytearray(memory.read_memory(self.base + start, size).tobytes())
                for low, high in EXCLUDED:
                    if start <= low < start + size:
                        data[low - start:high - start] = bytes(high - low)
                record['sections'][section['name']] = {
                    'sha256': hashlib.sha256(data).hexdigest(),
                    'pages': [zlib.crc32(data[i:i + PAGE]) for i in range(0, size, PAGE)],
                }
            OUTPUT.write(json.dumps(record) + '\n')
        return value >= FRAMES or TARGET == 'oracle' and bool(PAD) and value >= PAD[0][0]


class CountWatch(gdb.Breakpoint):
    address = LAST_COUNT
    suffix = '.count'

    def __init__(self, base):
        super().__init__(f'*(unsigned int*){base + self.address:#x}', gdb.BP_WATCHPOINT, gdb.WP_WRITE)
        self.base = base
        self.output = open(os.environ['ORACLE_OUTPUT'] + self.suffix, 'w', buffering=1)

    def word(self, address):
        return int.from_bytes(gdb.selected_inferior().read_memory(address, 4).tobytes(), 'little')

    def stop(self):
        if self.word(self.base + ENTRY) == ENTRY_WORD:
            pc = int(gdb.parse_and_eval(f"*(unsigned int*)((char*)&'_cpuRegistersPack' + {GUEST_PC})"))
            self.output.write(f'{self.word(self.base + COUNTER)} {pc:x} {self.word(self.base + LAST_COUNT)}\n')
        return False


class DiscWatch(CountWatch):
    address = GLOBALS['read_done_tail']
    suffix = '.disc'

    def stop(self):
        pc = int(gdb.parse_and_eval(f"*(unsigned int*)((char*)&'_cpuRegistersPack' + {GUEST_PC})"))
        if pc in READ_DONE and self.word(self.base + ENTRY) == ENTRY_WORD:
            self.output.write(f'{self.word(self.base + COUNTER)} {self.word(self.base + LAST_COUNT)}\n')
        return False


def press(buttons):
    for bit, bind in enumerate(BINDS):
        value = '1.0f' if buttons >> bit & 1 else '0.0f'
        gdb.execute(f"call (void)((void(*)(unsigned, unsigned, float))&'Pad::SetControllerState')(0, {bind}, {value})",
                    to_string=True)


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
    watch = Watch(start.base)
    if TARGET == 'oracle':
        CountWatch(start.base)
        DiscWatch(start.base)
    while watch.last < FRAMES and gdb.selected_inferior().pid:
        gdb.execute('continue')
        while TARGET == 'oracle' and PAD and watch.last >= PAD[0][0]:
            press(PAD.pop(0)[1])
OUTPUT.close()
gdb.execute('kill')
