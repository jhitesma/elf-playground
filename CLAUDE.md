# elf-playground

Machine-code programs for the RCA CDP1802, keyed in by hand on the user's
COSMAC Elf (Popular Electronics, 1976), AVI ELF II reproduction (hex keypad)
and 1802 Membership Card, plus `elfsim`, an emulator and debugger to test
them before they're keyed in. Sibling repos: jhitesma/cosmac-loader (loads
programs over two EF lines from an Arduino; takes Intel HEX), cosmac-vdp
(video card; source of the CPU core) and cosmac-color-life.

## Commands

- `make test` runs pytest: CPU behaviour, every listing's three copies
  agreeing, assembler/disassembler round trip, the CLI, and what each program
  does. Run it before every commit; CI runs the same.
- `make check` parses every listing and checks table, hex dump and
  byte-per-line agree. `make hex` writes `build/**/*.hex` for cosmac-load.
- `make tools` prints toolchain versions. Tools found missing mid-session go
  into the dev container (`.devcontainer/`), not just installed by hand.

## The emulator: `bin/elf`

PROG is a listing `.txt`, `.asm`, `.hex`, `.bin`, or a quoted hex string.

- `bin/elf run PROG -t 3s [--sw 5F] [--at "1s tap"]` — timeline of display,
  Q and input events, then registers and the display sequence. Use this
  first: it answers "what does it show?".
- `bin/elf trace PROG -n 40` — each instruction with what it changed.
- `bin/elf debug PROG -c "b 16; c; r; s 5; m 30 8"` — scripted debugger
  (`h` lists commands: breakpoints, write/read watches, `run 2s`, `outs N`,
  `sw`, `key`, `press`/`release`/`tap`, `set R3=0102`, `log`, `disp`).
  Without `-c`/`-x` it is interactive; in a session, prefer `-c`.
- `bin/elf dis PROG`, `bin/elf asm SRC.asm [-o OUT.hex]`, `bin/elf hex PROG`.
- Options: `--host pe-elf|avi-elf-ii|membership-card`, `--clock HZ` (the
  clocks are written for `--clock 1e6`), `--regs random` (noise in
  everything reset doesn't set), `--ef4-inverted`.
- Time is machine cycles (8 clocks; 2 per instruction, 3 for long branch,
  long skip and NOP). `1000c` means 1000 machine cycles.

In tests, `tests/conftest.py`'s `machine(prog, sw=, patch={addr: byte}, ...)`
gives an `Elf`; `e.run('2s')`, `e.at('1s', 'tap')`, `e.display_values()`,
`e.q_log()`, `e.breakpoints`. Patch a delay byte to make long programs fast.

## Layout

- `hexcounter/`, `bouncing-ball/`, `binary-clock/`, `diagnostics/` — programs.
  Each `.txt` is a listing: a table `ADDR  CODE  INSTRUCTION  COMMENT`, a hex
  dump, and a byte-per-line column for keying in. The README in each folder
  lists versions and sizes.
- `elfsim/` — `cpu.py` (port of cosmac-vdp `model/cpu1802.js`; keep in step),
  `machine.py` (the Elf: memory, display, switches/keypad, INPUT on EF4, Q,
  time, events), `images.py` (listing parser and cross-check), `disasm.py`,
  `debugger.py`, `cli.py`, `asm1802.py` (copied from cosmac-vdp
  `tools/asm1802.py`).
- `hosts/*.json` — the three machines; names match cosmac-loader.
- `tests/` — `test_cpu.py`, `test_tools.py`, `test_programs.py`.
- `plans/` — `outstanding-questions.md`, `program-ideas.md`.
- `reference docs/` — CDP1802 data sheet, Elf manual and schematic (PDFs;
  `pdftotext` is in the dev container).

## Rules that matter

- A listing's table, hex dump and byte-per-line must agree (`make check`):
  the dump and the column are what gets keyed in. Change all three together,
  and the folder README's size and byte addresses with them.
- A new or changed program gets a behaviour test in `tests/test_programs.py`
  before it's called done. Something known wrong is `xfail(strict=True)`
  naming its question in `plans/outstanding-questions.md`.
- Every byte costs the user at the switches: keep programs small, but never
  rely on registers reset doesn't set (only R0, P, X, Q, IE). Check with
  `--regs random`.
- Elf facts: `OUT 4` latches the display from M(R(X)) and increments R(X);
  `INP 4` reads switches (keypad buffer on the ELF II) into M(R(X)) and D;
  EF4 is INPUT, `B4` (37) branches while held on the standard wiring (Q-1
  asks the user's hardware); Q drives the LED. `BN4` is 3F, `BN1` is 3C.
  Short branches stay in the page of their address byte.
- Hardware facts come from the data sheet, the manuals or the user's
  machines. The emulator can't settle them; flag them in
  `plans/outstanding-questions.md`. Say "untested on hardware" until the user
  has run it.

## Working agreement

- At session start, read `pickup-prompt.md` (if present) and scan
  `plans/outstanding-questions.md` for what's open and what's blocking.
- When a question resolves, add a `**Decided/Resolved YYYY-MM-DD:**` line to
  its entry; when a new concern surfaces, add it at the right tier.
- When the user signals end-of-session, invoke the `end-session` skill
  (`.claude/skills/end-session/`) before signing off.

## CDP1802 quick reference

| Register | Purpose |
|----------|---------|
| D | 8-bit accumulator |
| DF | carry / not-borrow (1 = no borrow after a subtract) |
| P, X | 4-bit selectors: which R is the program counter / data pointer |
| T | saved X,P on interrupt and MARK |
| R0-RF | sixteen 16-bit registers |
| Q | output flip-flop (the LED) |

| Opcode | Mnemonic | Opcode | Mnemonic |
|--------|----------|--------|----------|
| 00 | IDL | 0N | LDN RN (N≠0) |
| 1N / 2N | INC / DEC RN | 30-3F | BR BQ BZ BDF B1-B4 SKP BNQ BNZ BNF BN1-BN4 |
| 4N / 5N | LDA / STR RN | 60 / 61-67 / 69-6F | IRX / OUT 1-7 / INP 1-7 |
| 70-7F | RET DIS LDXA STXD ADC SDB SHRC SMB SAV MARK REQ SEQ ADCI SDBI SHLC SMBI | 8N / 9N | GLO / GHI RN |
| AN / BN | PLO / PHI RN | C0-CF | LBR LBQ LBZ LBDF NOP LSNQ LSNZ LSNF LSKP LBNQ LBNZ LBNF LSIE LSQ LSZ LSDF |
| DN / EN | SEP / SEX RN | F0-FF | LDX OR AND XOR ADD SD SHR SM LDI ORI ANI XRI ADI SDI SHL SMI |
