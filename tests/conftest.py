import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from elfsim import Elf, load  # noqa: E402


def path(rel):
    return os.path.join(ROOT, rel)


def machine(prog, host='pe-elf', sw=0x00, patch=None, **kw):
    """An Elf with `prog` (a repo path or hex string) loaded, switches set, and
    `patch` ({addr: byte}) applied, e.g. to shorten a delay constant."""
    image, _, _ = load(path(prog) if os.path.exists(path(prog)) else prog)
    image = dict(image)
    image.update(patch or {})
    e = Elf(host, **kw)
    e.load(image)
    e.set_switches(sw)
    e.events.clear()
    return e


@pytest.fixture
def elf():
    return machine


def counts_up(vals, start=None):
    """True when vals step by +1 (mod 256) from one to the next."""
    if start is not None and vals[0] != start:
        return False
    return all((b - a) & 0xFF == 1 for a, b in zip(vals, vals[1:]))
