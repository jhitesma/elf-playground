"""A line-command debugger for the Elf, usable interactively or from a script.

Commands (numbers are hex unless they end in a time suffix; ';' separates commands):

  s [N]               step N instructions (default 1), tracing each
  c                   continue to a breakpoint, watch, idle, or the time limit
  run T               run for T: '2s', '150ms', '400us', '1000c' (machine cycles)
  until T             run until the clock reads T
  outs N              run until N more OUT 4 (decimal N)
  b ADDR | d ADDR     set / delete a breakpoint;  bl  list them
  ww ADDR | wr ADDR   stop when ADDR is written / read;  wd ADDR  delete
  r                   registers, flags, display, switches, button
  m ADDR [LEN]        memory dump (LEN hex, default 10)
  dis [ADDR [N]]      disassemble N instructions (default 8) from ADDR (default PC)
  set REG=VAL         REG: D DF X P Q T IE R0-RF, or M<addr>
  sw HH               set the toggle switches (or keypad buffer)
  key H               ELF II keypad: shift digit H into the buffer
  press | release     hold / let go of INPUT (EF4)
  tap [T]             press INPUT now, release after T (default 50ms)
  at T CMD            schedule sw/key/press/release/tap at absolute time T
  log [N]             the last N events (default 20): OUT 4, Q, input, IDL
  disp                display history so far (repeats collapsed)
  trace on|off        trace every instruction during c/run/until/outs
  reset               RESET then RUN (memory kept)
  q                   quit
"""
import shlex

from .disasm import disasm


