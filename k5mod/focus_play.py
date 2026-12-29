"""focuszoom, part 2: the PLAY zoom opens at the focus point.

In playback (PLAY), zooming in with the rear dial opens at the picture's focus point: the LV AF frame for Live
View shots (MakerNote 0x000E == 0, frame 0x0231), the selected point for viewfinder shots with AF point Select
(0x000E 1..11, positions of focus_review.PT). Auto / spot / pictures without the data: the centre, as stock.
  - The data comes from the JPEG file the camera holds in memory while it shows the picture ([0xC005F628]): the
    patch reads IFD0 -> Exif IFD -> MakerNote ('AOC' 'MM') itself, every offset checked against the APP1 length,
    16-bit reads only. When that buffer has been reused (zoom out to the smallest step and in again), the last
    point found is used again as long as no other picture was loaded (buffer generation).
  - Going to another picture while zoomed: the camera puts back the zoomed area it remembers (SetCentre); the
    patch then shows the new picture's focus point instead - unless you moved the area with the 4-way keys since
    the last fresh zoom-in: then the camera's area is kept (stock "same area" browsing) until you zoom in fresh.
    Changing the magnification is not a move.
Hooks (cave 0x107D2400; record 0xC003C100 'K5PZ', only while [0xC0004F54] < 0x18000):
  SM 0x10597AF2   zoom object set-magnification (Z = 0xC000D818; the zoom entry is the call from 0x10597AE4 with
                  the centre 0,0): the focus point is written to Z+0x3C/+0x40 before the camera's recalculation
                  0x10598F98, which keeps a non-zero centre; clamped to half the window (W*50/mag)
  SC 0x10598464   SetCentre(Z, point) wrapper (browsing while zoomed)
  P1 0x105A2876, P2 0x105A2A3E  stores of the file-buffer pointer (a new picture: buffer generation + 1)
Record: +4 entries, +8 result (1 LV frame, 7 viewfinder point, 8 remembered point, 3 buffer not a JPEG/EXIF,
4 MakerNote or tag missing, 5 no usable point, 6 size/centre), +0xC buffer, +0x10 AF point, +0x14/+0x18 frame,
+0x1C centre set, +0x20 centre after the recalculation, +0x24 magnification, +0x28 W|H, +0x2C MakerNote offset,
+0x30..+0x38 pending point, +0x3C buffer generation, +0x40..+0x48 remembered point, +0x4C re-applied count,
+0x50..+0x64 "moved" bookkeeping. build(diag=True) adds an event ring at 0xC003C180 (diagnostics only).
Tested on a K-5 as tests 26-30 (2026-12-11).
"""
from .fr import Asm, h, r
from .target import A, HX, R, V
from . import focus_review as RZ

HWM, GUARD = R(0xC0004F54), 0x18000          # bump-arena high-water mark: our RAM (0xC003Cxxx) is free while < GUARD


