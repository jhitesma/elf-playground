"""An Elf around the CPU: memory, the hex display, toggle switches or keypad,
the INPUT button on EF4, the Q LED, and a clock to turn cycles into time.

Hosts (hosts/*.json; the same names as jhitesma/cosmac-loader):
  pe-elf           Popular Electronics Elf: 256 bytes, toggle switches
  avi-elf-ii       AVI ELF II: 32 KB, hex keypad into a rolling two-digit buffer
  membership-card  Lee Hart's 1802 Membership Card: 32 KB, toggle switches

I/O as the programs here use it (all hosts):
  OUT 4   latches M(R(X)) into the two-digit hex display
  INP 4   reads the switches (or the keypad buffer) into M(R(X)) and D
          (all three hosts decode this port from N2 alone, so 5-7 answer too)
  EF4     INPUT / IN button: the flag is 1 while the button is held, so
          B4 (37) branches while it is pressed and BN4 (3F) while it is not
  Q       the Q LED

Start-up is RESET then RUN: P = X = 0, R0 = 0, Q = 0, IE = 1. The other
registers, D and DF hold whatever they held; `regs='random'` fills them
with noise so a program that leans on them shows it.
"""
import json
import os
import random

from .cpu import CPU1802

HOSTS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'hosts')


def host_names():
    return sorted(f[:-5] for f in os.listdir(HOSTS_DIR) if f.endswith('.json'))


def load_host(name):
    with open(os.path.join(HOSTS_DIR, name + '.json')) as f:
        return json.load(f)


class Stop(Exception):
    """Raised inside the run loop to stop it; `reason` says why."""


