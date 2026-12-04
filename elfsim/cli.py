"""elf: run, trace and debug COSMAC Elf programs in an emulator.

PROG is a listing (.txt, in this repo's format), assembly (.asm), Intel HEX
(.hex), raw bytes (.bin), or a quoted string of hex bytes ("7B 30 00").
"""
import argparse
import signal
import sys

from . import images
from .debugger import Debugger, fmt_event
from .disasm import listing
from .machine import Elf, host_names


def make_elf(a):
    image, syms, desc = images.load(a.prog)
    elf = Elf(a.host, clock_hz=a.clock, regs=a.regs, seed=a.seed, ef4_inverted=a.ef4_inverted)
    elf.load(image)
    elf.set_switches(a.sw)
    elf.events.clear()
    for spec in a.at or []:
        parts = spec.replace(':', ' ', 1).split()
        when, what = parts[0], parts[1].lower()
        arg = parts[2] if len(parts) > 2 else None
        action = {'sw': 'switches', 'switches': 'switches', 'key': 'key', 'press': 'press',
                  'release': 'release', 'tap': 'tap'}[what]
        if action in ('switches', 'key'):
            arg = int(arg, 16)
        elf.at(when, action, arg)
    return elf, image, syms, desc


def cmd_run(a):
    elf, image, syms, desc = make_elf(a)
    print(f'# {desc}; {elf.host["name"]} at {elf.clock_hz / 1e6:.6g} MHz; regs {a.regs}')
    reason = elf.run(cycles=a.time, max_out=a.outs, use_breaks=False)
    lines = []
    last = None
    repeat = 0
    for cyc, kind, v in elf.events:
        if kind == 'out4' and v == last and not a.all:
            repeat += 1
            continue
        if repeat:
            lines.append(f'{"":22}  (same value {repeat} more times)')
            repeat = 0
        if kind == 'out4':
            last = v
        lines.append(f'{elf.fmt_time(cyc)}  {fmt_event(kind, v)}')
    if repeat:
        lines.append(f'{"":22}  (same value {repeat} more times)')
    if len(lines) > a.max_lines:
        half = a.max_lines // 2
        lines = lines[:half] + [f'... {len(lines) - 2 * half} lines ...'] + lines[-half:]
    print('\n'.join(lines))
    print(f'-- stopped: {reason} at {elf.fmt_time()}')
    print(elf.regs_line())
    vals = elf.display_values()
    print(f'display sequence ({len(vals)} changes): ' + ' '.join(f'{v:02X}' for v in vals[:48])
          + (' ...' if len(vals) > 48 else ''))
    return 0


def cmd_trace(a):
    elf, image, syms, desc = make_elf(a)
    print(f'# {desc}; {elf.host["name"]} at {elf.clock_hz / 1e6:.6g} MHz; regs {a.regs}')
    dbg = Debugger(elf, symbols=syms)
    print(elf.regs_line())
    dbg.execute(f's {a.n}')
    print(elf.regs_line())
    return 0


def cmd_debug(a):
    elf, image, syms, desc = make_elf(a)
    dbg = Debugger(elf, symbols=syms, limit=a.limit)
    print(f'# {desc}; {elf.host["name"]} at {elf.clock_hz / 1e6:.6g} MHz; regs {a.regs}')
    scripted = False
    for path in a.script or []:
        scripted = True
        with open(path) as f:
            for line in f:
                if line.strip():
                    print(f'(elf) {line.rstrip()}')
                    dbg.execute(line)
                if dbg.done:
                    return 0
    for c in a.commands or []:
        scripted = True
        print(f'(elf) {c}')
        dbg.execute(c)
        if dbg.done:
            return 0
    if scripted and not a.interactive:
        return 0
    print('h for help, q to quit')
    while not dbg.done:
        try:
            line = input('(elf) ')
        except EOFError:
            break
        if line.strip():
            dbg.execute(line)
    return 0


def cmd_dis(a):
    image, syms, desc = images.load(a.prog)
    print(f'# {desc}')
    rd = lambda x: image.get(x, 0)
    print('\n'.join(listing(rd, min(image), max(image) + 1)))
    return 0


