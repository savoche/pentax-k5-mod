"""focuszoom, part 1: the instant-review zoom opens at the focus point.

After a shot, the first zoom-in of the instant review (rear dial) opens at
  - the AF frame for a Live View shot (the frame also used for MakerNote 0x0231; 720x480 screen coordinates),
  - the selected AF point for a viewfinder shot with AF point "Select" (positions measured on a K-5: PT_FRAC);
auto / spot / anything else: the centre, as stock. Further zooming, scrolling and PLAY are unchanged.

Hooks (cave 0x107D1A00; record 0xC003C000 'K5RZ' in the bump-arena tail, only while [0xC0004F54] < 0x18000):
  SNAP 0x1058830E  MakerNote 0x0231 setter: copies the shot words S+0x734..+0x76F (S+0x738 = LV flag, S+0x73C AF
                   block {u32 720, 480, w, h; u16 x, y}) and the ms clock into the record (sequence-locked)
  AFP  0x10585BE6  MakerNote 0x000E (AF point selected) setter: the value (1..11 = Select point) for the record
  ZOOM 0x1025FF3E  review zoom command 0 (level += param): once per record (fresh < 15 s), sets the screen's centre
                   +0xF0/+0xF2, clamped to half the new window (scale table 0x1070D3D2)
Tested on a K-5 as tests 24c / 25 / 25b (2026-12-11).
"""
from .fr import Asm, h, r
from .target import A, HX, R, V

HWM, GUARD = R(0xC0004F54), 0x18000          # bump-arena high-water mark: our RAM (0xC003Cxxx) is free while < GUARD


