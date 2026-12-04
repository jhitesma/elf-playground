"""CDP1802 disassembler: one instruction at a time, mnemonics as elfsim/asm1802.py takes them."""

_REG = {0x0: 'LDN', 0x1: 'INC', 0x2: 'DEC', 0x4: 'LDA', 0x5: 'STR', 0x8: 'GLO', 0x9: 'GHI',
        0xA: 'PLO', 0xB: 'PHI', 0xD: 'SEP', 0xE: 'SEX'}
_SBR = ['BR', 'BQ', 'BZ', 'BDF', 'B1', 'B2', 'B3', 'B4',
        'SKP', 'BNQ', 'BNZ', 'BNF', 'BN1', 'BN2', 'BN3', 'BN4']
_7 = ['RET', 'DIS', 'LDXA', 'STXD', 'ADC', 'SDB', 'SHRC', 'SMB',
      'SAV', 'MARK', 'REQ', 'SEQ', 'ADCI', 'SDBI', 'SHLC', 'SMBI']
_C = ['LBR', 'LBQ', 'LBZ', 'LBDF', 'NOP', 'LSNQ', 'LSNZ', 'LSNF',
      'LSKP', 'LBNQ', 'LBNZ', 'LBNF', 'LSIE', 'LSQ', 'LSZ', 'LSDF']
_F = ['LDX', 'OR', 'AND', 'XOR', 'ADD', 'SD', 'SHR', 'SM',
      'LDI', 'ORI', 'ANI', 'XRI', 'ADI', 'SDI', 'SHL', 'SMI']


def length(op):
    """Bytes in the instruction that starts with opcode `op`."""
    i, n = op >> 4, op & 15
    if i == 0x3:
        return 1 if n == 8 else 2
    if i == 0x7 and n in (0xC, 0xD, 0xF):
        return 2
    if i == 0xC:
        return 3 if (n <= 3 or 9 <= n <= 11) else 1
    if i == 0xF and n >= 8 and n != 0xE:
        return 2
    return 1


def disasm(read, addr):
    """Disassemble the instruction at `addr`. `read(a)` returns a byte.
    Returns (length, bytes, text)."""
    op = read(addr)
    ln = length(op)
    bs = [read((addr + k) & 0xFFFF) for k in range(ln)]
    i, n = op >> 4, op & 15
    if op == 0x00:
        text = 'IDL'
    elif i in _REG:
        text = f'{_REG[i]} R{n:X}'
    elif i == 0x3:
        text = _SBR[n] if n == 8 else f'{_SBR[n]} {((addr + 1) & 0xFF00) | bs[1]:04X}'
    elif i == 0x6:
        if n == 0:
            text = 'IRX'
        elif n < 8:
            text = f'OUT {n}'
        elif n == 8:
            text = 'DB 68 ; undefined (INP 0)'
        else:
            text = f'INP {n - 8}'
    elif i == 0x7:
        text = _7[n] + (f' {bs[1]:02X}' if ln == 2 else '')
    elif i == 0xC:
        text = _C[n] + (f' {bs[1]:02X}{bs[2]:02X}' if ln == 3 else '')
    else:
        text = _F[n] + (f' {bs[1]:02X}' if ln == 2 else '')
    return ln, bs, text


def listing(read, start, end):
    """Lines 'ADDR  BYTES     MNEMONIC' from start up to (not including) end."""
    out = []
    a = start
    while a < end:
        ln, bs, text = disasm(read, a)
        out.append(f'{a:04X}  {" ".join(f"{b:02X}" for b in bs):<9} {text}')
        a += ln
    return out
