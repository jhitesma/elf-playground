"""Listings, assembler, disassembler and the elf command."""
import glob
import os
import re
import subprocess
import sys

import pytest

from conftest import ROOT, path
from elfsim import asm1802, images
from elfsim.disasm import disasm

LISTINGS = sorted(os.path.relpath(p, ROOT) for p in glob.glob(os.path.join(ROOT, '*', '*.txt')))


@pytest.mark.parametrize('listing', LISTINGS)
def test_listing_copies_agree(listing):
    """Table, hex dump and byte-per-line must be the same program: the dump
    and the column of bytes are what gets keyed in."""
    with open(path(listing)) as f:
        image, found = images.read_listing(f.read())
    assert image
    assert any(s.startswith('table') for s in found), found


def test_listing_mismatch_is_reported():
    text = '00 7B SEQ\n01 30 BR 00\n02 00\n\n7B 30 01\n'
    with pytest.raises(images.ListingError, match='hex dump disagrees'):
        images.read_listing(text)


@pytest.mark.parametrize('op', [o for o in range(256) if o != 0x68])
def test_disassembly_reassembles(op):
    """Every opcode: disassemble, assemble the text, get the bytes back."""
    mem = {0x0100: op, 0x0101: 0x12, 0x0102: 0x34}
    ln, bs, text = disasm(lambda a: mem.get(a, 0), 0x0100)
    mnem, _, operand = text.split(';')[0].strip().partition(' ')
    if re.fullmatch(r'[0-9A-F]{2,4}', operand):
        operand = '0x' + operand            # the listings' bare hex, as the assembler takes it
    src = f'{mnem} {operand}'
    out, _, _ = asm1802.assemble(f'.org 0x100\n{src}\n')
    assert [out[a] for a in sorted(out)] == bs, (text, src)


def test_intel_hex_round_trip():
    image, _, _ = images.load(path('hexcounter/hexcounter.txt'))
    assert images.read_intel_hex(images.write_intel_hex(image)) == image


def elf(*args):
    return subprocess.run([sys.executable, path('bin/elf'), *args], capture_output=True, text=True,
                          cwd=ROOT, timeout=120)


def test_cli_run():
    r = elf('run', 'hexcounter/hexcounter_switch_delay.txt', '--sw', '01', '-t', '50ms')
    assert r.returncode == 0, r.stderr
    assert 'display sequence' in r.stdout and '00 01 02 03' in r.stdout


def test_cli_trace():
    r = elf('trace', 'hexcounter/hexcounter.txt', '-n', '3')
    assert r.returncode == 0, r.stderr
    assert 'OUT 4' in r.stdout and 'DISPLAY=00' in r.stdout


def test_cli_debug_script():
    r = elf('debug', 'hexcounter/test_switch_read.txt', '-c', 'b 7; c; r; sw 5A; s 5; q')
    assert r.returncode == 0, r.stderr
    assert 'breakpoint 0007' in r.stdout
    assert 'DISPLAY=5A' in r.stdout


def test_cli_check_all_listings():
    r = elf('check', *LISTINGS)
    assert r.returncode == 0, r.stdout


def test_cli_hex(tmp_path):
    out = tmp_path / 'p.hex'
    r = elf('hex', 'hexcounter/hexcounter.txt', '-o', str(out))
    assert r.returncode == 0, r.stderr
    assert out.read_text().startswith(':10000000')


def test_asm_program_runs(tmp_path):
    src = tmp_path / 'blink.asm'
    src.write_text('start: SEQ\n       REQ\n       BR start\n')
    r = elf('run', str(src), '-t', '100us')
    assert r.returncode == 0, r.stderr
    assert 'Q      1' in r.stdout and 'Q      0' in r.stdout


def test_interactive_debugger():
    r = subprocess.run([sys.executable, path('bin/elf'), 'debug', 'hexcounter/hexcounter.txt'],
                       input='s 2\nr\nq\n', capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert r.returncode == 0, r.stderr
    assert 'GHI R0' in r.stdout and 'R0=0003' in r.stdout