class Elf:
    def __init__(self, host='pe-elf', clock_hz=None, regs='zero', seed=0, fill=0x00, ef4_inverted=False):
        self.host = load_host(host) if isinstance(host, str) else host
        self.clock_hz = clock_hz or self.host['clock_hz']
        self.ram_size = self.host['ram_size']
        # Address lines the RAM decodes: the base Elf ignores A8-A15, so its
        # 256 bytes repeat through the whole address space.
        self.mirror = self.host.get('mirror', False)
        # Port 4 decoded from N2 alone: OUT/INP 4-7 all reach the display and switches.
        self.n2_decode = self.host.get('n2_decode', False)
        self.mem = bytearray([fill]) * self.ram_size
        self.switches = 0x00          # toggle switches, or the keypad buffer
        self.button = False           # INPUT / IN held
        # The standard Elf wiring: EF4 = 1 while INPUT is held. ef4_inverted
        # flips that, to see how a program behaves under the other assumption.
        self.ef4_inverted = ef4_inverted
        self.display = None           # last byte latched by OUT 4 (None: never)
        self.out4_count = 0
        self.events = []              # (cycle, kind, value): 'out4', 'q', 'idle', 'out', 'inp', 'input'
        self.schedule = []            # (cycle, action, arg), sorted
        self.breakpoints = set()
        self.watch_write = set()
        self.watch_read = set()
        self.stop_reason = None
        self._stop = None
        self.cpu = CPU1802(self)
        rng = random.Random(seed)
        if regs == 'random':
            c = self.cpu
            c.r = [rng.randrange(0x10000) for _ in range(16)]
            c.d, c.df, c.t = rng.randrange(256), rng.randrange(2), rng.randrange(256)
            c.reset()
        elif regs != 'zero':
            raise ValueError("regs must be 'zero' or 'random'")
        self._last_q = self.cpu.q

    # ---- time ---------------------------------------------------------
    @property
    def cycles(self):
        return self.cpu.cycles

    @property
    def seconds(self):
        return self.cpu.cycles * 8 / self.clock_hz

    def to_cycles(self, t):
        """'1.5s', '250ms', '40us', '1000c' (machine cycles), or a number of seconds."""
        if isinstance(t, (int, float)):
            return int(round(t * self.clock_hz / 8))
        s = str(t).strip().lower()
        for suf, mul in (('ms', 1e-3), ('us', 1e-6), ('s', 1.0)):
            if s.endswith(suf):
                return int(round(float(s[:-len(suf)]) * mul * self.clock_hz / 8))
        if s.endswith('c'):
            return int(s[:-1], 0)
        return int(round(float(s) * self.clock_hz / 8))

    def fmt_time(self, cycles=None):
        c = self.cpu.cycles if cycles is None else cycles
        return f'{c * 8 / self.clock_hz:10.6f}s {c:>10}c'

    # ---- memory -------------------------------------------------------
    def _addr(self, a):
        if a < self.ram_size:
            return a
        if self.mirror:
            return a % self.ram_size
        return None

    def read(self, a):
        if a in self.watch_read:
            self._stop = f'read watch {a:04X}'
        i = self._addr(a)
        return self.mem[i] if i is not None else 0xFF      # no RAM: the bus floats high

    def write(self, a, v):
        if a in self.watch_write:
            self._stop = f'write watch {a:04X} <- {v:02X}'
        i = self._addr(a)
        if i is not None:
            self.mem[i] = v

    def load(self, image):
        for a, b in image.items():
            i = self._addr(a)
            if i is None:
                raise ValueError(f'{a:04X} is outside {self.host["name"]} RAM ({self.ram_size} bytes)')
            self.mem[i] = b

    def peek(self, a):
        i = self._addr(a & 0xFFFF)
        return self.mem[i] if i is not None else 0xFF

    # ---- I/O ----------------------------------------------------------
    def _port4(self, n):
        return (n & 4) != 0 if self.n2_decode else n == 4

    def out(self, n, v):
        if self._port4(n):
            self.display = v
            self.out4_count += 1
            self.events.append((self.cpu.cycles, 'out4', v))
        else:
            self.events.append((self.cpu.cycles, 'out', (n, v)))

    def inp(self, n):
        if self._port4(n):
            return self.switches
        self.events.append((self.cpu.cycles, 'inp', n))
        return 0xFF                                          # nothing drives the bus

    def ef(self, n):
        return (self.button != self.ef4_inverted) if n == 4 else False

    # ---- front panel --------------------------------------------------
    def set_switches(self, v):
        self.switches = v & 0xFF
        self.events.append((self.cpu.cycles, 'input', f'switches={self.switches:02X}'))

    def key(self, k):
        """ELF II keypad: the new digit goes in the low nibble, the old one moves up."""
        self.switches = ((self.switches << 4) | (k & 15)) & 0xFF
        self.events.append((self.cpu.cycles, 'input', f'key {k:X} -> {self.switches:02X}'))

    def press(self):
        self.button = True
        self.events.append((self.cpu.cycles, 'input', 'press'))

    def release(self):
        self.button = False
        self.events.append((self.cpu.cycles, 'input', 'release'))

    def at(self, when, action, arg=None):
        """Schedule a front-panel action: 'switches' (arg byte), 'key' (arg digit),
        'press', 'release', or 'tap' (press now, release `arg` later; default 50 ms)."""
        c = self.to_cycles(when)
        if action == 'tap':
            self.at(f'{c}c', 'press')
            self.at(f'{c + self.to_cycles(arg or "50ms")}c', 'release')
            return
        self.schedule.append((c, action, arg))
        self.schedule.sort(key=lambda e: e[0])

    def _apply(self, action, arg):
        if action == 'switches':
            self.set_switches(arg)
        elif action == 'key':
            self.key(arg)
        elif action == 'press':
            self.press()
        elif action == 'release':
            self.release()
        else:
            raise ValueError(action)

    # ---- running ------------------------------------------------------
    def step(self):
        """One CPU step, with scheduled input applied first."""
        cpu = self.cpu
        while self.schedule and self.schedule[0][0] <= cpu.cycles:
            _, action, arg = self.schedule.pop(0)
            self._apply(action, arg)
        was_idle = cpu.idle
        c = cpu.step()
        if cpu.q != self._last_q:
            self._last_q = cpu.q
            self.events.append((cpu.cycles, 'q', cpu.q))
        if cpu.idle and not was_idle:
            self.events.append((cpu.cycles, 'idle', cpu.r[cpu.p]))
        return c

    def run(self, cycles=None, until=None, max_out=None, stop_on_idle=True, use_breaks=True):
        """Run until a limit. `cycles` is a budget from now (int or '2s' etc.),
        `until` a predicate on the machine, `max_out` a number of OUT 4 events
        from now. Stops at breakpoints and watches, and when the CPU idles with
        nothing scheduled that could wake it (no DMA or interrupt here).
        Returns the reason it stopped (also kept in stop_reason)."""
        cpu = self.cpu
        end = None if cycles is None else cpu.cycles + (cycles if isinstance(cycles, int) else self.to_cycles(cycles))
        outs_end = None if max_out is None else self.out4_count + max_out
        first = True
        reason = None
        while True:
            if end is not None and cpu.cycles >= end:
                reason = 'time'
                break
            if use_breaks and not first and cpu.r[cpu.p] in self.breakpoints and not cpu.idle:
                reason = f'breakpoint {cpu.r[cpu.p]:04X}'
                break
            first = False
            self._stop = None
            self.step()
            if self._stop and use_breaks:
                reason = self._stop
                break
            if cpu.idle and stop_on_idle and not cpu.int:
                if not self.schedule:
                    reason = f'IDL at {(cpu.r[cpu.p] - 1) & 0xFFFF:04X} (nothing can wake it)'
                    break
            if outs_end is not None and self.out4_count >= outs_end:
                reason = f'{max_out} OUT 4'
                break
            if until is not None and until(self):
                reason = 'condition'
                break
        self.stop_reason = reason
        return reason

    # ---- views --------------------------------------------------------
    def display_log(self, since=0):
        """[(cycle, byte)] for every OUT 4 since `since`, repeats included."""
        return [(c, v) for c, k, v in self.events if k == 'out4' and c >= since]

    def display_values(self, since=0, collapse=True):
        vals = [v for _, v in self.display_log(since)]
        if not collapse:
            return vals
        out = []
        for v in vals:
            if not out or out[-1] != v:
                out.append(v)
        return out

    def q_log(self, since=0):
        return [(c, v) for c, k, v in self.events if k == 'q' and c >= since]

    def regs_line(self):
        c = self.cpu
        head = (f'D={c.d:02X} DF={c.df} X={c.x:X} P={c.p:X} Q={c.q} IE={c.ie} T={c.t:02X}'
                f'{" IDLE" if c.idle else ""}  disp={"--" if self.display is None else f"{self.display:02X}"}'
                f' sw={self.switches:02X} in={"down" if self.button else "up"}')
        regs = ' '.join(f'R{i:X}={v:04X}' for i, v in enumerate(c.r))
        return head + '\n' + regs
