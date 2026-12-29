"""Focal length in Live View: "43mm" at the bottom left, just above the bottom info line (as lvfocal on the K-3).

Value: the lens focal length (x100) read the way the camera's own UI code does it (0x105D10F0): a lens-data object on
the stack (ctor 0x104930F2), a snapshot of the current lens data 0x1049100A([cam+0xC], buf), the focal length
0x1047B4C2(-, buf) - the function EXIF uses too - and the dtor 0x1049314C(buf, 2); cam = [LV object + 0x54].
A lens without data (0) shows the focal length entered for Shake Reduction (setting 0x94 -> u16 table 0x10771524).

Where: Live View has one text element visible on the normal screen that the firmware uses only while magnifying,
the magnifier label "x%d" (element 0x15D006C). Whenever the firmware would hide it, lvfocal fills it with the focal
length and moves it to (16, 380) on the 720x480 screen (element vtable: setPos +0x18/+0x1C with a pointer to {x, y},
show +8/+0xC). It holds 26 characters, room for a lens name later.

LBL(obj) does that; it runs from four hooks:
  A  prologue of the LV visibility function 0x1035A22E(obj), when not magnified (0x1034ABD0(obj) == 0);
  B  the show(label, on) block at 0x10358DE0 in 0x10358D50(obj r8, on r9): magnified -> stock show; else LBL;
  C  the set-text call at 0x10359B28 in 0x10359ACC(obj r9): "x%d" is written only while magnified (on leaving the
     loupe the firmware calls it once more with "x1");
  D  prologue of the LV update method 0x1034871C (vtable +0x8C), when not magnified, so the value follows the zoom ring.
Tested on a K-5 as test 13e (2026-12-09).

With lensprofile (build(lensprofile=...)) the cave moves to 0x107D2000 and LBL shows the profile name instead of the
focal length for a lens without data and a chosen profile: while choosing ("> name" / "> none") and for 3 s after a
change (state +0x18, kernel ms clock); afterwards the focal length again. Tested on a K-5 as tests 20b-30.
"""
from .fr import Asm, h
from .target import A, HX, R

HOOK_A, ORIG_A, BACK_A = A(0x1035A22E), HX('17810f078ff0a3fe'), A(0x1035A236)
HOOK_B, BACK_B = A(0x10358DE0), A(0x10358E04)
ORIG_B = HX('9f85015d006c9f8c1022fd869f1c')      # first 14 bytes of the 36-byte block (rest left, now dead)
HOOK_D, ORIG_D, BACK_D = A(0x1034871C), HX('17810f048ff08b48'), A(0x10348724)   # LV update method (vtable +0x8C)
HOOK_C, ORIG_C = A(0x10359B28), HX('9f8c101f698c')   # ldi:32 SETTXT,r12 before call:D @r12; mov r8,r5
GETEL, SETTXT, SPRINTF, MAGNIFIED = A(0x1022FD86), A(0x101F698C), A(0x106E89DE), A(0x1034ABD0)
LCTOR, LSNAP, LFOCAL, LDTOR = A(0x104930F2), A(0x1049100A), A(0x1047B4C2), A(0x1049314C)
GETSET, FTABLE, NTABLE = A(0x104F7F3C), A(0x10771524), 34
EL_C = 0x15D006C
CAVE = 0x107D0700
X, Y = 16, 380            # top-left of the text (test 13: y=396 sat too close to the bottom line)
DEBUG = False             # True: diagnostic text "%dmm L%d T%x" (mm, raw lens focal x100 or -1, [cam+0x4C]) as test 13d
FMT = b'%dmm L%d T%x' if DEBUG else b'%dmm'   # the field holds 26 characters before it wraps (test 13b probe)
FRAME = 0xC0              # r15+0 varargs slot, +8 lens buffer (0x60), +0x68 text (64), +0xA8 point, +0xB0 raw focal
BUF, TXT, PT, RAW, T4C = 0x08, 0x68, 0xA8, 0xB0, 0xB4

def sp_plus(a, off, ri): a.mov('r15', ri); a.ldi8(off, 'r12'); a.addn('r12', ri)

FARFIX = []
def far(a, cond, lab):     # conditional branch with unlimited range: inverted short branch over ldi:32 + jmp
    inv = dict(beq='bne', bne='beq')[cond]; n = f'_f{len(FARFIX)}'
    a.b(inv, n); a.ldi32(0, 'r12'); FARFIX.append((len(a.code) - 4, lab)); a.jmp('r12'); a.label(n)