def guard(a, tag):
    """branch to tag unless [HWM] < GUARD. Uses r12, r13."""
    a.ldi32(HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r12'); a.b('bnc', tag)

CAVE = 0x107D1A00
REC, MAGIC = R(0xC003C000), 0x4B355A52        # 'K5RZ'
NOW = R(0x6A01423C)
MAX_AGE = 15000
SNAP, SNAP_ORIG, SNAP_CONT = A(0x1058830E), HX('17818fc08b59c64d'), A(0x10588316)
ZOOM, ZOOM_ORIG, ZOOM_CONT = A(0x1025FF3E), HX('cf6d01818bb097b0'), A(0x1025FF46)
ZTAB = A(0x1070D3D2)
SH_LV, SH_AF, SH_FROM, SH_WORDS = V(0x738, 0x73C), V(0x73C, 0x740), V(0x734, 0x738), 15   # the shot block grew by 4 bytes on the K-5 II
R_LV = 0x10 + (SH_LV - SH_FROM)            # REC offset of the word holding the LV byte (byte 0 of that word)
R_AF = 0x10 + (SH_AF - SH_FROM)
SC_CX, SC_CY, SC_LVL, SC_W, SC_H = 0xF0, 0xF2, 0xF6, 0xF8, 0xFA
INV720, INV480 = 5965233, 8947849          # ceil(2^32 / 720), ceil(2^32 / 480)
# K-5: the setter's common tail (mov r9,r4; ldi:32 AFP_FN,r12; [call:D @r12; ldi:8 #0,r5]).
# K-5 II / IIs: the viewfinder case is a function of its own with the tag in r11; the hook is on its tail
# (ldi:32 AFP_FN,r12; call:D @r12; [ldi:8 #0,r5]) and returns behind the delay slot.
AFP, AFP_CONT = A(0x10585BE6), A(0x10585BF2)
AFP_ORIG = V(HX('8b949f8c10568f20'), HX('9f8c10568f209f1c'))
AFP_TAG = V('r9', 'r11')
AFP_FN = A(0x10568F20)
PMARK, P_AGE = 0xA5, 3000
# AF-point centres as fractions of the frame (exiftool order 1..11). Test 25b: measured from calibration
# JPEGs IMG18611..18621 (target centroid per point, 50 mm, handheld), then made symmetric about the frame centre:
# measured x: UL .356 top .497 UR .644 | left .200 midL .348 centre .501 midR .651 right .802 | LL .355 bottom .494
# LR .646;  y: upper row .328-.335, middle .483-.505, lower .656-.669  ->  inner columns +-.147, far +-.301,
# rows +-.165.
PT_FRAC = [(0.353, 0.335), (0.500, 0.335), (0.647, 0.335),     # 1 upper-left, 2 top, 3 upper-right
           (0.199, 0.500), (0.353, 0.500), (0.500, 0.500),     # 4 left, 5 mid-left, 6 centre
           (0.647, 0.500), (0.801, 0.500),                     # 7 mid-right, 8 right
           (0.353, 0.665), (0.500, 0.665), (0.647, 0.665)]     # 9 lower-left, 10 bottom, 11 lower-right
PT = [(round(x * 4096), round(y * 4096)) for x, y in PT_FRAC]


def pt_table():
    return b''.join(x.to_bytes(2, 'big') + y.to_bytes(2, 'big') for x, y in PT)


def mulu(a, rj, ri): a.emit(h(0xAB00 | r(rj) << 4 | r(ri)))
def mdh(a, ri): a.emit(h(0xB740 | r(ri)))
def mdl(a, ri): a.emit(h(0xB750 | r(ri)))
def lsr(a, n, ri):
    assert 0 <= n < 32
    a.emit(h((0xB000 if n < 16 else 0xB100) | (n & 15) << 4 | r(ri)))
def sub(a, rj, ri): a.emit(h(0xAC00 | r(rj) << 4 | r(ri)))           # ri -= rj


FAR = []
INV = dict(beq='bne', bne='beq', bc='bnc', bnc='bc', blt='bge', bge='blt', ble='bgt', bgt='ble', bhi='bls', bls='bhi')


def BF(a, cond, lab):
    """far conditional branch via r12"""
    n = f'_f{len(FAR)}'
    a.b(INV[cond], n); a.ldi32(0, 'r12'); FAR.append((len(a.code) - 4, lab)); a.jmp('r12'); a.label(n)


def build():
    FAR.clear()
    a = Asm(CAVE)
    # ================= SNAP (r4 = provider; r0-r3, r12, r13 free) =================
    a.label('S')
    guard(a, 'So')
    a.ldi8(0x64, 'r13'); a.ld13('r4', 'r1')                            # r1 = shot block
    a.cmpi(0, 'r1'); a.b('beq', 'So')
    a.ldi8(3, 'r0'); a.and_('r1', 'r0'); a.cmpi(0, 'r0'); a.b('bne', 'So')
    a.ldi32(REC, 'r2')
    a.ld('r2', 'r0'); a.ldi32(MAGIC, 'r3'); a.cmp('r3', 'r0'); a.b('beq', 'Sm')
    # init: zero 0x64 bytes, then magic
    a.ldi8(0, 'r0'); a.ldi8(0x68, 'r13')
    a.label('Sz')
    a.ldi8(4, 'r3'); sub(a, 'r3', 'r13'); a.st13('r0', 'r2'); a.cmpi(0, 'r13'); a.b('bne', 'Sz')
    a.ldi32(MAGIC, 'r3'); a.st('r3', 'r2')
    a.label('Sm')
    a.ldi8(4, 'r13'); a.ld13('r2', 'r3'); a.ldi8(1, 'r0'); a.emit(h(0x9200 | r('r0') << 4 | r('r3')))   # or r0,r3 (odd)
    a.st13('r3', 'r2')
    # copy 15 words S+0x734.. -> REC+0x10..
    a.ldi20(SH_FROM, 'r0'); a.addn('r0', 'r1')                         # r1 = S+0x734
    a.mov('r2', 'r12'); a.ldi8(0x10, 'r0'); a.addn('r0', 'r12')       # r12 = REC+0x10
    a.ldi8(0, 'r13')
    a.label('Sc')
    a.ld13('r1', 'r0'); a.st13('r0', 'r12'); a.addni(4, 'r13')
    a.ldi8(SH_WORDS * 4, 'r0'); a.cmp('r0', 'r13'); a.b('blt', 'Sc')
    a.ldi32(NOW, 'r12'); a.ld('r12', 'r0'); a.ldi8(8, 'r13'); a.st13('r0', 'r2')
    # OVF AF point: REC+0x68 = pending (+0x6C) if marked and < P_AGE ms old, else 0xFFFFFFFF  (r0 = now)
    a.ldi8(0x70, 'r13'); a.ld13('r2', 'r1'); sub(a, 'r1', 'r0')        # r0 = now - pending ms
    a.ldi32(0xFFFFFFFF, 'r1')
    a.ldi20(P_AGE, 'r12'); a.cmp('r12', 'r0'); a.b('bnc', 'Sp')        # too old
    a.ldi8(0x6C, 'r13'); a.ld13('r2', 'r0'); a.mov('r0', 'r12'); lsr(a, 24, 'r12')
    a.ldi8(PMARK, 'r13'); a.cmp('r13', 'r12'); a.b('bne', 'Sp')
    a.mov('r0', 'r1')
    a.label('Sp')
    a.ldi8(0x68, 'r13'); a.st13('r1', 'r2')
    a.ldi8(0xC, 'r13'); a.ld13('r2', 'r0'); a.addni(1, 'r0'); a.st13('r0', 'r2')
    a.addni(1, 'r3'); a.ldi8(4, 'r13'); a.st13('r3', 'r2')             # seq even: done
    a.label('So')
    a.emit(SNAP_ORIG); a.ldi32(SNAP_CONT, 'r12'); a.jmp('r12')
    # ================= ZOOM (r8 = screen, r11 = param) =================
    a.label('Z')
    for x in ('r4', 'r5', 'r6', 'r7'): a.push(x)
    a.ldi8(SC_LVL, 'r13'); a.lduh13('r8', 'r1')
    a.ldi32(HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r12'); BF(a, 'bnc', 'Zx')
    a.ldi32(REC, 'r2'); a.ld('r2', 'r0'); a.ldi32(MAGIC, 'r3'); a.cmp('r3', 'r0'); BF(a, 'bne', 'Zx')
    a.ldi8(0x50, 'r13'); a.ld13('r2', 'r0'); a.addni(1, 'r0'); a.st13('r0', 'r2')      # zooms++
    a.ldi8(0x60, 'r13'); a.st13('r1', 'r2')                                             # diag: old level
    a.ldi8(3, 'r7')
    a.ldi8(4, 'r13'); a.ld13('r2', 'r0'); a.ldi8(1, 'r3'); a.and_('r0', 'r3'); a.cmpi(0, 'r3'); BF(a, 'bne', 'Zr')   # writing
    a.ldi8(0xC, 'r13'); a.ld13('r2', 'r0'); a.cmpi(0, 'r0'); BF(a, 'beq', 'Zr')         # no snap yet
    a.ldi32(NOW, 'r12'); a.ld('r12', 'r0'); a.ldi8(8, 'r13'); a.ld13('r2', 'r3'); sub(a, 'r3', 'r0')
    a.ldi20(MAX_AGE, 'r3'); a.cmp('r3', 'r0'); BF(a, 'bnc', 'Zr')                        # age >= MAX_AGE (unsigned)
    # once per shot record: applied seq (+0x64) == seq -> not the first zoom of this picture
    a.ldi8(2, 'r7')
    a.ldi8(4, 'r13'); a.ld13('r2', 'r0'); a.ldi8(0x64, 'r13'); a.ld13('r2', 'r3'); a.cmp('r3', 'r0'); BF(a, 'beq', 'Zr')
    a.st13('r0', 'r2')
    a.ldi8(4, 'r7')
    a.ldi8(R_LV, 'r13'); a.ldub13('r2', 'r0'); a.cmpi(1, 'r0'); BF(a, 'bne', 'Zo')
    a.ldi8(5, 'r7')
    a.ldi8(R_AF, 'r13'); a.ld13('r2', 'r0'); a.ldi20(720, 'r3'); a.cmp('r3', 'r0'); BF(a, 'bne', 'Zr')
    a.ldi8(R_AF + 4, 'r13'); a.ld13('r2', 'r0'); a.ldi20(480, 'r3'); a.cmp('r3', 'r0'); BF(a, 'bne', 'Zr')
    # r4 = w, r5 = h, r6 = x, r1 = y
    a.ldi8(R_AF + 8, 'r13'); a.ld13('r2', 'r4'); a.ldi8(R_AF + 0xC, 'r13'); a.ld13('r2', 'r5')
    a.ldi8(R_AF + 0x10, 'r13'); a.lduh13('r2', 'r6'); a.ldi8(R_AF + 0x12, 'r13'); a.lduh13('r2', 'r1')
    a.cmpi(0, 'r4'); BF(a, 'beq', 'Zr'); a.cmpi(0, 'r5'); BF(a, 'beq', 'Zr')
    a.ldi20(720, 'r3'); a.cmp('r3', 'r4'); BF(a, 'bhi', 'Zr')            # w > 720 (unsigned)
    a.mov('r3', 'r0'); sub(a, 'r4', 'r0'); a.cmp('r0', 'r6'); BF(a, 'bhi', 'Zr')        # x > 720 - w
    a.ldi20(480, 'r3'); a.cmp('r3', 'r5'); BF(a, 'bhi', 'Zr')
    a.mov('r3', 'r0'); sub(a, 'r5', 'r0'); a.cmp('r0', 'r1'); BF(a, 'bhi', 'Zr')
    # tx = x + w/2 (r6), ty = y + h/2 (r1)
    lsr(a, 1, 'r4'); a.addn('r4', 'r6'); lsr(a, 1, 'r5'); a.addn('r5', 'r1')
    a.ldi8(6, 'r7')
    a.ldi8(SC_W, 'r13'); a.lduh13('r8', 'r4'); a.ldi8(SC_H, 'r13'); a.lduh13('r8', 'r5')   # r4 = W, r5 = H
    a.cmpi(0, 'r4'); BF(a, 'beq', 'Zr'); a.cmpi(0, 'r5'); BF(a, 'beq', 'Zr')
    # diag W | H << 16
    a.mov('r5', 'r0'); a.lsli(8, 'r0'); a.lsli(8, 'r0'); a.addn('r4', 'r0'); a.ldi8(0x58, 'r13'); a.st13('r0', 'r2')
    # cx = (2 tx + 1) * W / 1440 = ((2 tx + 1) * W * ceil(2^32/720)) >> 33 ; same for cy with 960
    a.mov('r6', 'r0'); a.addn('r0', 'r0'); a.addni(1, 'r0')            # 2 tx + 1
    a.emit(h(0xAF00 | r('r4') << 4 | r('r0'))); mdl(a, 'r0')           # mul r4,r0 -> mdl = (2tx+1)*W
    a.ldi32(INV720, 'r3'); mulu(a, 'r3', 'r0'); mdh(a, 'r6'); lsr(a, 1, 'r6')          # r6 = cx
    a.mov('r1', 'r0'); a.addn('r0', 'r0'); a.addni(1, 'r0')
    a.emit(h(0xAF00 | r('r5') << 4 | r('r0'))); mdl(a, 'r0')
    a.ldi32(INV480, 'r3'); mulu(a, 'r3', 'r0'); mdh(a, 'r1'); lsr(a, 1, 'r1')          # r1 = cy
    a.ldi8(1, 'r7')
    a.label('Zn')                                                       # common: r4 W, r5 H, r6 cx, r1 cy, r7 result
    # new level = min(param & 0xFFFF, 20); half window hx = W * tab[new] >> 9, hy = H * tab[new] >> 9
    a.mov('r11', 'r0'); a.emit(h(0x97B0 | r('r0')))                    # extuh r0
    a.ldi8(0x60, 'r13'); a.ld13('r2', 'r3'); a.addn('r3', 'r0')        # new = old + param
    a.ldi8(20, 'r3'); a.cmp('r3', 'r0'); a.b('ble', 'Zl'); a.mov('r3', 'r0')
    a.label('Zl')
    a.lsli(1, 'r0'); a.ldi32(ZTAB, 'r13'); a.lduh13('r0', 'r3')        # r3 = tab[new]
    a.mov('r4', 'r0'); a.emit(h(0xAF00 | r('r3') << 4 | r('r0'))); mdl(a, 'r0'); lsr(a, 9, 'r0')   # hx
    # cx = clamp(cx, hx, W - hx)
    a.cmp('r0', 'r6'); a.b('bnc', 'Zc1'); a.mov('r0', 'r6')            # cx < hx -> hx
    a.label('Zc1')
    sub(a, 'r0', 'r4'); a.cmp('r4', 'r6'); a.b('bls', 'Zc2'); a.mov('r4', 'r6')        # cx > W - hx -> W - hx
    a.label('Zc2')
    a.mov('r5', 'r0'); a.emit(h(0xAF00 | r('r3') << 4 | r('r0'))); mdl(a, 'r0'); lsr(a, 9, 'r0')   # hy
    a.cmp('r0', 'r1'); a.b('bnc', 'Zc3'); a.mov('r0', 'r1')
    a.label('Zc3')
    sub(a, 'r0', 'r5'); a.cmp('r5', 'r1'); a.b('bls', 'Zc4'); a.mov('r5', 'r1')
    a.label('Zc4')
    a.ldi8(SC_CX, 'r13'); a.sth13('r6', 'r8'); a.ldi8(SC_CY, 'r13'); a.sth13('r1', 'r8')
    a.mov('r1', 'r0'); a.lsli(8, 'r0'); a.lsli(8, 'r0'); a.addn('r6', 'r0'); a.ldi8(0x5C, 'r13'); a.st13('r0', 'r2')
    a.label('Zr')
    a.ldi8(0x54, 'r13'); a.st13('r7', 'r2')
    a.label('Zx')
    for x in ('r7', 'r6', 'r5', 'r4'): a.pop(x)
    a.emit(ZOOM_ORIG); a.ldi32(ZOOM_CONT, 'r12'); a.jmp('r12')
    # ---- ZOOM, viewfinder shot (LV byte != 1): AF point v = REC+0x68 (marker 0xA5 in the top byte) ----
    a.label('Zo')
    a.ldi8(4, 'r7')
    a.ldi8(0x68, 'r13'); a.ld13('r2', 'r0'); a.mov('r0', 'r3'); lsr(a, 24, 'r3')
    a.ldi8(PMARK, 'r13'); a.cmp('r13', 'r3'); BF(a, 'bne', 'Zr')
    a.emit(h(0x97B0 | r('r0')))                                          # extuh r0
    a.ldi8(1, 'r3'); sub(a, 'r3', 'r0')                                 # v - 1
    a.cmpi(11, 'r0'); BF(a, 'bnc', 'Zr')                                # v - 1 >= 11 (unsigned): auto / centre / none
    a.lsli(2, 'r0'); a.ldi32(0, 'r13'); FAR.append((len(a.code) - 4, 'PT'))
    a.lduh13('r0', 'r6'); a.addni(2, 'r0'); a.lduh13('r0', 'r1')        # r6 = fx, r1 = fy (1/4096)
    a.ldi8(6, 'r7')
    a.ldi8(SC_W, 'r13'); a.lduh13('r8', 'r4'); a.ldi8(SC_H, 'r13'); a.lduh13('r8', 'r5')
    a.cmpi(0, 'r4'); BF(a, 'beq', 'Zr'); a.cmpi(0, 'r5'); BF(a, 'beq', 'Zr')
    a.mov('r5', 'r0'); a.lsli(8, 'r0'); a.lsli(8, 'r0'); a.addn('r4', 'r0'); a.ldi8(0x58, 'r13'); a.st13('r0', 'r2')
    a.emit(h(0xAF00 | r('r4') << 4 | r('r6'))); mdl(a, 'r6'); lsr(a, 12, 'r6')          # cx = W * fx >> 12
    a.emit(h(0xAF00 | r('r5') << 4 | r('r1'))); mdl(a, 'r1'); lsr(a, 12, 'r1')          # cy = H * fy >> 12
    a.ldi8(7, 'r7')
    a.ldi32(0, 'r12'); FAR.append((len(a.code) - 4, 'Zn')); a.jmp('r12')
    # ================= AFP (MakerNote 0x000E setter, r6 = value, r9 = tag) =================
    a.label('A')
    guard(a, 'Ao')
    a.ldi32(REC, 'r2'); a.ldi32(PMARK << 24, 'r0'); a.mov('r6', 'r1'); a.emit(h(0x97B0 | r('r1')))
    a.emit(h(0x9200 | r('r1') << 4 | r('r0')))                          # or r1,r0
    a.ldi8(0x6C, 'r13'); a.st13('r0', 'r2')
    a.ldi32(NOW, 'r12'); a.ld('r12', 'r0'); a.ldi8(0x70, 'r13'); a.st13('r0', 'r2')
    a.label('Ao')
    a.mov(AFP_TAG, 'r4'); a.ldi8(0, 'r5'); a.ldi32(AFP_FN, 'r12'); a.call('r12')
    a.ldi32(AFP_CONT, 'r12'); a.jmp('r12')
    a.label('PT')
    a.emit(pt_table())
    code = bytearray(a.finish())
    for o, lab in FAR: code[o:o + 4] = a.labels[lab].to_bytes(4, 'big')
    code = bytes(code)
    hs = Asm(SNAP); hs.ldi32(a.labels['S'], 'r12'); hs.jmp('r12')
    hz = Asm(ZOOM); hz.ldi32(a.labels['Z'], 'r12'); hz.jmp('r12')
    ha = Asm(AFP); ha.ldi32(a.labels['A'], 'r12'); ha.jmp('r12')
    return code, [(SNAP, SNAP_ORIG, hs.finish()), (ZOOM, ZOOM_ORIG, hz.finish()), (AFP, AFP_ORIG, ha.finish())], a.labels
