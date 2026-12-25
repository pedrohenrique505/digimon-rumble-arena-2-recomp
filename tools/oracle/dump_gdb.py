import os

import gdb

FLAG = int(os.environ['ORACLE_FLAG'], 16)
START = int(os.environ['ORACLE_START'], 16)
SIZE = int(os.environ['ORACLE_SIZE'])
MAGIC = 0x600DC0DE


class Ready(gdb.Breakpoint):
    base = 0

    def stop(self):
        self.base = int(gdb.parse_and_eval("*(unsigned long*)&'EEmem'"))
        return self.base != 0


class Done(gdb.Breakpoint):
    done = False

    def stop(self):
        flag = gdb.selected_inferior().read_memory(ready.base + FLAG, 4).tobytes()
        self.done = int.from_bytes(flag, 'little') == MAGIC
        return self.done


gdb.execute('set pagination off')
gdb.execute('set confirm off')
for name in ('SIGSEGV', 'SIGUSR1', 'SIGUSR2', 'SIGPIPE', 'SIG34', 'SIG35', 'SIG36'):
    gdb.execute(f'handle {name} nostop noprint pass')
gdb.execute('starti')
ready = Ready("*(unsigned long*)&'EEmem'", gdb.BP_WATCHPOINT, gdb.WP_WRITE)
gdb.execute('continue')
ready.enabled = False
done = Done(f'*(unsigned int*){ready.base + FLAG:#x}', gdb.BP_WATCHPOINT, gdb.WP_WRITE)
gdb.execute('continue')
if done.done:
    with open(os.environ['ORACLE_OUTPUT'], 'wb') as out:
        out.write(gdb.selected_inferior().read_memory(ready.base + START, SIZE).tobytes())
gdb.execute('kill')
