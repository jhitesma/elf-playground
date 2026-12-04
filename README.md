# COSMAC ELF Playground

Machine code programs for the [COSMAC ELF](https://en.wikipedia.org/wiki/COSMAC_ELF), a simple single-board computer from 1976 based on the RCA CDP1802 processor.

This repository is an experiment in using [Claude](https://claude.ai) to write and analyze code for the CDP1802. The 1802 is a less well-known processor compared to its contemporaries like the Z80 and 6502, which makes it an interesting test case for AI assistance - there's far less training data available for it, so it's a good way to explore how AI handles working with more obscure architectures.

## Programs

### [Hex Counter](hexcounter/)

A hex counter that displays 00-FF on the display with adjustable delay. Includes multiple versions from 20-31 bytes, with both fixed and switch-controlled delay options. See the [detailed explanation](hexcounter/hexcounter_explained.md) for a line-by-line walkthrough.

### [Bouncing Ball](bouncing-ball/)

A simple animation that counts 00 → FF → 00 in a continuous "bounce". The Q LED indicates direction (ON = up, OFF = down). 41-42 bytes with fixed or switch-controlled delay.

### [Binary Clock](binary-clock/)

A real-time clock displaying hours and minutes. Display alternates every 2 seconds (Q LED ON = hours, OFF = minutes). Available in 12-hour and 24-hour formats, with optional time-setting via switches. 76-104 bytes. Calibrated for 1 MHz crystal.

### [Diagnostics](diagnostics/)

`input_button_test.txt` (8 bytes) lights Q while EF4 reads 1, to check which way your INPUT button is wired.

### Future Ideas

See [`plans/program-ideas.md`](plans/program-ideas.md) for planned programs including reaction timer, binary trainer, Simon memory game, and more.

## Emulator and Debugger

`bin/elf` runs any listing here in an emulated Elf, so a program can be tested before it's keyed in. The CPU is cycle-counted and shares its core with [cosmac-vdp](https://github.com/jhitesma/cosmac-vdp)'s reference model, which was checked against Emma 02.

```
bin/elf run hexcounter/hexcounter_switch_delay.txt --sw 08 -t 2s     # display/Q timeline
bin/elf run binary-clock/clock_24h.txt --clock 1e6 -t 130s           # the clocks assume 1 MHz
bin/elf run hexcounter/test_switch_read.txt --at "0.5s sw 5A" --at "1s tap"
bin/elf trace hexcounter/hexcounter.txt -n 20                        # instruction by instruction
bin/elf debug bouncing-ball/bouncing_ball.txt -c "b 1F; c; r; m 30 4"  # scripted debugger
bin/elf debug hexcounter/hexcounter.txt                              # interactive (h for help)
bin/elf dis hexcounter/hexcounter_minimal.txt                        # disassemble
```

Hosts: `--host pe-elf` (default; 256 bytes, toggle switches), `avi-elf-ii` (32 KB, hex keypad: `key F` in the debugger) and `membership-card`. `--regs random` fills the registers reset doesn't clear, to catch programs that depend on them.

`make test` runs the emulator's own tests and a behaviour test for every program; `make check` confirms each listing's table, hex dump and byte-per-line copies agree; `make hex` writes Intel HEX for [cosmac-loader](https://github.com/jhitesma/cosmac-loader). Known problems the emulator found are in [`plans/outstanding-questions.md`](plans/outstanding-questions.md).

### Dev container

`.devcontainer/` gives a ready-to-use environment for the emulator, tests and tools, set up the same way as the other cosmac-* repos.

**What's in it**

| | |
|---|---|
| Base | Ubuntu 24.04 (`mcr.microsoft.com/devcontainers/base:ubuntu-24.04`), user `vscode` |
| Python | `python3`, `pytest`, `make`: everything `make test`, `make check` and `make hex` need |
| `poppler-utils` | `pdftotext` / `pdftoppm`, for searching the data sheet and manual in `reference docs/` |
| `gh` | GitHub CLI (dev container feature) |
| Claude Code | native install in `~/.local/bin`, plus the VS Code extension |
| VS Code extensions | Claude Code, Python |
| `PATH` | includes `bin/`, so `elf run ...` works from anywhere |

**Using it**

1. Install Docker and VS Code with the Dev Containers extension.
2. Open this folder in VS Code and choose **Reopen in Container** (or *Dev Containers: Reopen in Container* from the command palette).
3. The first build runs `.devcontainer/post-create.sh`, which:
   - takes ownership of the Claude Code config volume and marks the workspace as a safe git directory,
   - restores Claude's project memory from `.claude-memory/` if that folder exists,
   - installs Claude Code,
   - runs `make test` and `make tools`, so the container starts in a known-good state.
4. Check the toolchain at any time with `make tools`.

Claude Code's login and settings live in a Docker volume named `claude-code-config`, shared with the other cosmac-* dev containers, so you sign in once and it survives rebuilds. Tools you find missing belong in `.devcontainer/Dockerfile`, not installed by hand, so the next rebuild has them too.

The same tests run in GitHub Actions (`.github/workflows/test.yml`) on every push to `main` and on pull requests.

## Hardware

The COSMAC ELF has minimal I/O:

- 8 toggle switches (binary input, readable as 0x00-0xFF)
- INPUT pushbutton
- 2-digit hex display
- Q LED

## Reference Documentation

The `reference docs/` folder contains:

- **CDP1802 datasheet** - Complete processor documentation
- **COSMAC ELF Manual** - Original construction and programming guide (By Paul Schmidt)
- **ELF Schematic** - Circuit diagram (By Paul Schmidt)

## Credits

Special thanks to **Paul Schmidt** for documenting a modern build of the COSMAC ELF:

- [Build details and documentation (PDF)](http://cosmacelf.com/publications/books/cosmac_elf_build_details.zip)
- [YouTube: COSMAC ELF Build Part 1](https://www.youtube.com/watch?v=MHYn_NBKsfU)
- [YouTube: COSMAC ELF Build Part 2](https://www.youtube.com/watch?v=MXX7FeYH1N8)

## Resources

- [cosmacelf.com](http://cosmacelf.com/) - COSMAC ELF resource site with documentation, programs, and more
- [COSMAC ELF Group](https://groups.io/g/cosmacelf) - Active mailing list for ELF enthusiasts
- [COSMAC ELF on Wikipedia](https://en.wikipedia.org/wiki/COSMAC_ELF)
- [CDP1802 on Wikipedia](https://en.wikipedia.org/wiki/RCA_1802)