def guard(a, tag):
    """branch to tag unless [HWM] < GUARD. Uses r12, r13."""
    a.ldi32(HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r12'); a.b('bnc', tag)

CAVE = 0x107D2400
REC, MAGIC = R(0xC003C100), 0x4B35505A          # 'K5PZ'
REC_END = 0x68
SM, SM_ORIG = A(0x10597AF2), HX('1781c36d9f8c10598f98')
SM_FN = A(0x10598F98)
ENTRY_RP, ZOBJ = A(0x10597AE4), R(0xC000D818)
SC, SC_ORIG, SC_CONT = A(0x10598464), HX('17818ff08b48c30d0080'), A(0x1059846E)
PEND_AGE = 3000
BUFP = R(0xC005F628)
BUF_LO, BUF_HI = R(0xC0980000), 0xDFFF0000      # pool 1 (image buffers), leave room for the 64 KiB APP1
NOW = R(0x6A01423C)
MAXN = 200                                   # max IFD entries accepted (K-5 MakerNote: 99)

FAR = []
INV = dict(beq='bne', bne='beq', bc='bnc', bnc='bc', blt='bge', bge='blt', ble='bgt', bgt='ble', bhi='bls', bls='bhi')


def BF(a, cond, lab):
    n = f'_f{len(FAR)}'
    a.b(INV[cond], n); a.ldi32(0, 'r12'); FAR.append((len(a.code) - 4, lab)); a.jmp('r12'); a.label(n)


def JF(a, lab):
    a.ldi32(0, 'r12'); FAR.append((len(a.code) - 4, lab)); a.jmp('r12')


def mulu(a, rj, ri): a.emit(h(0xAB00 | r(rj) << 4 | r(ri)))
def mul(a, rj, ri): a.emit(h(0xAF00 | r(rj) << 4 | r(ri)))
def mdh(a, ri): a.emit(h(0xB740 | r(ri)))
def mdl(a, ri): a.emit(h(0xB750 | r(ri)))
def to_mdl(a, ri): a.emit(h(0xB350 | r(ri)))          # mov ri, mdl
def lsr(a, n, ri): a.emit(h((0xB000 if n < 16 else 0xB100) | (n & 15) << 4 | r(ri)))
def sub(a, rj, ri): a.emit(h(0xAC00 | r(rj) << 4 | r(ri)))   # ri -= rj
def lsl16(a, ri): a.lsli(8, ri); a.lsli(8, ri)


def divu(a, rs, rd):
    """mdl / rs -> rd (unsigned, mdl must be loaded)"""
    a.emit(h(0x9750 | r(rs)))                          # div0u rs
    for _ in range(32): a.emit(h(0x9760 | r(rs)))       # div1 rs
    mdl(a, rd)


def build(diag=False):
    FAR.clear()
    a = Asm(CAVE)
    # =========================== SM: set magnification (r4 = Z, r5 = mag) ===========================
    a.label('M')
    a.mov_rs('rp', 'r0')
    a.push('rp')
    for x in ('r8', 'r9', 'r10', 'r11', 'r4', 'r5', 'r6', 'r7'): a.push(x)
    a.mov('r4', 'r8'); a.ldi8(0, 'r11')                                # r11 = record base or 0
    # every magnification change on Z first clears PENDING (an entry that sets a point sets it again)
    a.ldi32(ZOBJ, 'r1'); a.cmp('r1', 'r4'); a.b('bne', 'Mp')
    a.ldi32(HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r12'); a.b('bnc', 'Mp')
    a.ldi32(REC, 'r1'); a.ld('r1', 'r2'); a.ldi32(MAGIC, 'r3'); a.cmp('r3', 'r2'); a.b('bne', 'Mp')
    a.ldi8(0, 'r2'); a.ldi8(0x30, 'r13'); a.st13('r2', 'r1')
    a.label('Mp')
    if diag: CALL(a, 'D_IN')
    a.ldi32(ENTRY_RP, 'r1'); a.cmp('r1', 'r0'); BF(a, 'bne', 'Mdo')
    a.ldi32(ZOBJ, 'r1'); a.cmp('r1', 'r4'); BF(a, 'bne', 'Mdo')
    a.mov('r5', 'r0'); a.emit(h(0x97B0 | r('r0')))                     # extuh
    a.ldi8(100, 'r1'); a.cmp('r1', 'r0'); BF(a, 'bls', 'Mdo')          # mag <= 100
    # record (only while the arena guard allows): init if the magic is missing, entries++
    a.ldi32(HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r12'); a.b('bnc', 'Mg')
    a.ldi32(REC, 'r11')
    a.ld('r11', 'r0'); a.ldi32(MAGIC, 'r1'); a.cmp('r1', 'r0'); a.b('beq', 'Mg')
    a.ldi8(0, 'r0'); a.ldi8(REC_END, 'r13')
    a.label('Mz')
    a.ldi8(4, 'r1'); sub(a, 'r1', 'r13'); a.st13('r0', 'r11'); a.cmpi(0, 'r13'); a.b('bne', 'Mz')
    a.ldi32(MAGIC, 'r1'); a.st('r1', 'r11'); a.ldi8(1, 'r1'); a.ldi8(0x3C, 'r13'); a.st13('r1', 'r11')
    a.ldi32(0xFFFFFFFF, 'r1'); a.ldi8(0x50, 'r13'); a.st13('r1', 'r11'); a.ldi8(0x58, 'r13'); a.st13('r1', 'r11')
    a.label('Mg')
    a.ldi8(4, 'r13'); RLD(a, 'r0'); a.addni(1, 'r0'); RST(a, 'r0')
    a.ldi32(0xFFFFFFFF, 'r0')
    for off in (0x10, 0x14, 0x18, 0x1C, 0x20, 0x2C): a.ldi8(off, 'r13'); RST(a, 'r0')
    a.ldi8(0x24, 'r13'); a.mov('r5', 'r0'); a.emit(h(0x97B0 | r('r0'))); RST(a, 'r0')
    # ---- size and centre ----
    a.ldi8(6, 'r7')
    a.ldi8(4, 'r13'); a.ld13('r8', 'r4'); a.ldi8(8, 'r13'); a.ld13('r8', 'r5')     # r4 = W, r5 = H
    a.mov('r5', 'r0'); lsl16(a, 'r0'); a.addn('r4', 'r0'); a.ldi8(0x28, 'r13'); RST(a, 'r0')
    a.cmpi(0, 'r4'); BF(a, 'beq', 'Res'); a.cmpi(0, 'r5'); BF(a, 'beq', 'Res')
    a.ldi32(0xFFFF, 'r1'); a.cmp('r1', 'r4'); BF(a, 'bhi', 'Res'); a.cmp('r1', 'r5'); BF(a, 'bhi', 'Res')
    a.ldi8(0x3C, 'r13'); a.ld13('r8', 'r0'); a.cmpi(0, 'r0'); BF(a, 'bne', 'Res')
    a.ldi8(0x40, 'r13'); a.ld13('r8', 'r0'); a.cmpi(0, 'r0'); BF(a, 'bne', 'Res')
    # ---- buffer ----
    a.ldi8(3, 'r7')
    a.ldi32(BUFP, 'r12'); a.ld('r12', 'r6')                            # r6 = buf
    a.ldi8(0xC, 'r13'); RST(a, 'r6')
    a.mov('r6', 'r0'); a.ldi8(3, 'r1'); a.and_('r1', 'r0'); a.cmpi(0, 'r0'); BF(a, 'bne', 'Res')
    a.ldi32(BUF_LO, 'r1'); a.cmp('r1', 'r6'); BF(a, 'bc', 'Res')       # buf < LO
    a.ldi32(BUF_HI, 'r1'); a.cmp('r1', 'r6'); BF(a, 'bnc', 'Res')      # buf >= HI
    for off, val in ((0, 0xFFD8), (2, 0xFFE1), (6, 0x4578), (8, 0x6966), (10, 0), (12, 0x4D4D), (14, 0x002A)):
        a.ldi8(off, 'r13'); a.lduh13('r6', 'r0'); a.ldi20(val, 'r1'); a.cmp('r1', 'r0'); BF(a, 'bne', 'Res')
    a.ldi8(4, 'r13'); a.lduh13('r6', 'r10')                            # APP1 length
    a.ldi8(16, 'r1'); a.cmp('r1', 'r10'); BF(a, 'bc', 'Res')           # < 16
    a.ldi8(8, 'r1'); sub(a, 'r1', 'r10')                               # r10 = S = TIFF bytes available
    a.mov('r6', 'r9'); a.ldi8(12, 'r1'); a.addn('r1', 'r9')            # r9 = T
    # ---- IFD0 -> Exif IFD -> MakerNote ----
    a.ldi8(4, 'r7')
    a.ldi8(4, 'r4')
    CALL(a, 'RD32')                                                    # r4 = [T+4] IFD0 offset
    a.ldi20(0x8769, 'r5'); CALL(a, 'FIND'); NEG(a, 'Res')
    a.addni(8, 'r4'); CALL(a, 'RD32')                                  # Exif IFD offset
    a.ldi20(0x927C, 'r5'); CALL(a, 'FIND'); NEG(a, 'Res')
    a.addni(8, 'r4'); CALL(a, 'RD32'); NEG(a, 'Res')                   # MakerNote offset (value offset)
    a.ldi8(0x2C, 'r13'); RST(a, 'r4')
    a.mov('r4', 'r6')                                                  # r6 = mk
    a.mov('r4', 'r0'); a.addni(8, 'r0'); a.cmp('r10', 'r0'); BF(a, 'bhi', 'Res')      # mk + 8 > S
    a.mov('r6', 'r13'); a.lduh13('r9', 'r0'); a.ldi20(0x414F, 'r1'); a.cmp('r1', 'r0'); BF(a, 'bne', 'Res')
    a.mov('r6', 'r13'); a.addni(2, 'r13'); a.lduh13('r9', 'r0'); a.ldi20(0x4300, 'r1'); a.cmp('r1', 'r0'); BF(a, 'bne', 'Res')
    a.mov('r6', 'r13'); a.addni(4, 'r13'); a.lduh13('r9', 'r0'); a.ldi20(0x4D4D, 'r1'); a.cmp('r1', 'r0'); BF(a, 'bne', 'Res')
    a.addni(6, 'r6')                                                   # r6 = MakerNote IFD offset
    a.mov('r6', 'r4'); a.ldi8(0x0E, 'r5'); CALL(a, 'FIND'); NEG(a, 'Res')
    a.mov('r4', 'r13'); a.addni(8, 'r13'); a.lduh13('r9', 'r7')        # r7 = AF point value (temp)
    a.mov('r7', 'r0'); a.ldi8(0x10, 'r13'); RST(a, 'r0')
    a.mov('r7', 'r1')                                                  # r1 = value
    a.ldi8(5, 'r7')
    a.cmpi(0, 'r1'); BF(a, 'beq', 'LV')
    # viewfinder: 1..11
    a.mov('r1', 'r0'); a.ldi8(1, 'r2'); sub(a, 'r2', 'r0'); a.cmpi(11, 'r0'); BF(a, 'bnc', 'Res')
    a.lsli(2, 'r0'); a.ldi32(0, 'r13'); FAR.append((len(a.code) - 4, 'PT'))
    a.lduh13('r0', 'r2'); a.addni(2, 'r0'); a.lduh13('r0', 'r3')       # r2 = fx, r3 = fy (1/4096)
    a.ldi8(4, 'r13'); a.ld13('r8', 'r4'); a.ldi8(8, 'r13'); a.ld13('r8', 'r5')
    mul(a, 'r4', 'r2'); mdl(a, 'r2'); lsr(a, 12, 'r2')
    mul(a, 'r5', 'r3'); mdl(a, 'r3'); lsr(a, 12, 'r3')
    a.ldi8(7, 'r7')
    JF(a, 'Set')
    # LV: frame from 0x0231
    a.label('LV')
    a.mov('r6', 'r4'); a.ldi20(0x0231, 'r5'); CALL(a, 'FIND')
    a.ldi8(4, 'r7'); NEG(a, 'Res')
    a.addni(8, 'r4'); CALL(a, 'RD32'); NEG(a, 'Res')                   # value offset
    a.mov('r4', 'r0'); a.addni(8, 'r0'); a.cmp('r10', 'r0'); BF(a, 'bhi', 'Res')
    a.mov('r4', 'r0'); a.ldi8(1, 'r1'); a.and_('r1', 'r0'); a.cmpi(0, 'r0'); BF(a, 'bne', 'Res')
    a.mov('r4', 'r13'); a.lduh13('r9', 'r2'); a.addni(2, 'r13'); a.lduh13('r9', 'r3')   # x, y
    a.addni(2, 'r13'); a.lduh13('r9', 'r4'); a.addni(2, 'r13'); a.lduh13('r9', 'r5')    # w, h
    a.mov('r3', 'r0'); lsl16(a, 'r0'); a.addn('r2', 'r0'); a.ldi8(0x14, 'r13'); RST(a, 'r0')
    a.mov('r5', 'r0'); lsl16(a, 'r0'); a.addn('r4', 'r0'); a.ldi8(0x18, 'r13'); RST(a, 'r0')
    a.ldi8(5, 'r7')
    a.cmpi(0, 'r4'); BF(a, 'beq', 'Res'); a.cmpi(0, 'r5'); BF(a, 'beq', 'Res')
    a.ldi20(720, 'r1'); a.cmp('r1', 'r4'); BF(a, 'bhi', 'Res'); a.mov('r1', 'r0'); sub(a, 'r4', 'r0'); a.cmp('r0', 'r2'); BF(a, 'bhi', 'Res')
    a.ldi20(480, 'r1'); a.cmp('r1', 'r5'); BF(a, 'bhi', 'Res'); a.mov('r1', 'r0'); sub(a, 'r5', 'r0'); a.cmp('r0', 'r3'); BF(a, 'bhi', 'Res')
    lsr(a, 1, 'r4'); a.addn('r4', 'r2'); lsr(a, 1, 'r5'); a.addn('r5', 'r3')          # tx, ty
    a.ldi8(4, 'r13'); a.ld13('r8', 'r4'); a.ldi8(8, 'r13'); a.ld13('r8', 'r5')
    a.addn('r2', 'r2'); a.addni(1, 'r2'); mul(a, 'r4', 'r2'); mdl(a, 'r2')
    a.ldi32(RZ.INV720, 'r1'); mulu(a, 'r1', 'r2'); mdh(a, 'r2'); lsr(a, 1, 'r2')
    a.addn('r3', 'r3'); a.addni(1, 'r3'); mul(a, 'r5', 'r3'); mdl(a, 'r3')
    a.ldi32(RZ.INV480, 'r1'); mulu(a, 'r1', 'r3'); mdh(a, 'r3'); lsr(a, 1, 'r3')
    a.ldi8(1, 'r7')
    # ---- clamp to half the window and set (r2 = cx, r3 = cy, r4 = W, r5 = H, r7 = result) ----
    a.label('Set')
    # cache the unclamped centre for this buffer generation (only with a record)
    a.ldi32(REC, 'r1'); a.cmp('r1', 'r11'); a.b('bne', 'Set2')
    a.mov('r3', 'r0'); lsl16(a, 'r0'); a.addn('r2', 'r0'); a.ldi8(0x40, 'r13'); a.st13('r0', 'r11')
    a.mov('r5', 'r0'); lsl16(a, 'r0'); a.addn('r4', 'r0'); a.ldi8(0x44, 'r13'); a.st13('r0', 'r11')
    a.ldi8(0x3C, 'r13'); a.ld13('r11', 'r0'); a.ldi8(0x48, 'r13'); a.st13('r0', 'r11')
    a.label('Set2')
    a.ldi8(8, 'r13'); a.ld13('r15', 'r6'); a.emit(h(0x97B0 | r('r6')))    # mag = saved r5 (stack: r7 r6 r5 r4 ...)
    a.mov('r4', 'r0'); a.ldi8(50, 'r1'); mul(a, 'r1', 'r0'); mdl(a, 'r0'); to_mdl(a, 'r0'); divu(a, 'r6', 'r0')   # hx
    a.cmp('r0', 'r2'); a.b('bnc', 'S1'); a.mov('r0', 'r2')
    a.label('S1')
    sub(a, 'r0', 'r4'); a.cmp('r4', 'r2'); a.b('bls', 'S2'); a.mov('r4', 'r2')
    a.label('S2')
    a.mov('r5', 'r0'); a.ldi8(50, 'r1'); mul(a, 'r1', 'r0'); mdl(a, 'r0'); to_mdl(a, 'r0'); divu(a, 'r6', 'r0')   # hy
    a.cmp('r0', 'r3'); a.b('bnc', 'S3'); a.mov('r0', 'r3')
    a.label('S3')
    sub(a, 'r0', 'r5'); a.cmp('r5', 'r3'); a.b('bls', 'S4'); a.mov('r5', 'r3')
    a.label('S4')
    a.cmpi(0, 'r2'); BF(a, 'beq', 'Res'); a.cmpi(0, 'r3'); BF(a, 'beq', 'Res')
    a.ldi8(0x3C, 'r13'); a.st13('r2', 'r8'); a.ldi8(0x40, 'r13'); a.st13('r3', 'r8')
    a.mov('r3', 'r0'); lsl16(a, 'r0'); a.addn('r2', 'r0'); a.ldi8(0x1C, 'r13'); RST(a, 'r0')
    a.ldi8(0x34, 'r13'); RST(a, 'r0')
    a.ldi32(NOW, 'r12'); a.ld('r12', 'r0'); a.ldi8(0x38, 'r13'); RST(a, 'r0')
    a.ldi8(1, 'r0'); a.ldi8(0x30, 'r13'); RST(a, 'r0')
    a.ldi8(8, 'r13'); RST(a, 'r7'); JF(a, 'Mdo')
    a.label('Res')
    # (a) cache: result 3 or 4, record available, cache generation == current generation (non-zero), same W|H
    a.cmpi(3, 'r7'); a.b('beq', 'Ca'); a.cmpi(4, 'r7'); a.b('bne', 'Rw')
    a.label('Ca')
    a.ldi32(REC, 'r1'); a.cmp('r1', 'r11'); a.b('bne', 'Rw')
    a.ldi8(0x48, 'r13'); a.ld13('r11', 'r0'); a.cmpi(0, 'r0'); a.b('beq', 'Rw')
    a.ldi8(0x3C, 'r13'); a.ld13('r11', 'r1'); a.cmp('r1', 'r0'); a.b('bne', 'Rw')
    a.ldi8(4, 'r13'); a.ld13('r8', 'r4'); a.ldi8(8, 'r13'); a.ld13('r8', 'r5')
    a.mov('r5', 'r0'); lsl16(a, 'r0'); a.addn('r4', 'r0'); a.ldi8(0x44, 'r13'); a.ld13('r11', 'r1'); a.cmp('r1', 'r0'); a.b('bne', 'Rw')
    a.ldi8(0x40, 'r13'); a.ld13('r11', 'r2'); a.mov('r2', 'r3'); lsr(a, 16, 'r3'); a.emit(h(0x97B0 | r('r2')))
    a.ldi8(8, 'r7'); a.ldi8(1, 'r0'); a.ldi8(0x50, 'r13')               # r0 = 1: do not store the cache again
    JF(a, 'Set2')
    a.label('Rw')
    a.ldi8(8, 'r13'); RST(a, 'r7')
    # ---- the function itself ----
    a.label('Mdo')
    for x in ('r7', 'r6', 'r5', 'r4'): a.pop(x)
    a.ldi8(0x36, 'r13'); a.sth13('r5', 'r4')
    a.ldi32(SM_FN, 'r12'); a.call('r12')
    # centre after the recalc (only for an entry that got a record: r11 = REC)
    a.ldi32(REC, 'r1'); a.cmp('r1', 'r11'); BF(a, 'bne', 'Mzs')
    a.ldi8(0x3C, 'r13'); a.ld13('r8', 'r0'); a.ldi8(0x40, 'r13'); a.ld13('r8', 'r1')
    lsl16(a, 'r1'); a.emit(h(0x97B0 | r('r0'))); a.addn('r0', 'r1'); a.ldi8(0x20, 'r13'); a.st13('r1', 'r11')
    # assume a fresh zoom: SAVE = (REF, MOVED); REF = centre; MOVED = 0; F = 0
    a.ldi8(0x58, 'r13'); a.ld13('r11', 'r0'); a.ldi8(0x50, 'r13'); a.st13('r0', 'r11')
    a.ldi8(0x60, 'r13'); a.ld13('r11', 'r0'); a.ldi8(0x64, 'r13'); a.st13('r0', 'r11')
    a.ldi8(0x58, 'r13'); a.st13('r1', 'r11')
    a.ldi8(0, 'r0'); a.ldi8(0x60, 'r13'); a.st13('r0', 'r11'); a.ldi8(0x5C, 'r13'); a.st13('r0', 'r11')
    JF(a, 'Mx')
    a.label('Mzs')                                                     # not an entry: zoom step on Z -> REF = centre
    a.ldi32(ZOBJ, 'r1'); a.cmp('r1', 'r8'); BF(a, 'bne', 'Mx')
    a.push('r4')
    rec_ok(a, 'Mzx')
    a.ldi8(0x3C, 'r13'); a.ld13('r8', 'r0'); a.ldi8(0x40, 'r13'); a.ld13('r8', 'r2')
    lsl16(a, 'r2'); a.emit(h(0x97B0 | r('r0'))); a.addn('r0', 'r2'); a.ldi8(0x58, 'r13'); a.st13('r2', 'r1')
    a.label('Mzx')
    a.pop('r4')
    a.label('Mx')
    if diag: CALL(a, 'D_OUT')
    for x in ('r11', 'r10', 'r9', 'r8'): a.pop(x)
    a.pop('rp'); a.ret()
    # =========================== subroutines (T = r9, S = r10) ===========================
    # RD32: r4 = offset (even, offset + 4 <= S) -> r4 = u32 big-endian at T+offset; else r4 = 0xFFFFFFFF
    a.label('RD32')
    a.mov('r4', 'r0'); a.ldi8(1, 'r1'); a.and_('r1', 'r0'); a.cmpi(0, 'r0'); a.b('bne', 'Rf')
    a.mov('r4', 'r0'); a.addni(4, 'r0'); a.cmp('r10', 'r0'); a.b('bhi', 'Rf'); a.cmp('r4', 'r0'); a.b('bc', 'Rf')   # overflow
    a.mov('r4', 'r13'); a.lduh13('r9', 'r0'); a.addni(2, 'r13'); a.lduh13('r9', 'r1')
    lsl16(a, 'r0'); a.addn('r1', 'r0'); a.mov('r0', 'r4'); a.ret()
    a.label('Rf')
    a.ldi32(0xFFFFFFFF, 'r4'); a.ret()
    # FIND: r4 = IFD offset, r5 = tag -> r4 = entry offset, else 0xFFFFFFFF. Uses r0-r3, r13.
    a.label('FIND')
    a.mov('r4', 'r0'); a.ldi8(1, 'r1'); a.and_('r1', 'r0'); a.cmpi(0, 'r0'); a.b('bne', 'Ff')
    a.mov('r4', 'r2'); a.addni(2, 'r2'); a.cmp('r10', 'r2'); a.b('bhi', 'Ff'); a.cmp('r4', 'r2'); a.b('bc', 'Ff')   # r2 = first entry
    a.mov('r4', 'r13'); a.lduh13('r9', 'r3')                           # n
    a.ldi8(MAXN, 'r1'); a.cmp('r1', 'r3'); a.b('bhi', 'Ff')
    a.mov('r3', 'r0'); a.lsli(3, 'r0'); a.lsli(2, 'r3'); a.addn('r0', 'r3'); a.addn('r2', 'r3')   # r3 = end
    a.cmp('r10', 'r3'); a.b('bhi', 'Ff')
    a.label('Fl')
    a.cmp('r3', 'r2'); a.b('bc', 'Fn'); a.b('bra', 'Ff')               # r2 >= end -> not found
    a.label('Fn')
    a.mov('r2', 'r13'); a.lduh13('r9', 'r0'); a.cmp('r5', 'r0'); a.b('beq', 'Fy')
    a.addni(12, 'r2'); a.b('bra', 'Fl')
    a.label('Fy')
    a.mov('r2', 'r4'); a.ret()
    a.label('Ff')
    a.ldi32(0xFFFFFFFF, 'r4'); a.ret()
    if diag: diag_code(a)
    prod_code(a, diag)
    a.label('PT')
    a.emit(RZ.pt_table())
    code = bytearray(a.finish())
    for o, lab in FAR: code[o:o + 4] = a.labels[lab].to_bytes(4, 'big')
    hm = Asm(SM); hm.ldi32(a.labels['M'], 'r12'); hm.jmp('r12'); hm.nop()
    hooks = [(SM, SM_ORIG, hm.finish())]
    for site, orig, lab in ((P1, P1_ORIG, 'P1'), (P2, P2_ORIG, 'P2')):
        hp = Asm(site); hp.ldi32(a.labels[lab], 'r12'); hp.jmp('r12'); hooks.append((site, orig, hp.finish()))
    hs = Asm(SC); hs.ldi32(a.labels['SC'], 'r12'); hs.jmp('r12'); hs.nop(); hooks.append((SC, SC_ORIG, hs.finish()))
    return bytes(code), hooks, a.labels


# ------------------------------------------------------------------------------------------------ diag 23
# Ring of events at DL (only while the arena guard allows): every 0x10597AF2 call on Z = 0xC000D818 (type 1) and
# every store of the file-buffer pointer singleton+0x3A8 at 0x105A287C (type 2) / 0x105A2A44 (type 3).
# Entry (8 words): type, caller, ms, (1) old mag << 16 | new mag / (2,3) new pointer, (1) centre before x|y<<16 /
# (2,3) checksum of the new buffer, (1) centre after / (2,3) 0, [0xC005F628], checksum of that buffer.
# Checksum = XOR of the first 0x400 bytes (256 words) when the pointer is a plausible pool-1 buffer, else 0xFFFFFFFF.
DL, DMAG, DN, DSZ = R(0xC003C180), 0x4B35504C, 32, 0x20        # 'K5PL' ; +4 count, +8..+0x14 scratch, ring at +0x20
DRING = 0x20
DEND = DRING + DN * DSZ
P1, P1_ORIG, P1_CONT = A(0x105A2876), HX(V('202c9b0d03a8108c', '202c9b0d03ac108c')), A(0x105A287E)      # ld @(r14,8),r12; ldi:20 0x3a8,r13; st r12,@(r13,r8)
P2, P2_ORIG, P2_CONT = A(0x105A2A3E), HX(V('20209b0d03a81080', '20209b0d03ac1080')), A(0x105A2A46)      # ld @(r14,8),r0;  ...;           st r0,@(r13,r8)


def diag_code(a):
    # CK: r4 = pointer -> r4 = checksum or 0xFFFFFFFF. Uses r0, r1, r13.
    a.label('CK')
    a.mov('r4', 'r0'); a.ldi8(3, 'r1'); a.and_('r1', 'r0'); a.cmpi(0, 'r0'); a.b('bne', 'CKf')
    a.ldi32(BUF_LO, 'r1'); a.cmp('r1', 'r4'); a.b('bc', 'CKf')
    a.ldi32(BUF_HI, 'r1'); a.cmp('r1', 'r4'); a.b('bnc', 'CKf')
    a.ldi8(0, 'r0'); a.ldi20(0x400, 'r13')
    a.label('CKl')
    a.ldi8(4, 'r1'); sub(a, 'r1', 'r13'); a.ld13('r4', 'r1'); a.emit(h(0x9A00 | r('r1') << 4 | r('r0')))   # eor
    a.cmpi(0, 'r13'); a.b('bne', 'CKl')
    a.mov('r0', 'r4'); a.ret()
    a.label('CKf')
    a.ldi32(0xFFFFFFFF, 'r4'); a.ret()
    # DS: r3 = new ring slot (guard + init), or 0. Uses r0, r1, r2, r12, r13.
    a.label('DS')
    a.ldi8(0, 'r3')
    a.ldi32(HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r12'); a.b('bnc', 'DSx')
    a.ldi32(DL, 'r2'); a.ld('r2', 'r0'); a.ldi32(DMAG, 'r1'); a.cmp('r1', 'r0'); a.b('beq', 'DSi')
    a.ldi8(0, 'r0'); a.ldi20(DEND, 'r13')
    a.label('DSz')
    a.ldi8(4, 'r1'); sub(a, 'r1', 'r13'); a.st13('r0', 'r2'); a.cmpi(0, 'r13'); a.b('bne', 'DSz')
    a.ldi32(DMAG, 'r1'); a.st('r1', 'r2')
    a.label('DSi')
    a.ldi8(4, 'r13'); a.ld13('r2', 'r0'); a.mov('r0', 'r1'); a.addni(1, 'r1'); a.st13('r1', 'r2')
    a.ldi8(DN - 1, 'r1'); a.and_('r1', 'r0'); a.lsli(5, 'r0'); a.ldi8(DRING, 'r3'); a.addn('r0', 'r3'); a.addn('r2', 'r3')
    a.label('DSx')
    a.ret()
    # D_IN: (r8 = Z) remember centre, old mag and caller in the scratch words. Uses r0, r1, r13.
    a.label('D_IN')
    a.ldi32(ZOBJ, 'r1'); a.cmp('r1', 'r8'); a.b('bne', 'DIx')
    a.ldi32(HWM, 'r1'); a.ld('r1', 'r1'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r1'); a.b('bnc', 'DIx')
    a.ldi32(DL, 'r1')
    a.ldi8(0x3C, 'r13'); a.ld13('r8', 'r0'); a.ldi8(8, 'r13'); a.st13('r0', 'r1')
    a.ldi8(0x40, 'r13'); a.ld13('r8', 'r0'); a.ldi8(0xC, 'r13'); a.st13('r0', 'r1')
    a.ldi8(0x36, 'r13'); a.lduh13('r8', 'r0'); a.ldi8(0x10, 'r13'); a.st13('r0', 'r1')
    a.ldi8(32, 'r13'); a.ld13('r15', 'r0'); a.ldi8(0x14, 'r13'); a.st13('r0', 'r1')      # caller rp (pushed first)
    a.label('DIx')
    a.ret()
    # D_OUT: (r8 = Z) write a type-1 entry; keeps r4 (return value). Uses r0-r3, r12, r13.
    a.label('D_OUT')
    a.ldi32(ZOBJ, 'r1'); a.cmp('r1', 'r8'); a.b('bne', 'DOx2')
    a.push('rp'); a.push('r4')
    CALL(a, 'DS'); a.cmpi(0, 'r3'); a.b('beq', 'DOx')
    a.ldi8(1, 'r0'); a.st('r0', 'r3')
    a.ldi8(0x14, 'r13'); a.ld13('r2', 'r0'); a.ldi8(4, 'r13'); a.st13('r0', 'r3')
    a.ldi32(NOW, 'r12'); a.ld('r12', 'r0'); a.ldi8(8, 'r13'); a.st13('r0', 'r3')
    a.ldi8(0x10, 'r13'); a.ld13('r2', 'r0'); lsl16(a, 'r0'); a.ldi8(0x36, 'r13'); a.lduh13('r8', 'r1'); a.addn('r1', 'r0')
    a.ldi8(0xC, 'r13'); a.st13('r0', 'r3')
    a.ldi8(0xC, 'r13'); a.ld13('r2', 'r0'); lsl16(a, 'r0'); a.ldi8(8, 'r13'); a.ld13('r2', 'r1')
    a.emit(h(0x97B0 | r('r1'))); a.addn('r1', 'r0'); a.ldi8(0x10, 'r13'); a.st13('r0', 'r3')
    a.ldi8(0x40, 'r13'); a.ld13('r8', 'r0'); lsl16(a, 'r0'); a.ldi8(0x3C, 'r13'); a.ld13('r8', 'r1')
    a.emit(h(0x97B0 | r('r1'))); a.addn('r1', 'r0'); a.ldi8(0x14, 'r13'); a.st13('r0', 'r3')
    a.ldi32(BUFP, 'r12'); a.ld('r12', 'r4'); a.ldi8(0x18, 'r13'); a.st13('r4', 'r3')
    a.push('r3'); CALL(a, 'CK'); a.pop('r3'); a.ldi8(0x1C, 'r13'); a.st13('r4', 'r3')
    a.label('DOx')
    a.pop('r4'); a.pop('rp')
    a.label('DOx2')
    a.ret()


def rec_ok(a, fail):
    """r1 = REC when the arena guard allows; (re)initialise (gen = 1) when the magic is missing. Uses r0-r2, r12, r13."""
    a.ldi32(HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r12'); BF(a, 'bnc', fail)
    a.ldi32(REC, 'r1'); a.ld('r1', 'r0'); a.ldi32(MAGIC, 'r2'); a.cmp('r2', 'r0'); n = f'_ri{len(a.code)}'; a.b('beq', n)
    a.ldi8(0, 'r0'); a.ldi8(REC_END, 'r13')
    z = f'_rz{len(a.code)}'; a.label(z)
    a.ldi8(4, 'r2'); sub(a, 'r2', 'r13'); a.st13('r0', 'r1'); a.cmpi(0, 'r13'); a.b('bne', z)
    a.ldi32(MAGIC, 'r2'); a.st('r2', 'r1'); a.ldi8(1, 'r2'); a.ldi8(0x3C, 'r13'); a.st13('r2', 'r1')
    a.ldi32(0xFFFFFFFF, 'r2'); a.ldi8(0x50, 'r13'); a.st13('r2', 'r1'); a.ldi8(0x58, 'r13'); a.st13('r2', 'r1')
    a.label(n)


def prod_code(a, diag):
    # ---------- P1 / P2: buffer pointer stores -> generation++ (and diag ring entry) ----------
    for lab, orig, cont, vreg, typ in (('P1', P1_ORIG, P1_CONT, 'r12', 2), ('P2', P2_ORIG, P2_CONT, 'r0', 3)):
        a.label(lab)
        a.emit(orig)                                                   # ld; ldi:20 0x3a8,r13; st value,@(r13,r8)
        for x in ('r0', 'r1', 'r2', 'r3', 'r4', 'r12', 'rp'): a.push(x)
        rec_ok(a, lab + 'g')
        a.ldi8(0x3C, 'r13'); a.ld13('r1', 'r0'); a.addni(1, 'r0'); a.st13('r0', 'r1')
        a.label(lab + 'g')
        if diag:
            CALL(a, 'DS'); a.cmpi(0, 'r3'); BF(a, 'beq', lab + 'x')
            a.ldi8(typ, 'r0'); a.st('r0', 'r3')
            a.ldi8(0, 'r13'); a.ld13('r15', 'r0'); a.ldi8(4, 'r13'); a.st13('r0', 'r3')
            a.ldi32(NOW, 'r12'); a.ld('r12', 'r0'); a.ldi8(8, 'r13'); a.st13('r0', 'r3')
            a.ldi8(8, 'r13'); a.ld13('r14', 'r4'); a.ldi8(0xC, 'r13'); a.st13('r4', 'r3')     # new pointer = [r14+8]
            a.push('r3'); CALL(a, 'CK'); a.pop('r3'); a.ldi8(0x10, 'r13'); a.st13('r4', 'r3')
            a.ldi8(0, 'r0'); a.ldi8(0x14, 'r13'); a.st13('r0', 'r3')
            a.ldi32(BUFP, 'r12'); a.ld('r12', 'r4'); a.ldi8(0x18, 'r13'); a.st13('r4', 'r3')
            a.push('r3'); CALL(a, 'CK'); a.pop('r3'); a.ldi8(0x1C, 'r13'); a.st13('r4', 'r3')
        a.label(lab + 'x')
        for x in ('rp', 'r12', 'r4', 'r3', 'r2', 'r1', 'r0'): a.pop(x)
        if vreg == 'r12':                                              # P1: value stays in r12; cont reloads r13
            a.ldi32(cont, 'r13'); a.jmp('r13')
        else:                                                          # P2: r13 as after the stock store; cont reloads r12
            a.ldi20(V(0x3A8, 0x3AC), 'r13'); a.ldi32(cont, 'r12'); a.jmp('r12')
    # ---------- SC: SetCentre(Z r4, point r5) wrapper ----------
    a.label('SC')
    a.push('rp'); a.push('r4')
    if diag:
        a.ldi32(HWM, 'r1'); a.ld('r1', 'r1'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r1'); a.b('bnc', 'SCg')
        a.ldi32(DL, 'r1'); a.ldi8(0x3C, 'r13'); a.ld13('r4', 'r0'); a.ldi8(0x40, 'r13'); a.ld13('r4', 'r2')
        lsl16(a, 'r2'); a.emit(h(0x97B0 | r('r0'))); a.addn('r0', 'r2'); a.ldi8(0x18, 'r13'); a.st13('r2', 'r1')   # DL+0x18 = centre before
        a.label('SCg')
    CALL(a, 'SCB')                                                     # the stock function (returns here)
    a.pop('r1'); a.push('r4')                                          # r1 = Z; keep the return r4
    a.ldi32(ZOBJ, 'r0'); a.cmp('r0', 'r1'); BF(a, 'bne', 'SCx')
    a.push('r1')                                                       # [sp] = Z (non-diag) / [sp+4] = Z (diag)
    if diag:
        CALL(a, 'DS'); a.cmpi(0, 'r3'); a.b('beq', 'SCd')
        a.ldi8(4, 'r0'); a.st('r0', 'r3')
        a.ldi8(8, 'r13'); a.ld13('r15', 'r0'); a.ldi8(4, 'r13'); a.st13('r0', 'r3')     # caller rp ([sp+8])
        a.ldi32(NOW, 'r12'); a.ld('r12', 'r0'); a.ldi8(8, 'r13'); a.st13('r0', 'r3')
        a.ldi8(0x18, 'r13'); a.ld13('r2', 'r0'); a.ldi8(0x10, 'r13'); a.st13('r0', 'r3')   # centre before (r2 = DL)
        a.ldi8(0, 'r13'); a.ld13('r15', 'r1')
        a.ldi8(0x3C, 'r13'); a.ld13('r1', 'r0'); a.ldi8(0x40, 'r13'); a.ld13('r1', 'r2')
        lsl16(a, 'r2'); a.emit(h(0x97B0 | r('r0'))); a.addn('r0', 'r2'); a.ldi8(0x14, 'r13'); a.st13('r2', 'r3')  # after SetCentre
        a.ldi8(0, 'r0'); a.ldi8(0xC, 'r13'); a.st13('r0', 'r3')
        a.ldi32(BUFP, 'r12'); a.ld('r12', 'r0'); a.ldi8(0x18, 'r13'); a.st13('r0', 'r3')
        a.ldi8(0, 'r0'); a.ldi8(0x1C, 'r13'); a.st13('r0', 'r3')
        a.label('SCd')
        a.push('r3')                                                   # ring slot or 0
    # browse bookkeeping (r1 = REC)
    rec_ok(a, 'SCn')
    # F == 0: this SetCentre belongs to the entry just made (a browse) -> (REF, MOVED) = SAVE
    a.ldi8(0x5C, 'r13'); a.ld13('r1', 'r0'); a.cmpi(0, 'r0'); a.b('bne', 'SCf')
    a.ldi8(0x50, 'r13'); a.ld13('r1', 'r0'); a.ldi8(0x58, 'r13'); a.st13('r0', 'r1')
    a.ldi8(0x64, 'r13'); a.ld13('r1', 'r0'); a.ldi8(0x60, 'r13'); a.st13('r0', 'r1')
    a.label('SCf')
    a.ldi8(1, 'r0'); a.ldi8(0x5C, 'r13'); a.st13('r0', 'r1')            # F = 1
    a.ldi8(4 if diag else 0, 'r13'); a.ld13('r15', 'r2')               # r2 = Z
    a.ldi8(0x3C, 'r13'); a.ld13('r2', 'r3'); a.emit(h(0x97B0 | r('r3')))
    a.ldi8(0x40, 'r13'); a.ld13('r2', 'r0'); lsl16(a, 'r0'); a.addn('r0', 'r3')          # r3 = R
    a.ldi8(0x58, 'r13'); a.ld13('r1', 'r0')                            # REF
    a.st13('r3', 'r1')                                                 # REF = R (r13 still 0x58)
    # match(R, REF): |dx| <= 2 and |dy| <= 2 (16-bit fields)
    a.mov('r3', 'r12'); a.emit(h(0x97B0 | r('r12'))); a.push('r0'); a.emit(h(0x97B0 | r('r0')))
    sub(a, 'r0', 'r12'); a.addni(2, 'r12'); a.cmpi(4, 'r12'); a.pop('r0'); BF(a, 'bhi', 'SCmv')
    a.mov('r3', 'r12'); lsr(a, 16, 'r12'); lsr(a, 16, 'r0')
    sub(a, 'r0', 'r12'); a.addni(2, 'r12'); a.cmpi(4, 'r12'); BF(a, 'bhi', 'SCmv')
    JF(a, 'SCpe')
    a.label('SCmv')
    a.ldi8(1, 'r0'); a.ldi8(0x60, 'r13'); a.st13('r0', 'r1')            # MOVED = 1
    a.label('SCpe')
    # pending focus point?
    a.ldi8(0x30, 'r13'); a.ld13('r1', 'r0'); a.cmpi(1, 'r0'); BF(a, 'bne', 'SCn')
    a.ldi32(NOW, 'r12'); a.ld('r12', 'r0'); a.ldi8(0x38, 'r13'); a.ld13('r1', 'r3'); sub(a, 'r3', 'r0')
    a.ldi20(PEND_AGE, 'r3'); a.cmp('r3', 'r0'); BF(a, 'bnc', 'SCn')
    a.ldi8(0, 'r0'); a.ldi8(0x30, 'r13'); a.st13('r0', 'r1')
    a.ldi8(0x60, 'r13'); a.ld13('r1', 'r0'); a.cmpi(0, 'r0'); BF(a, 'bne', 'SCm')
    a.ldi8(0x4C, 'r13'); a.ld13('r1', 'r0'); a.addni(1, 'r0'); a.st13('r0', 'r1')
    a.ldi8(0x34, 'r13'); a.ld13('r1', 'r0')                            # x | y << 16
    a.mov('r0', 'r3'); lsr(a, 16, 'r3'); a.emit(h(0x97B0 | r('r0')))
    a.ldi8(0x3C, 'r13'); a.st13('r0', 'r2'); a.ldi8(0x40, 'r13'); a.st13('r3', 'r2')
    if diag:
        a.ldi8(0, 'r13'); a.ld13('r15', 'r3'); a.cmpi(0, 'r3'); a.b('beq', 'SCn')
        a.ldi8(1, 'r0'); a.ldi8(0xC, 'r13'); a.st13('r0', 'r3')       # applied
    JF(a, 'SCn')
    a.label('SCm')                                                     # moved by the user: keep the camera's position
    a.ldi8(0x54, 'r13'); a.ld13('r1', 'r0'); a.addni(1, 'r0'); a.st13('r0', 'r1')
    if diag:
        a.ldi8(0, 'r13'); a.ld13('r15', 'r3'); a.cmpi(0, 'r3'); a.b('beq', 'SCn')
        a.ldi8(2, 'r0'); a.ldi8(0xC, 'r13'); a.st13('r0', 'r3')       # kept (moved)
    a.label('SCn')
    if diag: a.pop('r3')
    a.pop('r1')
    a.label('SCx')
    a.pop('r4'); a.pop('rp'); a.ret()
    a.label('SCB')
    a.emit(SC_ORIG); a.ldi32(SC_CONT, 'r12'); a.jmp('r12')


# record stores go through r11 (REC, or 0 when the arena guard is set -> skipped)


def RST(a, reg):
    """st reg -> [r11 + r13] when r11 == REC (r13 = offset). Clobbers r12."""
    n = f'_rs{len(FAR)}_{id(a) & 0xFFFF}_{len(a.code)}'
    a.ldi32(REC, 'r12'); a.cmp('r12', 'r11'); a.b('bne', n); a.st13(reg, 'r11'); a.label(n)


def RLD(a, reg):
    """reg = [r11 + r13] when r11 == REC, else 0."""
    n = f'_rl{len(a.code)}'; m = f'_rm{len(a.code)}'
    a.ldi32(REC, 'r12'); a.cmp('r12', 'r11'); a.b('beq', n); a.ldi8(0, reg); a.b('bra', m)
    a.label(n); a.ld13('r11', reg); a.label(m)


def CALL(a, lab):
    a.ldi32(0, 'r12'); FAR.append((len(a.code) - 4, lab)); a.call('r12')


def NEG(a, lab):
    """far branch to lab when r4 == 0xFFFFFFFF"""
    a.ldi32(0xFFFFFFFF, 'r0'); a.cmp('r0', 'r4'); BF(a, 'beq', lab)
