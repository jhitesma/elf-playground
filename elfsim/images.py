"""Read programs into a memory image: {address: byte}.

Accepted:
  *.txt   the hand-written listings in this repo (see read_listing)
  *.asm   1802 assembly, through elfsim/asm1802.py
  *.hex   Intel HEX
  *.bin   raw bytes loaded at 0000
  a literal string of hex bytes, e.g. "7B 30 00", loaded at 0000
"""
import os
import re

from . import asm1802

_HEX2 = re.compile(r'^[0-9A-Fa-f]{2}$')
_ADDR = re.compile(r'^(?:[0-9A-Fa-f]{2}|[0-9A-Fa-f]{4})$')


class ListingError(ValueError):
    pass


def read_listing(text):
    """Parse a listing in the repo's format and cross-check its three copies.

    A listing can hold the program up to three times:
      table          'ADDR  CODE  [INSTRUCTION  COMMENT]' lines, e.g. '0B  30  BR 16'
      hex dump       one or more lines of three or more bytes and nothing else
      byte per line  a run of lines holding one byte each (an optional '*' or
                     comment after it); only the first run counts
    The table is the program; the other two must agree with it byte for byte,
    since those are what gets keyed in. Returns (image, notes) where notes
    lists which copies were found.
    """
    table = {}
    dump = []
    bpl = []
    in_dump = dump_done = False
    in_bpl = bpl_done = False
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split(';', 1)[0].strip()
        toks = line.split()
        is_bpl = bool(toks) and _HEX2.match(toks[0]) and (len(toks) == 1 or not _HEX2.match(toks[1]))
        if in_bpl and not is_bpl:
            in_bpl, bpl_done = False, True       # only the first run of single bytes counts
        if not toks:
            if in_dump:
                in_dump, dump_done = False, True
            continue
        if len(toks) >= 3 and all(_HEX2.match(t) for t in toks):
            if not dump_done:
                dump += [int(t, 16) for t in toks]
                in_dump = True
            continue
        if in_dump:
            in_dump, dump_done = False, True
        if is_bpl:
            if not bpl_done:
                bpl.append(int(toks[0], 16))
                in_bpl = True
            continue
        if len(toks) >= 2 and _ADDR.match(toks[0]) and _HEX2.match(toks[1]):
            a = int(toks[0], 16)
            if a in table:
                raise ListingError(f'line {n}: address {a:02X} listed twice')
            table[a] = int(toks[1], 16)
    found = []
    if table:
        addrs = sorted(table)
        gaps = [a for a in range(addrs[0], addrs[-1]) if a not in table]
        if gaps:
            raise ListingError('table has no byte at ' + ', '.join(f'{a:02X}' for a in gaps))
        image = table
        found.append(f'table {len(table)} bytes')
        prog = [table[a] for a in addrs]
    elif dump:
        image = {a: b for a, b in enumerate(dump)}
        prog = dump
    elif bpl:
        image = {a: b for a, b in enumerate(bpl)}
        prog = bpl
    else:
        raise ListingError('no program found')
    for name, copy in (('hex dump', dump), ('byte-per-line', bpl)):
        if not copy:
            continue
        found.append(f'{name} {len(copy)} bytes')
        if copy != prog:
            diffs = [i for i in range(max(len(copy), len(prog)))
                     if i >= len(copy) or i >= len(prog) or copy[i] != prog[i]]
            i = diffs[0]
            want = f'{prog[i]:02X}' if i < len(prog) else 'nothing'
            got = f'{copy[i]:02X}' if i < len(copy) else 'nothing'
            raise ListingError(f'{name} disagrees with the program at offset {i:02X}: '
                               f'{got}, expected {want} ({len(diffs)} differences; '
                               f'{len(copy)} vs {len(prog)} bytes)')
    return image, found


def read_intel_hex(text):
    image = {}
    base = 0
    for n, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if not line.startswith(':'):
            raise ValueError(f'line {n}: not Intel HEX')
        rec = bytes.fromhex(line[1:])
        if sum(rec) & 0xFF:
            raise ValueError(f'line {n}: bad checksum')
        count, addr, kind = rec[0], (rec[1] << 8) | rec[2], rec[3]
        data = rec[4:4 + count]
        if kind == 0:
            for i, b in enumerate(data):
                image[(base + addr + i) & 0xFFFF] = b
        elif kind == 1:
            break
        elif kind in (2, 4):
            base = 0     # segment/linear base: the 1802 has 16 address bits
    return image


def write_intel_hex(image):
    return asm1802.intel_hex(image)


def load(spec):
    """Load a program from a path or a literal hex string.
    Returns (image, symbols, description)."""
    if os.path.exists(spec):
        ext = os.path.splitext(spec)[1].lower()
        if ext == '.asm':
            with open(spec) as f:
                image, syms, _ = asm1802.assemble(f.read())
            return image, syms, f'{spec}: assembled {len(image)} bytes'
        if ext == '.hex':
            with open(spec) as f:
                image = read_intel_hex(f.read())
            return image, {}, f'{spec}: Intel HEX {len(image)} bytes'
        if ext == '.bin':
            with open(spec, 'rb') as f:
                data = f.read()
            return dict(enumerate(data)), {}, f'{spec}: {len(data)} bytes'
        with open(spec) as f:
            image, found = read_listing(f.read())
        return image, {}, f'{spec}: ' + ', '.join(found)
    toks = spec.replace(',', ' ').split()
    if toks and all(_HEX2.match(t) for t in toks):
        return {i: int(t, 16) for i, t in enumerate(toks)}, {}, f'{len(toks)} bytes from the command line'
    raise FileNotFoundError(f'no such file, and not a string of hex bytes: {spec}')