class Debugger:
    def __init__(self, elf, out=print, symbols=None, limit='60s'):
        self.elf = elf
        self.out = out
        self.trace = False
        self.limit = elf.to_cycles(limit)        # longest single c, so a loop cannot hang the session
        self.syms = {v: k for k, v in (symbols or {}).items()}
        self.done = False
        self.event_mark = 0

    # ---- helpers ------------------------------------------------------
    def num(self, s):
        s = s.strip()
        if s.lower().startswith('0x'):
            return int(s, 16)
        if s.startswith('$'):
            return int(s[1:], 16)
        if s.startswith('#'):
            return int(s[1:], 10)
        return int(s, 16)

    def dis_line(self, a):
        ln, bs, text = disasm(self.elf.peek, a)
        lab = self.syms.get(a)
        lab = f'{lab}: ' if lab else ''
        return ln, f'{a:04X}  {" ".join(f"{b:02X}" for b in bs):<9} {lab}{text}'

    def trace_step(self):
        e = self.elf
        c = e.cpu
        before = c.state()
        n_ev = len(e.events)
        pc = c.r[c.p]
        idle = c.idle
        _, line = self.dis_line(pc)
        e.step()
        after = c.state()
        if idle and after['idle']:
            return
        changes = []
        for k in ('d', 'df', 'x', 'p', 'q', 'ie', 't'):
            if before[k] != after[k]:
                changes.append(f'{k.upper()}={after[k]:02X}' if k in ('d', 't') else f'{k.upper()}={after[k]:X}')
        for i in range(16):
            if before['r'][i] != after['r'][i] and not (i == before['p'] and after['p'] == before['p']):
                changes.append(f'R{i:X}={after["r"][i]:04X}')
        for cyc, kind, v in e.events[n_ev:]:
            if kind == 'out4':
                changes.append(f'DISPLAY={v:02X}')
            elif kind == 'idle':
                changes.append('IDLE')
        self.out(f'{e.seconds:10.6f}s  {line:<34} {" ".join(changes)}')

    def _run(self, cycles=None, until=None, max_out=None):
        e = self.elf
        budget = self.limit if cycles is None else cycles
        if self.trace:
            end = e.cycles + budget
            outs_end = None if max_out is None else e.out4_count + max_out
            reason = 'time'
            first = True
            while e.cycles < end:
                pc = e.cpu.r[e.cpu.p]
                if not first and pc in e.breakpoints and not e.cpu.idle:
                    reason = f'breakpoint {pc:04X}'
                    break
                first = False
                e._stop = None
                self.trace_step()
                if e._stop:
                    reason = e._stop
                    break
                if e.cpu.idle and not e.schedule:
                    reason = 'IDL (nothing can wake it)'
                    break
                if outs_end is not None and e.out4_count >= outs_end:
                    reason = f'{max_out} OUT 4'
                    break
                if until is not None and until(e):
                    reason = 'condition'
                    break
        else:
            reason = e.run(cycles=budget, until=until, max_out=max_out)
        if reason == 'time' and cycles is None:
            reason = f'limit {e.fmt_time(self.limit).split()[0]} reached (use run T for longer)'
        self.out(f'-- stopped: {reason} at {e.fmt_time()}')
        _, line = self.dis_line(e.cpu.r[e.cpu.p])
        self.out(f'   next: {line}')

    # ---- commands -----------------------------------------------------
    def execute(self, line):
        for part in line.split(';'):
            part = part.strip()
            if part and not part.startswith('#'):
                self.one(part)
                if self.done:
                    return

    def one(self, cmd):
        e = self.elf
        args = shlex.split(cmd)
        op, rest = args[0].lower(), args[1:]
        try:
            if op in ('s', 'step'):
                for _ in range(int(rest[0]) if rest else 1):
                    self.trace_step()
            elif op in ('c', 'cont', 'continue'):
                self._run()
            elif op == 'run':
                self._run(cycles=e.to_cycles(rest[0]))
            elif op == 'until':
                target = e.to_cycles(rest[0])
                if target <= e.cycles:
                    self.out('-- already past that time')
                else:
                    self._run(cycles=target - e.cycles)
            elif op == 'outs':
                self._run(max_out=int(rest[0]) if rest else 1)
            elif op == 'b':
                a = self.num(rest[0])
                e.breakpoints.add(a)
                self.out(f'breakpoint {a:04X}')
            elif op == 'd':
                e.breakpoints.discard(self.num(rest[0]))
            elif op == 'bl':
                self.out('breakpoints: ' + (' '.join(f'{a:04X}' for a in sorted(e.breakpoints)) or 'none'))
                self.out('write watches: ' + (' '.join(f'{a:04X}' for a in sorted(e.watch_write)) or 'none'))
                self.out('read watches: ' + (' '.join(f'{a:04X}' for a in sorted(e.watch_read)) or 'none'))
            elif op == 'ww':
                e.watch_write.add(self.num(rest[0]))
            elif op == 'wr':
                e.watch_read.add(self.num(rest[0]))
            elif op == 'wd':
                a = self.num(rest[0])
                e.watch_write.discard(a)
                e.watch_read.discard(a)
            elif op in ('r', 'regs'):
                self.out(e.regs_line())
                self.out(f'time {e.fmt_time()}  ({e.clock_hz / 1e6:.6g} MHz)')
            elif op == 'm':
                a = self.num(rest[0])
                ln = self.num(rest[1]) if len(rest) > 1 else 0x10
                for row in range(a, a + ln, 16):
                    bs = [e.peek(x) for x in range(row, min(row + 16, a + ln))]
                    self.out(f'{row:04X}  ' + ' '.join(f'{b:02X}' for b in bs))
            elif op == 'dis':
                a = self.num(rest[0]) if rest else e.cpu.r[e.cpu.p]
                for _ in range(int(rest[1]) if len(rest) > 1 else 8):
                    ln, line = self.dis_line(a)
                    self.out(line)
                    a = (a + ln) & 0xFFFF
            elif op == 'set':
                self.set_(' '.join(rest))
            elif op == 'sw':
                e.set_switches(self.num(rest[0]))
            elif op == 'key':
                e.key(self.num(rest[0]))
            elif op == 'press':
                e.press()
            elif op == 'release':
                e.release()
            elif op == 'tap':
                e.at(f'{e.cycles}c', 'tap', rest[0] if rest else None)
            elif op == 'at':
                when, what = rest[0], rest[1].lower()
                arg = rest[2] if len(rest) > 2 else None
                action = {'sw': 'switches', 'key': 'key', 'press': 'press', 'release': 'release',
                          'tap': 'tap'}[what]
                if action in ('switches', 'key'):
                    arg = self.num(arg)
                e.at(when, action, arg)
            elif op == 'log':
                n = int(rest[0]) if rest else 20
                for cyc, kind, v in e.events[-n:]:
                    self.out(f'{e.fmt_time(cyc)}  {fmt_event(kind, v)}')
            elif op == 'disp':
                vals = e.display_values()
                self.out(f'{len(e.display_log())} OUT 4, {len(vals)} changes: '
                         + ' '.join(f'{v:02X}' for v in vals[-64:]) + (' ...' if len(vals) > 64 else ''))
            elif op == 'trace':
                self.trace = (rest[0].lower() == 'on') if rest else not self.trace
                self.out(f'trace {"on" if self.trace else "off"}')
            elif op == 'reset':
                e.cpu.reset()
                self.out('reset')
            elif op in ('q', 'quit', 'exit'):
                self.done = True
            elif op in ('h', 'help', '?'):
                self.out(__doc__)
            else:
                self.out(f'? {op} (h for help)')
        except (IndexError, ValueError, KeyError) as ex:
            self.out(f'? {cmd}: {ex or "missing argument"}')

    def set_(self, expr):
        name, val = expr.replace(' ', '').split('=')
        name = name.upper()
        c = self.elf.cpu
        v = self.num(val)
        if name.startswith('M'):
            self.elf.write(self.num(name[1:]), v & 0xFF)
        elif len(name) == 2 and name[0] == 'R':
            c.r[int(name[1], 16)] = v & 0xFFFF
        elif name in ('D', 'T'):
            setattr(c, name.lower(), v & 0xFF)
        elif name in ('DF', 'Q', 'IE'):
            setattr(c, name.lower(), v & 1)
        elif name in ('X', 'P'):
            setattr(c, name.lower(), v & 15)
        else:
            raise ValueError(f'unknown register {name}')


def fmt_event(kind, v):
    if kind == 'out4':
        return f'OUT 4  display {v:02X}'
    if kind == 'q':
        return f'Q      {v}'
    if kind == 'idle':
        return f'IDL    (PC {v:04X})'
    if kind == 'out':
        return f'OUT {v[0]}  {v[1]:02X} (no device)'
    if kind == 'inp':
        return f'INP {v}  (no device: FF)'
    return f'input  {v}'