def show(a, rel, val):     # show(el in rel, val)
    a.mov(rel, 'r4'); a.ldi8(0x28, 'r13'); a.ld13('r4', 'r12')
    a.ldi8(8, 'r13'); a.lduh13('r12', 'r0'); a.ldi8(0xC, 'r13'); a.ld13('r12', 'r12')
    a.extsh('r0'); a.addn('r0', 'r4'); a.ldi8(val, 'r5'); a.call('r12')

# lensprofile variant: where the A-mode state and the profile table are (set by lensprofile)
LP_CAVE = 0x107D2000
LP_HWM, LP_GUARD, LP_NOW = R(0xC0004F54), 0x18000, R(0x6A01423C)
LP_SEL, LP_PROF, LP_TS, LP_SHOW_MS = 0x14, 0x10, 0x18, 3000
LP_FMTS = {'name': b'%s', 'selname': b'> %s', 'selmm': b'> none', 'mm': b'%dmm'}


def build(lensprofile=None):
    """lensprofile: None, or an object with STATE, MAGIC and PROF_TAB (k5mod.lensprofile)."""
    lp = lensprofile
    cave = LP_CAVE if lp else CAVE
    a = Asm(cave); fmt_fix = []; am_fix = []; FARFIX.clear()
    # ---- LBL(obj r4) ----
    a.label('LBL')
    for x in ('rp', 'r8', 'r9', 'r10', 'r11'): a.push(x)
    a.addsp(-FRAME)
    a.mov('r4', 'r8')
    a.ldi32(EL_C, 'r5'); a.ldi32(GETEL, 'r12'); a.call('r12')
    a.cmpi(0, 'r4'); far(a, 'beq', 'out'); a.mov('r4', 'r9')
    a.ldi8(0, 'r10')
    a.ldi32(0xFFFFFFFF, 'r0'); sp_plus(a, RAW, 'r1'); a.st('r0', 'r1'); a.ldi8(0, 'r0'); a.ldi8(4, 'r13'); a.st13('r0', 'r1')
    a.ldi8(0x54, 'r13'); a.ld13('r8', 'r11'); a.cmpi(0, 'r11'); far(a, 'beq', 'have')
    a.ldi8(0xC, 'r13'); a.ld13('r11', 'r0'); a.cmpi(0, 'r0'); a.b('beq', 'manual')
    a.ldi8(0x4C, 'r13'); a.ld13('r11', 'r0'); sp_plus(a, T4C, 'r1'); a.st('r0', 'r1')     # (1047B4C2 ignores r4; only shown in DEBUG)
    sp_plus(a, BUF, 'r4'); a.ldi32(LCTOR, 'r12'); a.call('r12')
    a.ldi8(0xC, 'r13'); a.ld13('r11', 'r4'); sp_plus(a, BUF, 'r5'); a.ldi32(LSNAP, 'r12'); a.call('r12')
    a.ldi8(0x4C, 'r13'); a.ld13('r11', 'r4'); sp_plus(a, BUF, 'r5'); a.ldi32(LFOCAL, 'r12'); a.call('r12')
    a.mov('r4', 'r10'); sp_plus(a, RAW, 'r1'); a.st('r4', 'r1')
    sp_plus(a, BUF, 'r4'); a.ldi8(2, 'r5'); a.ldi32(LDTOR, 'r12'); a.call('r12')
    # mm = (f + 50) / 100 by subtraction (f <= ~100000)
    a.ldi8(50, 'r12'); a.addn('r12', 'r10'); a.ldi8(0, 'r0'); a.ldi8(100, 'r12')
    a.label('div'); a.cmp('r12', 'r10'); a.b('bc', 'divd'); a.subn('r12', 'r10'); a.addni(1, 'r0'); a.b('bra', 'div')
    a.label('divd'); a.mov('r0', 'r10')
    a.label('manual')
    a.cmpi(0, 'r10'); a.b('bne', 'have')
    a.mov('r11', 'r4'); a.ldi8(0x94, 'r5'); a.ldi32(GETSET, 'r12'); a.call('r12')
    a.ldi8(NTABLE, 'r12'); a.cmp('r12', 'r4'); a.b('bnc', 'have')
    a.lsli(1, 'r4'); a.ldi32(FTABLE, 'r13'); a.lduh13('r4', 'r10')
    a.label('have')
    a.cmpi(0, 'r10'); a.b('bne', 'txt')
    show(a, 'r9', 0)
    if lp:
        far(a, 'beq', 'out'); far(a, 'bne', 'out')                    # (longer code: unconditional far jump)
    else:
        a.b('bra', 'out')
    a.label('txt')
    if not lp:
        sp_plus(a, TXT, 'r4'); a.ldi32(0, 'r5'); fmt_fix.append(len(a.code) - 4)
        a.mov('r10', 'r6')
    else:
        a.ldi32(0, 'r5'); fmt_fix.append(len(a.code) - 4); a.mov('r10', 'r6')
        a.ldi32(LP_HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(LP_GUARD, 'r13'); a.cmp('r13', 'r12'); a.b('bnc', 'amx')
        a.ldi32(lp.STATE, 'r12'); a.ld('r12', 'r1'); a.ldi32(lp.MAGIC, 'r13'); a.cmp('r13', 'r1'); a.b('bne', 'amx')
        sp_plus(a, RAW, 'r1'); a.ld('r1', 'r1'); a.cmpi(0, 'r1'); a.b('bne', 'amx')      # the lens gave a focal length
        a.ldi32(lp.STATE, 'r1'); a.ldi8(LP_SEL, 'r13'); a.ld13('r1', 'r2'); a.ldi8(LP_PROF, 'r13'); a.ld13('r1', 'r3')
        a.cmpi(0, 'r3'); a.b('beq', 'amnp')
        a.ldi32(lp.PROF_TAB, 'r13'); a.ld('r13', 'r0'); a.cmp('r3', 'r0'); a.b('bc', 'amx')   # count < profile
        a.mov('r3', 'r6'); a.ldi32(0xFFFFFFFF, 'r0'); a.addn('r0', 'r6'); a.lsli(5, 'r6')
        a.ldi32(lp.PROF_TAB + 4, 'r0'); a.addn('r0', 'r6')
        a.ldi32(0, 'r5'); am_fix.append((len(a.code) - 4, 'name'))
        a.cmpi(0, 'r2'); a.b('beq', 'amt')
        a.ldi32(0, 'r5'); am_fix.append((len(a.code) - 4, 'selname')); a.b('bra', 'amx')
        a.label('amt')                                                   # not choosing: the name only for 3 s
        a.ldi32(LP_NOW, 'r12'); a.ld('r12', 'r0'); a.ldi32(lp.STATE, 'r1'); a.ldi8(LP_TS, 'r13'); a.ld13('r1', 'r1')
        a.subn('r1', 'r0'); a.ldi20(LP_SHOW_MS, 'r12'); a.cmp('r12', 'r0'); a.b('bc', 'amx')
        a.ldi32(0, 'r5'); am_fix.append((len(a.code) - 4, 'mm')); a.mov('r10', 'r6'); a.b('bra', 'amx')
        a.label('amnp')
        a.cmpi(0, 'r2'); a.b('beq', 'amx')
        a.ldi32(0, 'r5'); am_fix.append((len(a.code) - 4, 'selmm'))
        a.label('amx')
        sp_plus(a, TXT, 'r4')
    sp_plus(a, RAW, 'r1'); a.ld('r1', 'r7'); a.ldi8(4, 'r13'); a.ld13('r1', 'r0'); a.st('r0', 'r15'); a.ldi32(SPRINTF, 'r12'); a.call('r12')
    a.mov('r9', 'r4'); sp_plus(a, TXT, 'r5'); a.ldi32(SETTXT, 'r12'); a.call('r12')
    sp_plus(a, PT, 'r5'); a.ldi32(X, 'r0'); a.st('r0', 'r5'); a.ldi32(Y, 'r0'); a.ldi8(4, 'r13'); a.st13('r0', 'r5')
    a.mov('r9', 'r4'); a.ldi8(0x28, 'r13'); a.ld13('r4', 'r12'); a.ldi8(0x18, 'r0'); a.addn('r0', 'r12')
    a.ldi8(0, 'r13'); a.lduh13('r12', 'r0'); a.ldi8(4, 'r13'); a.ld13('r12', 'r12')
    a.extsh('r0'); a.addn('r0', 'r4'); a.call('r12')
    show(a, 'r9', 1)
    a.label('out')
    a.addsp(FRAME)
    for x in ('r11', 'r10', 'r9', 'r8', 'rp'): a.pop(x)
    a.ret()
    # ---- hook A: visibility prologue ----
    a.label('A')
    a.push('rp'); a.push('r8'); a.mov('r4', 'r8')
    a.ldi32(MAGNIFIED, 'r12'); a.call('r12'); a.cmpi(0, 'r4'); a.b('bne', 'A1')
    a.mov('r8', 'r4'); a.ldi32(0, 'r12'); lbl_fix = [len(a.code) - 4]; a.call('r12')
    a.label('A1')
    a.mov('r8', 'r4'); a.pop('r8'); a.pop('rp')
    a.emit(ORIG_A); a.ldi32(BACK_A, 'r12'); a.jmp('r12')
    # ---- hook B: show(C, on) in 0x10358D50 (r4 = obj, r5 = on) ----
    a.label('B')
    a.push('rp'); a.push('r8'); a.mov('r4', 'r8')
    a.cmpi(0, 'r5'); a.b('beq', 'Boff')
    a.ldi32(MAGNIFIED, 'r12'); a.call('r12'); a.cmpi(0, 'r4'); a.b('bne', 'Bon')
    a.label('Boff')
    a.mov('r8', 'r4'); a.ldi32(0, 'r12'); lbl_fix.append(len(a.code) - 4); a.call('r12'); a.b('bra', 'Bx')
    a.label('Bon')
    a.mov('r8', 'r4')
    a.ldi32(EL_C, 'r5'); a.ldi32(GETEL, 'r12'); a.call('r12'); a.cmpi(0, 'r4'); a.b('beq', 'Bx')
    a.mov('r4', 'r0'); show(a, 'r0', 1)
    a.label('Bx')
    a.pop('r8'); a.pop('rp'); a.ret()
    # ---- hook D: LV update method prologue: LBL when not magnified (test 13e: keeps the value live while zooming) ----
    a.label('D')
    a.push('rp'); a.push('r8'); a.mov('r4', 'r8')
    a.ldi32(MAGNIFIED, 'r12'); a.call('r12'); a.cmpi(0, 'r4'); a.b('bne', 'D1')
    a.mov('r8', 'r4'); a.ldi32(0, 'r12'); lbl_fix.append(len(a.code) - 4); a.call('r12')
    a.label('D1')
    a.mov('r8', 'r4'); a.pop('r8'); a.pop('rp')
    a.emit(ORIG_D); a.ldi32(BACK_D, 'r12'); a.jmp('r12')
    # ---- hook C: set-text call in 0x10359ACC(obj r9) ("x%d" into C): only while magnified ----
    a.label('C')
    a.push('rp'); a.push('r8'); a.push('r10'); a.mov('r4', 'r8'); a.mov('r5', 'r10')
    a.mov('r9', 'r4'); a.ldi32(MAGNIFIED, 'r12'); a.call('r12'); a.cmpi(0, 'r4'); a.b('beq', 'Cx')
    a.mov('r8', 'r4'); a.mov('r10', 'r5'); a.ldi32(SETTXT, 'r12'); a.call('r12')
    a.label('Cx')
    a.pop('r10'); a.pop('r8'); a.pop('rp'); a.ret()
    code = bytearray(a.finish())
    labs = a.labels
    for o in lbl_fix: code[o:o + 4] = labs['LBL'].to_bytes(4, 'big')
    for o, lab in FARFIX: code[o:o + 4] = labs[lab].to_bytes(4, 'big')
    while (cave + len(code)) % 4: code += h(0x9FA0)              # nop
    for o in fmt_fix: code[o:o + 4] = (cave + len(code)).to_bytes(4, 'big')
    assert len(FMT) + 4 < 64; code += FMT + b'\x00'
    for o, k in am_fix:
        while (cave + len(code)) % 2: code += b'\x00'
        code[o:o + 4] = (cave + len(code)).to_bytes(4, 'big'); code += LP_FMTS[k] + b'\x00'
    ha = Asm(HOOK_A); ha.ldi32(labs['A'], 'r12'); ha.jmp('r12')
    hb = Asm(HOOK_B); hb.mov('r8', 'r4'); hb.mov('r9', 'r5'); hb.ldi32(labs['B'], 'r12'); hb.call('r12')
    hb.labels['back'] = BACK_B; hb.b('bra', 'back')
    hc = Asm(HOOK_C); hc.ldi32(labs['C'], 'r12')
    hd = Asm(HOOK_D); hd.ldi32(labs['D'], 'r12'); hd.jmp('r12')
    return bytes(code), [(HOOK_A, ORIG_A, ha.finish()), (HOOK_B, ORIG_B, hb.finish()), (HOOK_C, ORIG_C, hc.finish()), (HOOK_D, ORIG_D, hd.finish())], labs


def apply(img, lensprofile=None):
    """Returns the address of LBL (lensprofile calls it)."""
    code, hooks, labs = build(lensprofile)
    cave = LP_CAVE if lensprofile else CAVE
    img.assert_free(cave, len(code))
    img.put_free(cave, code)
    for a, old, new in hooks:
        img.put(a, old, new)
    return labs['LBL']
