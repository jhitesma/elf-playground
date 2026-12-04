"""CDP1802 CPU, instruction by instruction, counted in machine cycles (8 clocks each).

A Python port of model/cpu1802.js in jhitesma/cosmac-vdp, which was checked
instruction by instruction against Emma 02's CPU. Keep the two in step: a
behaviour difference between them is a bug in one of them.

Sources: RCA CDP1802 data sheet, File No. 1023 (Table I and its notes), and
Intersil CDP1802A, File Number 1305.2.

The host (elfsim.machine.Elf) supplies a bus with:
    read(addr) -> byte, write(addr, byte)
    out(n, byte)      OUT n (n = 1-7): the byte from M(R(X))
    inp(n) -> byte    INP n (n = 1-7); 68 runs as INP 0 (undriven bus), as in Emma 02
    ef(n) -> bool     EF1-EF4, True when the flag is 1 (pin low)
and sets `cpu.int` while /INTERRUPT is asserted.

Not modelled: DMA, the load mode, clocks within a machine cycle.
"""


class CPU1802:
    def __init__(self, bus):
        self.bus = bus
        self.r = [0] * 16
        self.d = 0
        self.df = 0
        self.t = 0
        self.x = 0
        self.p = 0
        self.q = 0
        self.ie = 1
        self.idle = False
        self.int = False          # /INTERRUPT asserted (level, held by the host)
        self.cycles = 0           # machine cycles since construction
        self.reset()

    def reset(self):
        """RCA p. 15: reset clears Q and sets IE; the initialisation cycle clears
        X, P and R(0). D, DF, T and R(1)-R(F) keep whatever they held."""
        self.x = 0
        self.p = 0
        self.r[0] = 0
        self.q = 0
        self.ie = 1
        self.idle = False

    @property
    def pc(self):
        return self.r[self.p]

    def step(self):
        """Run one step and return its machine cycles: an interrupt response (1),
        one idle cycle (1), or one instruction (2; 3 for long branches, long
        skips and NOP)."""
        if self.int and self.ie:              # X,P -> T; 2 -> X; 1 -> P; 0 -> IE
            self.t = (self.x << 4) | self.p
            self.x = 2
            self.p = 1
            self.ie = 0
            self.idle = False
            self.cycles += 1
            return 1
        if self.idle:
            self.cycles += 1
            return 1

        bus = self.bus
        r = self.r
        P = self.p
        op = bus.read(r[P])
        r[P] = (r[P] + 1) & 0xFFFF
        i = op >> 4
        n = op & 15
        c = 2

        if i == 0x0:                                   # IDL (00); LDN (01-0F)
            if n == 0:
                self.idle = True
            else:
                self.d = bus.read(r[n])
        elif i == 0x1:                                 # INC
            r[n] = (r[n] + 1) & 0xFFFF
        elif i == 0x2:                                 # DEC
            r[n] = (r[n] - 1) & 0xFFFF
        elif i == 0x3:                                 # short branches; 38 is SKP
            if n == 8:
                r[P] = (r[P] + 1) & 0xFFFF
            else:
                at = r[P]
                if self.cond(n):
                    # the address byte replaces the low byte of the program counter
                    r[P] = (at & 0xFF00) | bus.read(at)
                else:
                    r[P] = (at + 1) & 0xFFFF
        elif i == 0x4:                                 # LDA
            self.d = bus.read(r[n])
            r[n] = (r[n] + 1) & 0xFFFF
        elif i == 0x5:                                 # STR
            bus.write(r[n], self.d)
        elif i == 0x6:
            X = self.x
            if n == 0:                                 # IRX
                r[X] = (r[X] + 1) & 0xFFFF
            elif n < 8:                                # OUT n
                bus.out(n, bus.read(r[X]))
                r[X] = (r[X] + 1) & 0xFFFF
            else:                                      # INP n; 68 as INP 0
                v = bus.inp(n - 8) & 0xFF
                bus.write(r[X], v)
                self.d = v
        elif i == 0x7:
            self._op7(n)
        elif i == 0x8:                                 # GLO
            self.d = r[n] & 0xFF
        elif i == 0x9:                                 # GHI
            self.d = r[n] >> 8
        elif i == 0xA:                                 # PLO
            r[n] = (r[n] & 0xFF00) | self.d
        elif i == 0xB:                                 # PHI
            r[n] = (r[n] & 0x00FF) | (self.d << 8)
        elif i == 0xC:                                 # long branch, long skip, NOP
            c = 3
            self._opC(n)
        elif i == 0xD:                                 # SEP
            self.p = n
        elif i == 0xE:                                 # SEX
            self.x = n
        else:
            self._opF(n)
        self.cycles += c
        return c

    def cond(self, n):
        """Short-branch condition for 3N, N != 8: 0-7 test, 9-F the inverse."""
        k = n & 7
        if k == 0:
            t = True
        elif k == 1:
            t = self.q == 1
        elif k == 2:
            t = self.d == 0
        elif k == 3:
            t = self.df == 1
        else:
            t = bool(self.bus.ef(k - 3))               # B1-B4 / BN1-BN4
        return t if n < 8 else not t

    def _op7(self, n):
        bus = self.bus
        r = self.r
        X = self.x
        P = self.p
        if n <= 1:                                     # RET (70), DIS (71)
            v = bus.read(r[X])
            r[X] = (r[X] + 1) & 0xFFFF
            self.x = v >> 4
            self.p = v & 15
            self.ie = 1 if n == 0 else 0
        elif n == 2:                                   # LDXA
            self.d = bus.read(r[X])
            r[X] = (r[X] + 1) & 0xFFFF
        elif n == 3:                                   # STXD
            bus.write(r[X], self.d)
            r[X] = (r[X] - 1) & 0xFFFF
        elif n == 4:                                   # ADC
            self._add(bus.read(r[X]), self.df)
        elif n == 5:                                   # SDB: M - D - !DF
            self._sub(bus.read(r[X]), self.d, self.df)
        elif n == 6:                                   # SHRC
            c = self.d & 1
            self.d = (self.d >> 1) | (self.df << 7)
            self.df = c
        elif n == 7:                                   # SMB: D - M - !DF
            self._sub(self.d, bus.read(r[X]), self.df)
        elif n == 8:                                   # SAV
            bus.write(r[X], self.t)
        elif n == 9:                                   # MARK
            self.t = (X << 4) | P
            bus.write(r[2], self.t)
            self.x = P
            r[2] = (r[2] - 1) & 0xFFFF
        elif n == 0xA:                                 # REQ
            self.q = 0
        elif n == 0xB:                                 # SEQ
            self.q = 1
        elif n == 0xC:                                 # ADCI
            self._add(self._imm(), self.df)
        elif n == 0xD:                                 # SDBI
            m = self._imm()
            self._sub(m, self.d, self.df)
        elif n == 0xE:                                 # SHLC
            c = self.d >> 7
            self.d = ((self.d << 1) | self.df) & 0xFF
            self.df = c
        else:                                          # SMBI
            m = self._imm()
            self._sub(self.d, m, self.df)

    _LONG = {
        0x0: lambda s: True,          # LBR
        0x1: lambda s: s.q == 1,      # LBQ
        0x2: lambda s: s.d == 0,      # LBZ
        0x3: lambda s: s.df == 1,     # LBDF
        0x5: lambda s: s.q == 0,      # LSNQ
        0x6: lambda s: s.d != 0,      # LSNZ
        0x7: lambda s: s.df == 0,     # LSNF
        0x8: lambda s: True,          # LSKP (NLBR)
        0x9: lambda s: s.q == 0,      # LBNQ
        0xA: lambda s: s.d != 0,      # LBNZ
        0xB: lambda s: s.df == 0,     # LBNF
        0xC: lambda s: s.ie == 1,     # LSIE
        0xD: lambda s: s.q == 1,      # LSQ
        0xE: lambda s: s.d == 0,      # LSZ
        0xF: lambda s: s.df == 1,     # LSDF
    }

    def _opC(self, n):
        """C0-C3, C9-CB long branch; C4 NOP; C8 LSKP; the rest long skips."""
        if n == 4:
            return
        r = self.r
        P = self.p
        t = self._LONG[n](self)
        is_branch = n <= 3 or 9 <= n <= 11
        if is_branch and t:
            hi = self.bus.read(r[P])
            lo = self.bus.read((r[P] + 1) & 0xFFFF)
            r[P] = (hi << 8) | lo
        elif is_branch or t:
            r[P] = (r[P] + 2) & 0xFFFF                 # branch not taken, or skip taken

    def _opF(self, n):
        # F0-F7 take M(R(X)); F8-FF (except FE) the immediate byte. F6/FE shift D.
        if n == 6 or n == 14:
            m = 0
        elif n >= 8:
            m = self._imm()
        else:
            m = self.bus.read(self.r[self.x])
        k = n & 7
        if k == 0:
            self.d = m                                 # LDX / LDI
        elif k == 1:
            self.d |= m                                # OR / ORI
        elif k == 2:
            self.d &= m                                # AND / ANI
        elif k == 3:
            self.d ^= m                                # XOR / XRI
        elif k == 4:
            self._add(m, 0)                            # ADD / ADI
        elif k == 5:
            self._sub(m, self.d, 1)                    # SD / SDI: M - D
        elif k == 6:
            if n == 6:                                 # SHR
                self.df = self.d & 1
                self.d >>= 1
            else:                                      # SHL
                self.df = self.d >> 7
                self.d = (self.d << 1) & 0xFF
        else:
            self._sub(self.d, m, 1)                    # SM / SMI: D - M

    def _imm(self):
        r = self.r
        v = self.bus.read(r[self.p])
        r[self.p] = (r[self.p] + 1) & 0xFFFF
        return v

    def _add(self, m, carry):
        s = m + self.d + carry
        self.d = s & 0xFF
        self.df = s >> 8

    def _sub(self, a, b, df):
        """a - b - (not DF). DF = 1 means no borrow."""
        s = a - b - (1 - df)
        self.d = s & 0xFF
        self.df = 1 if s >= 0 else 0

    def state(self):
        return {'d': self.d, 'df': self.df, 'x': self.x, 'p': self.p, 't': self.t,
                'q': self.q, 'ie': self.ie, 'idle': int(self.idle), 'r': list(self.r)}
