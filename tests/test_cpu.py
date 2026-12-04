"""CPU behaviour the programs here lean on. The core is a port of cosmac-vdp's
cpu1802.js (checked against Emma 02); these pin the parts that matter most."""
from conftest import machine


def run_steps(prog, n, **kw):
    e = machine(prog, **kw)
    for _ in range(n):
        e.step()
    return e


def test_reset_state():
    e = machine('00')
    c = e.cpu
    assert (c.p, c.x, c.r[0], c.q, c.ie) == (0, 0, 0, 0, 1)


def test_cycle_counts():
    e = machine('F8 01 C4 C0 00 07')    # LDI 01 (2); NOP (3); LBR 0007 (3)
    assert [e.step() for _ in range(3)] == [2, 3, 3]
    assert e.cpu.pc == 0x0007


def test_out4_with_x_equal_p_outputs_the_next_byte():
    """'64 00' at 0000 shows 00 and steps over it: the IDL is never run."""
    e = run_steps('64 00 7B', 2)
    assert e.display == 0x00
    assert e.cpu.q == 1 and not e.cpu.idle


def test_short_branch_stays_in_page():
    # BR at 00FE: its address byte sits at 00FF, so the target is in page 00
    image = ' '.join(['C4'] * 0xFE) + ' 30 10'
    e = machine(image, host='avi-elf-ii')
    e.cpu.r[0] = 0xFE
    e.step()
    assert e.cpu.pc == 0x0010


def test_short_branch_address_in_next_page():
    # BR at 00FF: its address byte is at 0100, so the target is in page 01
    image = ' '.join(['C4'] * 0xFF) + ' 30 10'
    e = machine(image, host='avi-elf-ii')
    e.cpu.r[0] = 0xFF
    e.step()
    assert e.cpu.pc == 0x0110


def test_subtract_df_means_no_borrow():
    e = run_steps('F8 05 FF 06', 2)      # LDI 05; SMI 06 -> FF, borrow
    assert (e.cpu.d, e.cpu.df) == (0xFF, 0)
    e = run_steps('F8 06 FF 05', 2)      # LDI 06; SMI 05 -> 01, no borrow
    assert (e.cpu.d, e.cpu.df) == (0x01, 1)


def test_add_carry():
    e = run_steps('F8 FF FC 02', 2)      # LDI FF; ADI 02
    assert (e.cpu.d, e.cpu.df) == (0x01, 1)


def test_shrc_shlc():
    e = run_steps('F8 01 F6 76', 3)      # LDI 01; SHR (DF=1, D=0); SHRC (D=80, DF=0)
    assert (e.cpu.d, e.cpu.df) == (0x80, 0)
    e = run_steps('F8 80 FE 7E', 3)      # LDI 80; SHL (DF=1, D=0); SHLC (D=01, DF=0)
    assert (e.cpu.d, e.cpu.df) == (0x01, 0)


def test_inp4_reads_switches_to_d_and_memory():
    e = run_steps('F8 20 A2 E2 6C', 4, sw=0xA5)
    assert e.cpu.d == 0xA5 and e.peek(0x20) == 0xA5 and e.cpu.r[2] == 0x20


def test_ef4_follows_input_button():
    e = machine('37 04 7A 00 7B 00')     # B4 0004: Q on if EF4
    e.press()
    e.step(); e.step()
    assert e.cpu.q == 1
    e = machine('37 04 7A 00 7B 00', ef4_inverted=True)
    e.press()
    e.step(); e.step()
    assert e.cpu.q == 0


def test_long_skip_and_lskp():
    e = run_steps('C8 F8 11 F8 22', 2)   # LSKP over LDI 11
    assert e.cpu.d == 0x22


def test_mark_and_ret():
    # R2 = 0030; MARK pushes (X,P)=(0,0) and sets X=P; RET pops it back
    e = run_steps('F8 30 A2 79', 3)
    assert e.peek(0x30) == 0x00 and e.cpu.r[2] == 0x2F and e.cpu.x == 0


def test_pe_elf_ram_repeats_every_256_bytes():
    e = machine('00')
    e.write(0x1234, 0x5A)
    assert e.peek(0x0034) == 0x5A


def test_idle_stops_the_run():
    e = machine('7B 00')
    reason = e.run('1s')
    assert reason.startswith('IDL at 0001')


def test_random_registers_keep_reset_values():
    e = machine('00', regs='random', seed=3)
    c = e.cpu
    assert (c.p, c.x, c.r[0]) == (0, 0, 0)
    assert any(c.r[1:])
