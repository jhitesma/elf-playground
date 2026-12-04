"""What each program in the repo does, checked in the emulator.

Most run on the PE Elf model at its 1.79 MHz crystal; the binary clocks are
written for 1 MHz. Tests marked xfail record a known difference between a
listing's documentation and what the code does; plans/outstanding-questions.md
has the details. strict=True, so a fix makes them fail until the mark goes.
"""
import pytest

from conftest import counts_up, machine

EF4_POLARITY = ('Q-1: assumes EF4 = 1 while INPUT is NOT held; the standard Elf is '
                'the other way. Passes with ef4_inverted=True.')


def interleave_q(e):
    """[(display byte, Q at the time)] for every OUT 4 that changed the display."""
    q = 0
    out = []
    for _, kind, v in e.events:
        if kind == 'q':
            q = v
        elif kind == 'out4' and (not out or out[-1][0] != v):
            out.append((v, q))
    return out


# ---- hex counter -------------------------------------------------------------

FIXED = ['hexcounter/hexcounter.txt', 'hexcounter/hexcounter_no_preamble.txt',
         'hexcounter/hexcounter_efficient.txt', 'hexcounter/hexcounter_minimal.txt']
SWITCHED = ['hexcounter/hexcounter_switch_delay.txt', 'hexcounter/hexcounter_switch_delay_short.txt',
            'hexcounter/hexcounter_switch_no_preamble.txt', 'hexcounter/hexcounter_switch_with_nops.txt']


@pytest.mark.parametrize('prog', FIXED)
def test_fixed_delay_counter_counts(prog):
    e = machine(prog)
    e.run('4s')
    vals = e.display_values()
    assert len(vals) >= 4 and counts_up(vals), vals
    assert vals[0] in (0x00, 0x01)          # the no-preamble versions show 01 first


@pytest.mark.parametrize('prog', FIXED + SWITCHED)
def test_counter_does_not_need_cleared_registers(prog):
    """After LOAD and RESET only R0, P, X, Q and IE are known; the rest hold noise."""
    if prog.endswith('minimal.txt'):
        pytest.xfail('Q-3: hexcounter_minimal never clears R3; it starts wherever R3 was')
    e = machine(prog, sw=0x01, regs='random', seed=11)
    e.run('4s')
    vals = e.display_values()
    assert vals[0] in (0x00, 0x01) and counts_up(vals), vals[:8]


@pytest.mark.parametrize('prog', SWITCHED)
def test_switches_set_the_speed(prog):
    rates = {}
    for sw in (0x01, 0x10):
        e = machine(prog, sw=sw)
        e.run('1s')
        vals = e.display_values()
        assert counts_up(vals), vals[:8]
        rates[sw] = len(vals)
    assert rates[0x01] > 5 * rates[0x10], rates


@pytest.mark.parametrize('prog', SWITCHED)
def test_switch_change_takes_effect_while_running(prog):
    e = machine(prog, sw=0x40)
    e.at('1s', 'switches', 0x01)
    e.run('2s')
    first = sum(1 for c, _ in e.display_log() if c < e.to_cycles('1s'))
    second = len(e.display_log()) - first
    assert second > 5 * first


@pytest.mark.parametrize('prog', ['hexcounter/test_switch_read.txt', 'hexcounter/hexcounter_inp_diagnostic.txt'])
def test_display_follows_switches(prog):
    e = machine(prog, sw=0x00)
    for t, v in (('0.1s', 0x80), ('0.2s', 0x01), ('0.3s', 0xFF), ('0.4s', 0x5A)):
        e.at(t, 'switches', v)
    e.run('0.5s')
    assert e.display_values()[-5:] == [0x00, 0x80, 0x01, 0xFF, 0x5A]


@pytest.mark.xfail(strict=True, reason='Q-2: 3C at 000E is BN1, not BN4 (3F); EF1 is not '
                   'connected, so the keypad is read on every pass and IN does nothing')
def test_keypad_delay_applies_on_in():
    """AVI ELF II: starts at delay 80; two keys then IN set a new delay;
    keys alone change nothing."""
    e = machine('hexcounter/hexcounter_keypad_delay.txt', host='avi-elf-ii')
    e.run('2s')
    start = len(e.display_values())
    e.key(0x0)
    e.key(0x1)
    c0 = e.out4_count
    e.run('2s')
    keys_only = e.out4_count - c0
    e.at(f'{e.cycles}c', 'tap', '100ms')
    e.run('0.2s')
    c1 = e.out4_count
    e.run('2s')
    after_in = e.out4_count - c1
    # delay 80: ~2 counts/s at 1.79 MHz; delay 01: ~100/s
    assert 1 <= start <= 8, start
    assert keys_only <= 8, keys_only
    assert after_in > 100, after_in


# ---- bouncing ball -----------------------------------------------------------

