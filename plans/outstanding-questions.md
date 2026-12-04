# Outstanding questions

Open concerns, ranked by severity. Resolved items stay, with a
**Decided/Resolved YYYY-MM-DD:** line, so the reasoning and alternatives
remain visible. Tiers: 🔴 makes a program wrong or blocks work · 🟠 needs
the real hardware to settle · 🟡 open decision · ⚪ minor / cosmetic.

Tests that record a known problem are `xfail(strict=True)` in
`tests/test_programs.py` and name the question (Q-n) in their reason.

## Decisions carried over

- **2026-12-04:** the emulator is `elfsim/` (Python), run as `bin/elf`. Its
  CPU is a port of `model/cpu1802.js` from jhitesma/cosmac-vdp, which was
  checked against Emma 02. The port was checked against that JS core on
  120,000 random instructions (registers, flags, cycles and bus traffic all
  identical) before it was committed.
- **2026-12-04:** hosts use the names and facts from jhitesma/cosmac-loader
  (`hosts/*.json`): pe-elf, avi-elf-ii, membership-card, all at 1.79 MHz.
  Port 4 is decoded from N2 alone on all three (cosmac-vdp SPEC.md).
- **2026-12-04:** the emulator models the standard Elf wiring: the EF4 flag
  is 1 while INPUT is held, so `B4` (37) branches while it is pressed.
  `--ef4-inverted` runs the other assumption.

## 🔴 Programs that don't do what their listing says

### Q-1 · INPUT polarity in the `_set` clocks
`clock_24h_set.txt` and `clock_12h_set.txt` treat `BN4` (3F) as "INPUT
pressed" and `B4` (37) as "released". On the standard Elf it is the other
way round. In the emulator with standard wiring, the hour is captured from
the switches the instant RUN is set (before you've set anything), the
program then waits for a press, and the *minutes* get the hour value. With
`--ef4-inverted` both work exactly as documented.
**Action:** key in `diagnostics/input_button_test.txt` (8 bytes) on the PE
Elf and the ELF II. Q should light only while INPUT is held. If it does,
swap 3F↔37 at the four EF4 branches in each `_set` clock (24h_set: 10, 15,
1D, 22; 12h_set: 12, 17, 1F, 24 — checked in the emulator, both then set
the time as documented) and drop the xfail. If Q is lit with INPUT released, the hardware is
inverted: make `ef4_inverted` the host default instead.
**Until resolved:** don't trust the `_set` clocks; the plain clocks don't use
INPUT and are fine.
**Update 2026-12-04:** the COSMAC ELF manual (pp.40-41, "Q LED follows IN"
and "Pushbutton Counter") documents the standard polarity for the PE Elf:
pressing IN pulls the EF4 pin low, the EF4 flag reads 1, so `BN4` (3F)
loops while IN is released and `B4` (37) loops while it is held. That
matches the emulator and says the `_set` clocks are wrong on a stock Elf.
Still to confirm on the user's PE Elf and, above all, the ELF II (not
covered by the manual); `input_button_test.txt` settles both.

