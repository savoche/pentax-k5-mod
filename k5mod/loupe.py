"""Focus frame in MF in Live View for the K-5 1.16.

* With a Live View AF method that has a movable focus frame, the frame is also shown and
  movable in MF (hold OK, then the 4-way keys), the arrows behave as in AF, and the magnifier opens at the frame.
  The frame keeps its position when the magnifier closes and when switching from AF to MF.

How it works (addresses in the main image at 0x10000000; obj = the Live View object):

* obj+0xF5 holds the focus mode (0 MF, 1 AF.S, 2 AF.C). Several Live View paths allowed the frame only for
  F5 == 1; they are changed to "F5 != 2" so MF behaves like AF.S (FRAME_F5).
* In AF the frame position is confirmed by the contrast-AF task's reply, which also redraws the frame and arrows.
  In MF no reply comes, so the three callers of the move function 0x1035D442 call a wrapper (MOVEW) that runs the
  move and then, for MF or a lens without AF contacts (F5 == 0 or obj+0xF6 != 1), copies the pending rectangle
  (obj+0x304) to the shown one (obj+0xA8 and +0xB8) and redraws the frame and arrows (0x1035D6AC(obj, 1)).
* A few explicit "if MF" branches hid the frame, erased the arrows, centred the magnifier or re-centred / hid the
  frame on a focus-mode change; they are bypassed (MF_BRANCHES).
"""
from .fr import Asm
from .target import A, HX

FRAME_F5 = [    # (address, original, new, what)
    (A(0x1034E47A), 'e20b', '9fa0', 'OK (event 5): MF no longer skips the frame-mode code'),
    (A(0x1035D31A), 'a81cf31a', 'a82cf21a', 'frame-mode toggle 0x1035D302: enable unless F5 == 2'),
    (A(0x10358B5C), 'a81ce204', 'a82ce304', 'zoom apply: start at the frame unless F5 == 2'),
    (A(0x10348A4C), 'a81ce20d', 'a82ce30d', 'LV update: keep frame mode unless F5 == 2'),
    (A(0x1034F17A), 'e226', '9fa0', 'OK path 0x1034F11E: MF no longer skipped'),
    (A(0x1034F188), 'a81ce31e', 'a82ce21e', 'OK path 0x1034F11E: frame unless F5 == 2'),
    (A(0x1035A322), 'a81cf372', 'a82cf272', 'zoomed: area follows the frame unless F5 == 2'),
    (A(0x103496F6), 'a814e20a', 'a824e30a', 'LV message handler: frame mode stays on unless F5 == 2'),
    (A(0x10349AC0), 'a81ce36c', 'a82ce26c', 'LV message handler: state restore unless F5 == 2'),
    (A(0x10349F88), 'a81ce32a', 'a82ce22a', 'LV message handler: rect -> pending unless F5 == 2'),
    (A(0x1034A0D0), 'a81ce336', 'a82ce236', 'LV message handler: rect -> pending unless F5 == 2'),
    (A(0x102AE770), 'e351', 'ef51', 'OK-hold controller: frame-move mode also in MF (bne -> bhi)'),
    (A(0x102AE7EE), 'e312', 'ef12', 'OK-hold controller: frame-move mode also in MF (bne -> bhi)'),
]

MF_BRANCHES = [
    (A(0x1035A2D6), 'e318', 'e018', 'frame visibility 0x1035A22E: no MF hide'),
    (A(0x10358AB4), 'e209', 'e009', 'magnifier position 0x10358AA0: no MF centring'),
    (A(0x10349C66), 'e305', 'e005', 'LV message handler: no MF re-centring of the frame (0x1035DE54)'),
    (A(0x1035D0E8), 'e22a', '9fa0', 'placement 0x1035CF5E: no MF arrow erase'),
    (A(0x1035D104), 'e31f', '9fa0', 'placement 0x1035CF5E: no MF skip of the arrow draw'),
    (A(0x103489A6), 'e20e', 'e00e', 'LV update: no frame hide on AF -> MF (0x1035AA7E)'),
]

MOVE = A(0x1035D442)                                   # frame move: computes pending +0x304, sends it to contrast AF
MOVE_CALLERS = (A(0x1034987A), A(0x1034EDEC), A(0x1034EDFE))  # each "ldi:32 0x1035D442,r12" (then call:D @r12)
DRAW = A(0x1035D6AC)                                   # frame/arrow drawer (obj, 1 = draw)
MOVEW = 0x107D0400                                  # wrapper, in an unused (0xFF) area


def build_movew():
    a = Asm(MOVEW)
    a.push('rp'); a.push('r4'); a.push('r5')
    a.ldi32(MOVE, 'r12'); a.call('r12')
    a.pop('r5'); a.pop('r4')
    a.ldi8(0xF5, 'r13'); a.ldub13('r4', 'r0'); a.cmpi(0, 'r0'); a.b('beq', 'mf')      # MF
    a.ldi8(0xF6, 'r13'); a.ldub13('r4', 'r0'); a.cmpi(1, 'r0'); a.b('beq', 'done')    # AF lens in AF: CAF replies
    a.label('mf')
    a.ldi20(0x310, 'r13'); a.lduh13('r4', 'r0'); a.cmpi(0, 'r0'); a.b('beq', 'done')  # pending w in 1..480
    a.ldi20(481, 'r1'); a.cmp('r1', 'r0'); a.b('bnc', 'done')
    a.ldi20(0x312, 'r13'); a.lduh13('r4', 'r0'); a.cmpi(0, 'r0'); a.b('beq', 'done')  # pending h in 1..480
    a.cmp('r1', 'r0'); a.b('bnc', 'done')
    for k in (0, 4, 8, 12):                                                           # pending -> shown rects
        a.ldi20(0x304 + k, 'r13'); a.ld13('r4', 'r0')
        a.ldi8(0xA8 + k, 'r13'); a.st13('r0', 'r4')
        a.ldi8(0xB8 + k, 'r13'); a.st13('r0', 'r4')
    a.ldi8(1, 'r0'); a.ldi8(0xA8, 'r13'); a.stb13('r0', 'r4'); a.ldi8(0xB8, 'r13'); a.stb13('r0', 'r4')
    a.push('r4'); a.push('r5')                                                        # redraw frame + arrows
    a.ldi8(1, 'r5'); a.ldi32(DRAW, 'r12'); a.call('r12')
    a.pop('r5'); a.pop('r4')
    a.label('done')
    a.pop('rp'); a.ret()
    return a.finish()


def apply(img):
    for a, o, n, _ in FRAME_F5 + MF_BRANCHES:
        img.put(a, HX(o), HX(n))
    code = build_movew()
    img.assert_free(MOVEW, 0x200)
    img.put_free(MOVEW, code)
    for c in MOVE_CALLERS:
        img.put(c, HX('9f8c') + MOVE.to_bytes(4, 'big'), HX('9f8c') + MOVEW.to_bytes(4, 'big'))