@pytest.mark.parametrize('prog,sw,patch', [
    ('bouncing-ball/bouncing_ball.txt', 0, {0x0E: 0x01}),       # delay byte at 0E
    ('bouncing-ball/bouncing_ball_switch.txt', 0x01, None),
])
def test_ball_bounces(prog, sw, patch):
    e = machine(prog, sw=sw, patch=patch)
    e.run('9s')
    seq = interleave_q(e)
    vals = [v for v, _ in seq]
    up = list(range(0x00, 0x100))
    down = list(range(0xFE, -1, -1))
    want = up + down + up[1:]
    assert vals[:len(want)] == want
    # Q on while counting up, off while counting down
    assert all(q == 1 for v, q in seq[1:255])
    assert all(q == 0 for v, q in seq[256:510])


# ---- binary clocks -------------------------------------------------------------

# delay constant (LDI operand), the registers: R3.1 seconds, R5.0 minutes, R6.0 hours
CLOCKS = {
    'binary-clock/clock_24h.txt': 0x18,
    'binary-clock/clock_12h.txt': 0x1A,
    'binary-clock/clock_24h_set.txt': 0x32,
    'binary-clock/clock_12h_set.txt': 0x34,
}


def clock_at(prog, h, m, s, **kw):
    """The clock with its delay shortened, stopped at the delay with h:m:s set."""
    delay = CLOCKS[prog]
    e = machine(prog, patch={delay: 0x01}, clock_hz=1_000_000, **kw)
    e.breakpoints.add(delay - 1)
    if prog.endswith('_set.txt'):
        e.at('10ms', 'tap')
        e.at('100ms', 'tap')
    assert e.run('1s').startswith('breakpoint')
    c = e.cpu
    c.r[3] = (s << 8) | (c.r[3] & 0xFF)
    c.r[5] = (c.r[5] & 0xFF00) | m
    c.r[6] = (c.r[6] & 0xFF00) | h
    return e


def tick(e, n=1):
    """Run n passes of the main loop: each stops back at the delay."""
    for _ in range(n):
        assert e.run('1s').startswith('breakpoint')


def hms(e):
    c = e.cpu
    return c.r[6] & 0xFF, c.r[5] & 0xFF, c.r[3] >> 8


@pytest.mark.parametrize('prog', ['binary-clock/clock_24h.txt', 'binary-clock/clock_24h_set.txt'])
def test_24h_rollover(prog):
    e = clock_at(prog, 0x17, 0x3B, 0x3B, ef4_inverted=True)
    tick(e)
    assert hms(e) == (0, 0, 0)
    e = clock_at(prog, 0x0F, 0x3B, 0x3B, ef4_inverted=True)
    tick(e)
    assert hms(e) == (0x10, 0, 0)


@pytest.mark.parametrize('prog', ['binary-clock/clock_12h.txt', 'binary-clock/clock_12h_set.txt'])
def test_12h_rollover(prog):
    e = clock_at(prog, 0x0C, 0x3B, 0x3B, ef4_inverted=True)
    tick(e)
    assert hms(e) == (1, 0, 0)
    e = clock_at(prog, 0x0B, 0x3B, 0x3B, ef4_inverted=True)
    tick(e)
    assert hms(e) == (0x0C, 0, 0)


@pytest.mark.parametrize('prog', list(CLOCKS))
def test_display_alternates_hours_and_minutes(prog):
    """Q on with hours shown, off with minutes."""
    e = clock_at(prog, 0x09, 0x2D, 0x00, ef4_inverted=True)
    tick(e, 4)
    seen = {(v, q) for v, q in interleave_q(e)}
    assert (0x09, 1) in seen and (0x2D, 0) in seen


@pytest.mark.parametrize('prog', ['binary-clock/clock_24h.txt', 'binary-clock/clock_12h.txt'])
def test_one_second_at_1mhz(prog):
    """The unchanged delay keeps time to 1% with a 1 MHz crystal: Q flips
    every second, as the display alternates on the seconds count."""
    e = machine(prog, clock_hz=1_000_000)
    e.run('6.5s')
    times = [c * 8 / 1e6 for c, _ in e.q_log()][1:]
    gaps = [b - a for a, b in zip(times, times[1:])]
    assert len(gaps) >= 4
    assert all(abs(g - 1.0) < 0.01 for g in gaps), gaps


@pytest.mark.parametrize('inverted', [
    pytest.param(False, marks=pytest.mark.xfail(strict=True, reason=EF4_POLARITY)),
    True,
])
@pytest.mark.parametrize('prog,hours', [('binary-clock/clock_24h_set.txt', 0x0F),
                                        ('binary-clock/clock_12h_set.txt', 0x03)])
def test_set_time_with_switches_and_input(prog, hours, inverted):
    """Switches to the hour, press INPUT; switches to the minute, press INPUT."""
    e = machine(prog, clock_hz=1_000_000, ef4_inverted=inverted)
    e.at('0.5s', 'switches', hours)
    e.at('1s', 'tap')
    e.at('1.5s', 'switches', 0x2D)
    e.at('2s', 'tap')
    e.at('2.5s', 'switches', 0x00)
    e.run('3s')
    h, m, _ = hms(e)
    assert (h, m) == (hours, 0x2D)


def test_input_button_diagnostic():
    e = machine('diagnostics/input_button_test.txt')
    e.at('0.2s', 'press')
    e.at('0.5s', 'release')
    e.run('1s')
    assert [q for _, q in e.q_log()] == [1, 0]