### Q-2 · Keypad hex counter branches on EF1, not EF4
`hexcounter_keypad_delay.txt` has `3C` at 000E, listed as "BN4". 3C is
**BN1**; BN4 is 3F. On the ELF II, EF1 belongs to the 1861, which is off, so
the branch is always taken: the program re-reads the keypad on every count,
the IN button does nothing, and the default delay of 80 is overwritten at
once by whatever is in the keypad buffer. (The newer version of this file on
the `hexcounter` branch, commit dc9b4e2, has the same `3C`.)
With `37` (B4) at 000E and standard wiring the emulator shows the documented
behaviour: starts at delay 80, keys alone change nothing, holding IN applies
the keys. IN is only polled once per count, so it has to be held for up to
one count period (~0.9 s at delay 80).
**Action:** decide which version of the program to keep (this branch's or
dc9b4e2's), change 3C to 37, and re-run `make test`.
**Resolved 2026-12-04 (emulator):** kept main's 38-byte version and changed
000E to `37` (B4) in table, dump, column and README; the test passes with
the xfail removed. dc9b4e2's 54-byte version is dropped: besides the same
`3C`, its `DEC R2` after `INP 4` assumes INP increments R(X) (it doesn't),
so R2 ends at 002F and `STR R2` overwrites the operand of `BR 11` at 002E
with 00. In the emulator it jumps to 0000 and halts on the `IDL` at 0001
within 50 machine cycles of RUN, display frozen at 00; with `3C` that path
runs on the first pass, which may be what the ELF II showed. Its premise,
that a hex keypress also pulls EF4, is unverified (Q-5).
Usability note: IN is polled once per count (~0.6 s at delay 80 and
1.79 MHz), so IN must be held until the speed changes; a quick tap is
usually missed. Polling IN inside the delay loop would fix that and can be
done in fewer bytes (not yet done). Untested on hardware.

## 🟠 Needs the real hardware

### Q-4 · Which crystal is in each machine?
The binary clocks are calibrated for 1 MHz. cosmac-loader's host files (and
the emulator's defaults) say 1.79 MHz for all three machines. In the
emulator at 1 MHz a clock tick is 0.9957 s (+0.44%, ~6 min/day fast); at
1.79 MHz it is 0.556 s, so the clock runs 1.8× fast.
**Action:** confirm the crystal in the PE Elf, ELF II and Membership Card.
If they're 1.79 MHz the clocks need a new delay structure (one LDI byte
can't scale by 1.79 alone), and the hosts' `clock_hz` are right as they are.
**Now pressing (2026-12-04):** the user hasn't run the clocks yet (too long
to key in) and plans to load them with cosmac-loader. Settle the crystal
before judging them on hardware.

### Q-5 · Host details assumed by the emulator
PE Elf: 256 bytes repeating through the address space (A0-A7 decoded only).
ELF II: 32 KB at 0000 (cosmac-loader). Membership Card: 32 KB at 0000 and
toggle switches on INP 4. Keypad on the ELF II: two-digit rolling buffer;
whether a keypress also pulses an EF line is unknown (the commit message of
dc9b4e2 suggests EF4).
**Action:** correct `hosts/*.json` as facts come in; check the ELF II keypad
with the Q-1 diagnostic (press a hex key and watch Q).

### Q-0 · Dev container not yet built
Written to match cosmac-loader's and cosmac-color-life's, but not built with
Docker here. Everything it runs (`make test`, `make check`, `make hex`) was
run on Ubuntu with Python 3.12 and 3.10.
**Action:** open the repo in VS Code, let the container build, run
`make tools`; fix anything that fails.
**Resolved 2026-12-04:** first bring-up in the container. `make tools`,
`make check`, `make hex` and `make test` (333 passed, 4 xfailed) all pass.
One problem: the files had arrived with mode 600, so `bin/elf` had no
execute bit and `elf` on the PATH failed ("bad interpreter: Permission
denied"; `make` dodges this by calling `python3 bin/elf`). Fixed with chmod
(755 bin/elf, 644 the rest). Commit `bin/elf` as 755.

## 🟡 Open decisions

### Q-3 · Registers after LOAD and RESET
Only R0, P, X, Q and IE are set by reset; D, DF, T and R1-RF keep old
values. `hexcounter_minimal.txt` never clears R3, and its note says the data
sheet clears all registers on reset. With `--regs random` it starts counting
from wherever R3 was (e.g. B8). Every other program sets what it uses.
**Action:** either accept a random start (and fix the note), or use the
22-byte `hexcounter_efficient.txt` as "minimal".
**Decided 2026-12-04:** the random start is the accepted trade-off for
minimal size. The listing's note now says so (it no longer claims reset
clears all registers), and the test checks it counts up from anywhere.

### Q-6 · Branches
`main`, `hexcounter`, `bouncing-ball` and `binary-clock` have diverged. This
work (dev container, emulator, tests) was written onto the `binary-clock`
working tree, which has everything except dc9b4e2 (hexcounter branch).
**Action:** pick a branch for this work and a merge order.
**Decided 2026-12-04:** `main` was fast-forwarded to `binary-clock`
(8b9d168, the clock fixes the tests are written for), and the dev
container, emulator and tests were committed on `main`. Program fixes go on
their own branches for the user to confirm on hardware before merging.
`hexcounter`'s dc9b4e2 is superseded (see Q-2).

## ⚪ Minor

### Q-7 · Documentation drift found by the emulator
- Binary clocks: the display alternates every **1 s** (on seconds parity),
  not every 2 s as README and the 12h listing heading say.
- binary-clock/README.md: sizes are one byte short (24h is 77, 12h 79, 24h_set
  103, 12h_set 105) and the delay byte is at 18 (24h), 1A (12h), 32 (24h_set)
  and 34 (12h_set), not 19/33.
- hexcounter_explained.md calls `64 00` at 0000 "purpose unclear". With
  X = P = 0 after reset, `OUT 4` outputs the byte after it (00) and steps
  over it: it clears the display, and the `IDL` is never executed
  (`bin/elf trace hexcounter/hexcounter.txt -n 3` shows it).
- DEBUG_SWITCH_DELAY.md blames "the emulator" for INP 4 trouble. elfsim runs
  every switch-delay version correctly; which emulator was that?
