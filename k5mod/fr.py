"""Tiny Fujitsu FR (FR80/FR81 subset) assembler for the instructions the K-5 patches use.

Every encoding here was checked against a disassembler while developing the patches; tests/test_fr.py
pins the encodings of all instructions used by the patch code.
"""


def r(n):
    n = n.lower()
    assert n != 'rp', 'rp is not a general register (use mov_rs / push / pop)'
    v = int(n.lstrip('r'))
    assert 0 <= v < 16
    return v


def h(v, n=2):
    return v.to_bytes(n, 'big')


class Asm:
    BR = dict(bra=0, beq=2, bne=3, bc=4, bnc=5, bn=6, bp=7, blt=0xA, bge=0xB, ble=0xC, bgt=0xD, bls=0xE, bhi=0xF)

    def __init__(s, org):
        s.org = org
        s.code = bytearray()
        s.labels = {}
        s.fix = []

    pc = property(lambda s: s.org + len(s.code))

    def label(s, n): s.labels[n] = s.pc
    def emit(s, b): s.code += b
    def ldi32(s, v, ri): s.emit(h(0x9F80 | r(ri)) + h(v & 0xffffffff, 4))                 # ldi:32 #v, Ri
    def ldi20(s, v, ri): assert 0 <= v < 1 << 20; s.emit(h(0x9B00 | (v >> 16) << 4 | r(ri)) + h(v & 0xffff))
    def ldi8(s, v, ri): assert 0 <= v < 256; s.emit(h(0xC000 | v << 4 | r(ri)))
    def ld(s, rj, ri): s.emit(h(0x0400 | r(rj) << 4 | r(ri)))          # ld @Rj, Ri
    def ld13(s, rj, ri): s.emit(h(0x0000 | r(rj) << 4 | r(ri)))        # ld @(R13,Rj), Ri
    def lduh13(s, rj, ri): s.emit(h(0x0100 | r(rj) << 4 | r(ri)))      # lduh @(R13,Rj), Ri
    def ldub13(s, rj, ri): s.emit(h(0x0200 | r(rj) << 4 | r(ri)))      # ldub @(R13,Rj), Ri
    def st(s, ri, rj): s.emit(h(0x1400 | r(rj) << 4 | r(ri)))          # st Ri, @Rj
    def st13(s, ri, rj): s.emit(h(0x1000 | r(rj) << 4 | r(ri)))        # st Ri, @(R13,Rj)
    def stb13(s, ri, rj): s.emit(h(0x1200 | r(rj) << 4 | r(ri)))       # stb Ri, @(R13,Rj)
    def mov(s, rj, ri): s.emit(h(0x8B00 | r(rj) << 4 | r(ri)))         # mov Rj, Ri
    def cmp(s, rj, ri): s.emit(h(0xAA00 | r(rj) << 4 | r(ri)))         # flags of Ri - Rj
    def cmpi(s, i, ri): assert 0 <= i < 16; s.emit(h(0xA800 | i << 4 | r(ri)))
    def addn(s, rj, ri): s.emit(h(0xA200 | r(rj) << 4 | r(ri)))        # addn Rj, Ri (Ri += Rj, flags kept)
    def addni(s, i, ri): assert 0 <= i < 16; s.emit(h(0xA000 | i << 4 | r(ri)))   # addn #i, Ri
    def subn(s, rj, ri): s.emit(h(0xAE00 | r(rj) << 4 | r(ri)))        # subn Rj, Ri (Ri -= Rj, flags kept)
    def lsli(s, i, ri): assert 0 <= i < 16; s.emit(h(0xB400 | i << 4 | r(ri)))    # lsl #i, Ri
    def extsh(s, ri): s.emit(h(0x97A0 | r(ri)))                        # extsh Ri
    def sth(s, ri, rj): s.emit(h(0x1500 | r(rj) << 4 | r(ri)))          # sth Ri, @Rj
    def sth13(s, ri, rj): s.emit(h(0x1100 | r(rj) << 4 | r(ri)))       # sth Ri, @(R13,Rj)
    def stb(s, ri, rj): s.emit(h(0x1600 | r(rj) << 4 | r(ri)))          # stb Ri, @Rj
    def and_(s, rj, ri): s.emit(h(0x8200 | r(rj) << 4 | r(ri)))        # and Rj, Ri (Ri &= Rj)
    def mov_rs(s, rs, ri):                                             # mov RS, Ri (TBR 0, RP 1, MDH 4, MDL 5)
        s.emit(h(0xB700 | dict(tbr=0, rp=1, ssp=2, usp=3, mdh=4, mdl=5)[rs] << 4 | r(ri)))
    def nop(s): s.emit(h(0x9FA0))
    def addsp(s, n): assert n % 4 == 0 and -512 <= n < 512; s.emit(h(0xA300 | (n // 4) & 0xFF))   # addsp #n

    def push(s, ri): s.emit(h(0x1781) if ri == 'rp' else h(0x1700 | r(ri)))   # st Ri, @-r15
    def pop(s, ri): s.emit(h(0x0781) if ri == 'rp' else h(0x0700 | r(ri)))    # ld @r15+, Ri
    def call(s, ri): s.emit(h(0x9710 | r(ri)))                                # call @Ri
    def jmp(s, ri): s.emit(h(0x9700 | r(ri)))                                 # jmp @Ri
    def ret(s): s.emit(h(0x9720))

    def b(s, cond, lab):
        s.fix.append((len(s.code), lab))
        s.emit(h(0xE000 | s.BR[cond] << 8))

    def finish(s):
        for o, lab in s.fix:
            disp = (s.labels[lab] - (s.org + o + 2)) // 2
            assert -128 <= disp < 128, lab
            s.code[o + 1] = disp & 0xff
        return bytes(s.code)