def cmd_check(a):
    bad = 0
    for p in a.progs:
        try:
            image, _, desc = images.load(p)
            print(f'ok   {desc}')
        except Exception as ex:
            bad += 1
            print(f'FAIL {p}: {ex}')
    return 1 if bad else 0


def cmd_hex(a):
    image, _, desc = images.load(a.prog)
    text = images.write_intel_hex(image)
    if a.output in (None, '-'):
        sys.stdout.write(text)
    else:
        with open(a.output, 'w') as f:
            f.write(text)
        print(f'{desc} -> {a.output}', file=sys.stderr)
    return 0


def cmd_asm(a):
    from . import asm1802
    with open(a.src) as f:
        image, syms, lst = asm1802.assemble(f.read())
    for addr, bs, raw in lst:
        hexs = ' '.join(f'{b:02X}' for b in bs)
        print(f'{addr:04X}  {hexs:<9} {raw}' if addr is not None else f'{"":4}  {"":<9} {raw}')
    if a.output:
        with open(a.output, 'w') as f:
            f.write(asm1802.intel_hex(image))
    print(f'# {len(image)} bytes, {min(image):04X}-{max(image):04X}', file=sys.stderr)
    return 0


def main(argv=None):
    if hasattr(signal, 'SIGPIPE'):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)    # quiet when piped into head
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('prog', help='listing .txt, .asm, .hex, .bin, or "hex bytes"')
    common.add_argument('--host', default='pe-elf', choices=host_names())
    common.add_argument('--clock', type=float, help='clock in Hz (default: the host, 1.79 MHz)')
    common.add_argument('--regs', default='zero', choices=['zero', 'random'],
                        help='D, DF, T and R1-RF at RUN: zero, or random noise to catch reliance on them')
    common.add_argument('--seed', type=int, default=0, help='seed for --regs random')
    common.add_argument('--ef4-inverted', action='store_true',
                        help='EF4 = 1 while INPUT is NOT held (the standard Elf is the other way)')
    common.add_argument('--sw', type=lambda s: int(s, 16), default=0, help='switches (or keypad buffer) at start, hex')
    common.add_argument('--at', action='append', metavar='"T ACTION [ARG]"',
                        help='front panel at time T: "1s sw 5F", "2s tap", "500ms key F", '
                             '"3s press", "3.1s release" (repeatable)')

    ap = argparse.ArgumentParser(prog='elf', description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('run', parents=[common], help='run and print the display, Q and input timeline')
    p.add_argument('-t', '--time', default='2s', help="how long: '2s', '300ms', '5000c' (default 2s)")
    p.add_argument('--outs', type=int, help='stop after this many OUT 4')
    p.add_argument('--all', action='store_true', help='list repeated display values too')
    p.add_argument('--max-lines', type=int, default=200)
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser('trace', parents=[common], help='trace the first N instructions')
    p.add_argument('-n', type=int, default=50)
    p.set_defaults(fn=cmd_trace)

    p = sub.add_parser('debug', parents=[common], help='interactive or scripted debugger')
    p.add_argument('-c', dest='commands', action='append', help='debugger commands; repeatable, ";" separated')
    p.add_argument('-x', dest='script', action='append', help='file of debugger commands')
    p.add_argument('-i', dest='interactive', action='store_true', help='stay interactive after -c/-x')
    p.add_argument('--limit', default='60s', help='longest single "c" (default 60s)')
    p.set_defaults(fn=cmd_debug)

    p = sub.add_parser('dis', help='disassemble a program')
    p.add_argument('prog')
    p.set_defaults(fn=cmd_dis)

    p = sub.add_parser('check', help='parse listings and check table, hex dump and byte-per-line agree')
    p.add_argument('progs', nargs='+')
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser('hex', help='write Intel HEX (for cosmac-load)')
    p.add_argument('prog')
    p.add_argument('-o', '--output')
    p.set_defaults(fn=cmd_hex)

    p = sub.add_parser('asm', help='assemble .asm: listing to stdout, -o for Intel HEX')
    p.add_argument('src')
    p.add_argument('-o', '--output')
    p.set_defaults(fn=cmd_asm)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except (FileNotFoundError, ValueError) as ex:
        print(f'elf: {ex}', file=sys.stderr)
        return 2
