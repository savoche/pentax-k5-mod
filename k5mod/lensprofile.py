"""lensprofile: manual-lens profiles for lenses without contacts (S/M lenses), on a K-5 1.16.

What it does (needs lvfocal):
  - In Av and M with a lens without contacts, the rear dial sets the aperture you are using, in the camera's own
    1/2- or 1/3-stop steps (EV Steps setting). The value is shown where the camera shows the F-number (status
    screen and Live View) and written to the EXIF FNumber of the pictures.
  - The bin (delete) button toggles "choose a profile"; the rear dial then steps through your lens list ("none"
    first). A profile limits the aperture to the lens's maximum (the exact value is the first step), sets the Shake
    Reduction focal length to the nearest value the camera offers, and its name goes into the EXIF LensModel tag.
    The name shows in Live View while choosing and for 3 s after a change (lvfocal), then the focal length again.
  - The chosen profile is kept over power-off (global setting 0x11D, unused by the firmware).
  - The rear dial is left alone while +/- is held (EV compensation).
It does not control the exposure: the camera meters stop-down as before; the aperture value is information only.
Tested on a K-5 as tests 20b-23 (2026-12-10/11).

Hooks (lensprofile code 0x107D0A00.., profile table PROF_TAB, EXIF code 0x107D1800..; RAM state 0xC003CC80 'K5A2'
in the bump-arena tail, used only while the arena high-water mark 0xC0004F54 < 0x18000):
  F  screen event forwarder 0x1022FC6C (rear dial / bin button on the LV, status and info screens)
  G  F x10 getter 0x104F2406 (the camera's displayed F-number) - manual lens: the chosen aperture
  S  status screen "no aperture" branch 0x1027F39E;  L  LV "no aperture" branch 0x103534E8
  E  EXIF FNumber 0x10580C84;  D  EXIF value dispatcher 0x1058087E (LensModel 0xA434)
  AP the 7 EXIF IFD builders append a 26-byte LensModel field after 0xA40C (hidden tag 0xA4FF when unused)
Profile table: u32 count, then 32-byte entries: name[26] (NUL-terminated, <= 24 chars), +0x1A SR focal index,
+0x1B 0, +0x1C focal mm (u16), +0x1E max aperture x10 (u16).

Lens list (text, one lens per line; the web builder has the same parser in JavaScript):
    Name with the focal length, max aperture[, kind]
    Super Takumar 50mm f/1.4, 1.4, M
  - blank lines and lines starting with # are ignored; spaces/tabs around the fields are ignored;
  - the name: printable ASCII; it must contain the focal length as "50mm", "50 mm", "28-80mm" (first number)
    or "50 f/"; names longer than 24 characters are shortened (words without digits are dropped from the end,
    "Carl Zeiss" becomes "CZ"), otherwise cut;
  - max aperture: 1.0 to 32 with at most one decimal (1.4, 2, 5.6);
  - kind (optional): S or M (lens without contacts); A (contacts, aperture ring "A") lines are skipped;
  - at most 50 lenses.
"""
import re

from .fr import Asm, h, r
from .target import A, HX, R
from . import lvfocal

STATE, MAGIC, HWM, GUARD = R(0xC003CC80), 0x4B354132, R(0xC0004F54), 0x18000   # 'K5A2'
PROF_TAB = 0x107D1100
NAME_MAX = 24
MAX_LENSES = 50
FOCALS = [8, 10, 12, 15, 18, 20, 24, 28, 30, 35, 40, 45, 50, 55, 65, 70, 75, 85, 100, 120, 135, 150, 180, 200,
          250, 300, 350, 400, 450, 500, 550, 600, 700, 800]          # SR focal lengths (setting 0x94, table 0x10771524)


class LensListError(ValueError):
    pass


def shorten(name):
    n = name.replace('Carl Zeiss ', 'CZ ')
    t = [w for w in n.split(' ') if w]
    while len(' '.join(t)) > NAME_MAX:
        cand = [i for i in range(len(t) - 1, 0, -1) if not any(c.isdigit() for c in t[i])]
        if not cand:
            break
        del t[cand[0]]
    n = ' '.join(t)
    return n if len(n) <= NAME_MAX else n[:NAME_MAX].rstrip(' ')


_WS = ' \t\r'
_FOC1 = re.compile(r'([0-9]+)(?:-[0-9]+)? *mm')
_FOC2 = re.compile(r'([0-9]+) +f/')
_AP = re.compile(r'^([0-9]+)(?:\.([0-9]))?$')


def parse(text):
    """Lens list text -> list of dict(name, mm, f10, sr). Raises LensListError (with the line number)."""
    out = []
    for no, ln in enumerate(text.split('\n'), 1):
        ln = ln.strip(_WS)
        if not ln or ln.startswith('#'):
            continue
        parts = ln.rsplit(',', 2)
        if len(parts) < 2:
            raise LensListError(f'line {no}: expected "name, max aperture[, kind]"')
        if len(parts) == 3:
            name, fa, kind = (p.strip(_WS) for p in parts)
            kind = kind.upper()
            if kind == 'A':
                continue
            if kind not in ('S', 'M'):
                raise LensListError(f'line {no}: kind must be S, M or A')
        else:
            name, fa = (p.strip(_WS) for p in parts)
        if not name or any(not (0x20 <= ord(c) <= 0x7E) for c in name):
            raise LensListError(f'line {no}: the name must be printable ASCII')
        m = _AP.match(fa)
        if not m:
            raise LensListError(f'line {no}: max aperture like 1.4, 2 or 5.6')
        f10 = int(m.group(1)) * 10 + int(m.group(2) or 0)
        if not 10 <= f10 <= 320:
            raise LensListError(f'line {no}: max aperture between 1.0 and 32')
        m = _FOC1.search(name) or _FOC2.search(name)
        if not m:
            raise LensListError(f'line {no}: no focal length in the name (like "50mm")')
        mm = int(m.group(1))
        if not 1 <= mm <= 2000:
            raise LensListError(f'line {no}: focal length 1 to 2000 mm')
        sr = min(range(len(FOCALS)), key=lambda i: (abs(FOCALS[i] - mm), FOCALS[i]))
        out.append(dict(name=shorten(name), mm=mm, f10=f10, sr=sr))
        if len(out) > MAX_LENSES:
            raise LensListError(f'more than {MAX_LENSES} lenses')
    return out


def table(profs):
    b = bytearray(len(profs).to_bytes(4, 'big'))
    for p in profs:
        nm = p['name'].encode('ascii')
        assert len(nm) <= NAME_MAX
        e = nm + b'\0' * (26 - len(nm)) + bytes([p['sr'], 0]) + p['mm'].to_bytes(2, 'big') + p['f10'].to_bytes(2, 'big')
        assert len(e) == 32
        b += e
    return bytes(b)


FWD, FWD_ORIG, FWD_BACK = A(0x1022FC6C), HX('17818fe08b488b59'), A(0x1022FC74)
FGET, FGET_ORIG, FGET_BACK = A(0x104F2406), HX('17810f098ff08b48'), A(0x104F240E)
LENSTYPE, MODEGET, SETSET, GETSET, MAGNIFIED = A(0x104F1B44), A(0x104F1CDE), A(0x104F7F28), A(0x104F7F3C), A(0x1034ABD0)
STAT_SITE, STAT_ORIG, STAT_NEW = A(0x1027F39E), HX('c005'), HX('9fa0')
LV_SITE, LV_ORIG, LV_YES, LV_NO = A(0x103534E8), HX('7ff0028ca80ce277'), A(0x103534F0), A(0x103535DE)
VT_LV, VT_STATUS, VT_INFO = A(0x1072BFC4), A(0x10708E20), A(0x10711130)
REDRAW_SLOT = 0x1A0
EV_TOGGLE, EV_FR, EV_FL, EV_RR, EV_RL = 0x10, 0x2D, 0x2E, 0x2F, 0x30
NOW = R(0x6A01423C)
SWCTOR, SWCOPY, SWGET, SWDTOR, SW_PM = A(0x10492B90), A(0x10490E9A), A(0x10492C28), A(0x10492BF4), 0x17
SET_EVSTEP, SET_PROF, SET_SRFOCAL = 0xC9, 0x11D, 0x94
HALF = [10, 12, 14, 17, 20, 24, 28, 35, 40, 45, 56, 67, 80, 95, 110, 130, 160, 190, 220, 270, 320]
THIRD = [10, 11, 13, 14, 16, 18, 20, 22, 25, 28, 32, 35, 40, 45, 50, 56, 63, 71, 80, 90, 100, 110, 130, 140, 160,
         180, 200, 220, 250, 290, 320]
START = 28
CAVE = 0x107D0A00
FAR = []
INV = dict(beq='bne', bne='beq', bc='bnc', bnc='bc', blt='bge', bge='blt', ble='bgt', bgt='ble')
def B(a, cond, lab):
    if cond == 'bra':
        a.ldi32(0, 'r12'); FAR.append((len(a.code) - 4, lab)); a.jmp('r12'); return
    n = f'_far{len(FAR)}'
    a.b(INV[cond], n); a.ldi32(0, 'r12'); FAR.append((len(a.code) - 4, lab)); a.jmp('r12'); a.label(n)
CALLS = []
def CALL(a, lab):         # call a local subroutine (address fixed up later); uses r12
    a.ldi32(0, 'r12'); CALLS.append((len(a.code) - 4, lab)); a.call('r12')

def state(a, tag):
    """r3 = state pointer (initialised on first use) or 0 when the guard fails. Uses r0, r1, r3, r12, r13."""
    a.ldi8(0, 'r3')
    a.ldi32(HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r12'); a.b('bnc', f'{tag}x')
    a.ldi32(STATE, 'r3'); a.ld('r3', 'r0'); a.ldi32(MAGIC, 'r1'); a.cmp('r1', 'r0'); a.b('beq', f'{tag}x')
    a.st('r1', 'r3'); a.ldi8(START, 'r0'); a.ldi8(4, 'r13'); a.st13('r0', 'r3')
    a.ldi8(0, 'r0')
    for off in (8, 12, 0x10, 0x14, 0x18, 0x1C): a.ldi8(off, 'r13'); a.st13('r0', 'r3')
    a.label(f'{tag}x')

def entry(a, rprof, rdst):
    a.mov(rprof, rdst); a.ldi32(0xFFFFFFFF, 'r0'); a.addn('r0', rdst); a.lsli(5, rdst)
    a.ldi32(PROF_TAB + 4, 'r0'); a.addn('r0', rdst)

def stamp(a, rst):
    a.ldi32(NOW, 'r12'); a.ld('r12', 'r0'); a.ldi8(0x18, 'r13'); a.st13('r0', rst)

def build_main(LBL):
    FAR.clear(); CALLS.clear(); fix = {}
    a = Asm(CAVE)
    # ================= F: screen event forwarder =================
    a.label('F')
    for x in ('rp', 'r4', 'r5', 'r6', 'r7', 'r8', 'r9', 'r10', 'r11'): a.push(x)
    a.addsp(-8)                                                           # [r15] = list length (Fdial)
    a.mov('r4', 'r8'); a.mov('r5', 'r10'); a.mov('r6', 'r11'); a.ldi8(0xFF, 'r0'); a.and_('r0', 'r11')
    a.ld('r8', 'r0'); a.ldi32(VT_LV, 'r12'); a.cmp('r12', 'r0'); a.b('beq', 'Fv')
    a.ldi32(VT_STATUS, 'r12'); a.cmp('r12', 'r0'); a.b('beq', 'Fv')
    a.ldi32(VT_INFO, 'r12'); a.cmp('r12', 'r0'); B(a, 'bne', 'Fo')
    a.label('Fv')
    state(a, 'Fs'); a.cmpi(0, 'r3'); B(a, 'beq', 'Fo'); a.mov('r3', 'r9')
    a.ldi8(0x54, 'r13'); a.ld13('r8', 'r4'); a.cmpi(0, 'r4'); B(a, 'beq', 'Fo')
    a.ldi32(LENSTYPE, 'r12'); a.call('r12')
    a.mov('r10', 'r1'); a.lsli(8, 'r1'); a.lsli(8, 'r1')
    a.mov('r11', 'r0'); a.lsli(8, 'r0'); a.addn('r0', 'r1')
    a.mov('r4', 'r0'); a.ldi8(0xFF, 'r12'); a.and_('r12', 'r0'); a.addn('r0', 'r1')
    a.ldi8(8, 'r13'); a.st13('r1', 'r9')
    a.ldi8(12, 'r13'); a.ld13('r9', 'r0'); a.addni(1, 'r0'); a.st13('r0', 'r9')
    a.cmpi(2, 'r4'); B(a, 'bne', 'Fclr')
    a.ldi8(0x54, 'r13'); a.ld13('r8', 'r4'); a.ldi32(MODEGET, 'r12'); a.call('r12')
    a.ldi8(4, 'r12'); a.cmp('r12', 'r4'); a.b('beq', 'Fm'); a.ldi8(5, 'r12'); a.cmp('r12', 'r4'); B(a, 'bne', 'Fclr')
    a.label('Fm')
    a.ldi8(0x54, 'r13'); a.ld13('r8', 'r4'); CALL(a, 'RS')                 # restore the saved profile once
    a.ldi8(EV_TOGGLE, 'r12'); a.cmp('r12', 'r10'); a.b('bne', 'Fn1')
    a.ldi8(0x14, 'r13'); a.ld13('r9', 'r0'); a.ldi8(1, 'r12'); a.emit(h(0x9A00 | r('r12') << 4 | r('r0')))
    a.ldi8(0x14, 'r13'); a.st13('r0', 'r9'); stamp(a, 'r9'); B(a, 'bra', 'Fchg')
    a.label('Fn1')
    a.ldi8(EV_RR, 'r12'); a.cmp('r12', 'r10'); B(a, 'beq', 'Fdial')
    a.ldi8(EV_RL, 'r12'); a.cmp('r12', 'r10'); a.b('bne', 'Fn2')
    a.ldi8(0, 'r0'); a.emit(h(0xAE00 | r('r11') << 4 | r('r0'))); a.mov('r0', 'r11')
    B(a, 'bra', 'Fdial')
    a.label('Fn2')
    a.ldi8(EV_FR, 'r12'); a.cmp('r12', 'r10'); B(a, 'beq', 'Fend')
    a.ldi8(EV_FL, 'r12'); a.cmp('r12', 'r10'); B(a, 'beq', 'Fend')
    a.label('Fclr')
    a.ldi8(0x14, 'r13'); a.ld13('r9', 'r0'); a.cmpi(0, 'r0'); B(a, 'beq', 'Fend')
    a.ldi8(0, 'r0'); a.st13('r0', 'r9'); stamp(a, 'r9'); B(a, 'bra', 'Fchg')
    # ---- rear dial, r11 = signed step
    a.label('Fdial')
    a.ldi8(0x54, 'r13'); a.ld13('r8', 'r4'); CALL(a, 'PM'); a.cmpi(0, 'r4'); B(a, 'bne', 'Fend')   # +/- held
    a.ldi8(0x54, 'r13'); a.ld13('r8', 'r4'); CALL(a, 'LS')                  # r4 = list, r5 = length
    a.mov('r4', 'r10'); a.st('r5', 'r15')                                   # r10 = list, [r15] = length
    a.ldi8(0x14, 'r13'); a.ld13('r9', 'r0'); a.cmpi(0, 'r0'); B(a, 'beq', 'Fap')
    # select: profile = clamp(prof + d, 0, count)
    a.ldi8(0x10, 'r13'); a.ld13('r9', 'r3'); a.mov('r3', 'r2'); a.addn('r11', 'r2')
    a.ldi8(0, 'r0'); a.cmp('r0', 'r2'); a.b('bge', 'Fp1'); a.ldi8(0, 'r2')
    a.label('Fp1')
    a.ldi32(PROF_TAB, 'r12'); a.ld('r12', 'r0'); a.cmp('r0', 'r2'); a.b('ble', 'Fp2'); a.mov('r0', 'r2')
    a.label('Fp2')
    a.cmp('r3', 'r2'); B(a, 'beq', 'Fend')
    a.ldi8(0x10, 'r13'); a.st13('r2', 'r9'); stamp(a, 'r9')
    a.mov('r2', 'r11')                                                      # r11 = new profile
    a.ldi8(0x54, 'r13'); a.ld13('r8', 'r4'); a.ldi20(SET_PROF, 'r5'); a.mov('r11', 'r6')
    a.ldi32(SETSET, 'r12'); a.call('r12')                                   # save it
    a.cmpi(0, 'r11'); B(a, 'beq', 'Fchg')
    entry(a, 'r11', 'r11')                                                  # r11 = entry
    a.ldi8(0x1E, 'r13'); a.lduh13('r11', 'r0'); a.ldi8(4, 'r13'); a.st13('r0', 'r9')   # aperture = exact f/max
    a.ldi8(0x54, 'r13'); a.ld13('r8', 'r4'); a.ldi8(SET_SRFOCAL, 'r5'); a.ldi8(0x1A, 'r13'); a.ldub13('r11', 'r6')
    a.ldi32(SETSET, 'r12'); a.call('r12')                                   # SR focal length
    B(a, 'bra', 'Fchg')
    # aperture: i = clamp(snap(cur) + d, lo, n - 1)
    a.label('Fap')
    # virtual list: the profile's exact f/max (F10) first, then the list values above it.
    # vlo = lo - 1 if list[lo] != F10 (lo = first index with list >= F10), else lo; no profile: vlo = 0, F10 = 0
    a.ld('r15', 'r7')                                                       # r7 = length
    a.ldi8(0, 'r1'); a.ldi8(0, 'r0'); a.ldi8(4, 'r13'); a.st13('r0', 'r15') # [r15+4] = F10 (0)
    a.ldi8(0x10, 'r13'); a.ld13('r9', 'r2'); a.cmpi(0, 'r2'); a.b('beq', 'Fa2')
    a.ldi32(PROF_TAB, 'r12'); a.ld('r12', 'r0'); a.cmp('r2', 'r0'); a.b('bc', 'Fa2')
    entry(a, 'r2', 'r3'); a.ldi8(0x1E, 'r13'); a.lduh13('r3', 'r6'); a.ldi8(4, 'r13'); a.st13('r6', 'r15')
    a.mov('r10', 'r4'); a.mov('r7', 'r5')
    a.push('r7'); a.push('r6'); CALL(a, 'SN'); a.pop('r6'); a.pop('r7'); a.mov('r4', 'r1')    # r1 = lo
    a.mov('r1', 'r2'); a.lsli(1, 'r2'); a.mov('r10', 'r13'); a.lduh13('r2', 'r0')
    a.cmp('r6', 'r0'); a.b('beq', 'Fa2')                                    # exact value in the list
    a.ldi32(0xFFFFFFFF, 'r12'); a.addn('r12', 'r1')                         # vlo = lo - 1
    a.label('Fa2')
    a.push('r1'); a.push('r7')
    a.mov('r10', 'r4'); a.mov('r7', 'r5'); a.ldi8(4, 'r13'); a.ld13('r9', 'r6'); CALL(a, 'SN')
    a.pop('r7'); a.pop('r1')
    # v = SN(cur); if cur < list[v]: v -= 1
    a.mov('r4', 'r2'); a.mov('r2', 'r3'); a.lsli(1, 'r3'); a.mov('r10', 'r13'); a.lduh13('r3', 'r0')
    a.ldi8(4, 'r13'); a.ld13('r9', 'r3'); a.cmp('r0', 'r3'); a.b('bnc', 'Fa21')   # cur >= list[v]
    a.ldi32(0xFFFFFFFF, 'r12'); a.addn('r12', 'r2')
    a.label('Fa21')
    a.addn('r11', 'r2')                                                     # + d
    a.cmp('r1', 'r2'); a.b('bge', 'Fa3'); a.mov('r1', 'r2')                 # max(vlo)
    a.label('Fa3')
    a.mov('r7', 'r0'); a.ldi32(0xFFFFFFFF, 'r12'); a.addn('r12', 'r0')     # n - 1
    a.cmp('r0', 'r2'); a.b('ble', 'Fa4'); a.mov('r0', 'r2')
    a.label('Fa4')
    a.ldi8(4, 'r13'); a.ld13('r15', 'r6')                                   # F10 (0 = no profile)
    a.cmpi(0, 'r2'); a.b('blt', 'Fa6')                                      # v < 0 -> F10
    a.mov('r2', 'r3'); a.lsli(1, 'r3'); a.mov('r10', 'r13'); a.lduh13('r3', 'r0')
    a.cmp('r6', 'r0'); a.b('bnc', 'Fa7')                                    # list[v] >= F10 -> list[v]
    a.label('Fa6')
    a.mov('r6', 'r0')
    a.label('Fa7')
    a.ldi8(4, 'r13'); a.st13('r0', 'r9')
    # ---- changed: redraw the status screen
    a.label('Fchg')
    a.ld('r8', 'r12'); a.ldi32(VT_INFO, 'r0'); a.cmp('r0', 'r12'); B(a, 'bne', 'Fend')
    a.ldi20(REDRAW_SLOT, 'r0'); a.addn('r0', 'r12')
    a.ldi8(0, 'r13'); a.lduh13('r12', 'r4'); a.emit(h(0x97A0 | r('r4'))); a.addn('r8', 'r4')
    a.ldi8(4, 'r13'); a.ld13('r12', 'r12'); a.call('r12')
    # ---- every event on the LV object: refresh the LV text (lvfocal LBL) unless magnified
    a.label('Fend')
    a.ld('r8', 'r0'); a.ldi32(VT_LV, 'r12'); a.cmp('r12', 'r0'); B(a, 'bne', 'Fo')
    a.mov('r8', 'r4'); a.ldi32(MAGNIFIED, 'r12'); a.call('r12'); a.cmpi(0, 'r4'); B(a, 'bne', 'Fo')
    a.mov('r8', 'r4'); a.ldi32(LBL, 'r12'); a.call('r12')
    a.label('Fo')
    a.addsp(8)
    for x in ('r11', 'r10', 'r9', 'r8', 'r7', 'r6', 'r5', 'r4', 'rp'): a.pop(x)
    a.emit(FWD_ORIG); a.ldi32(FWD_BACK, 'r12'); a.jmp('r12')
    # ================= PM(cam r4): r4 = 1 while +/- is held (switch record item 0x17 == 0) =================
    a.label('PM')
    a.push('rp'); a.push('r8'); a.push('r9'); a.addsp(-16)
    a.mov('r4', 'r9'); a.mov('r15', 'r8')
    a.mov('r8', 'r4'); a.ldi32(SWCTOR, 'r12'); a.call('r12')
    a.ldi8(0xC, 'r13'); a.ld13('r9', 'r4'); a.mov('r8', 'r5'); a.ldi32(SWCOPY, 'r12'); a.call('r12')
    a.mov('r8', 'r4'); a.ldi8(SW_PM, 'r5'); a.ldi32(SWGET, 'r12'); a.call('r12')
    a.ldi8(0, 'r9'); a.cmpi(1, 'r4'); a.emit(h(0xA700 | r('r9') << 4 | r('r9')))      # addc r9,r9: r9 = (item < 1)
    a.mov('r8', 'r4'); a.ldi8(2, 'r5'); a.ldi32(SWDTOR, 'r12'); a.call('r12')
    a.mov('r9', 'r4'); a.addsp(16); a.pop('r9'); a.pop('r8'); a.pop('rp'); a.ret()
    # ================= LS(cam r4): r4 = aperture list, r5 = length (setting 0xC9: 0 half, else third) =========
    a.label('LS')
    a.push('rp'); a.ldi8(SET_EVSTEP, 'r5'); a.ldi32(GETSET, 'r12'); a.call('r12')
    a.cmpi(0, 'r4'); a.b('bne', 'LS3')
    a.ldi32(0, 'r4'); fix['half'] = len(a.code) - 4; a.ldi8(len(HALF), 'r5'); a.pop('rp'); a.ret()
    a.label('LS3')
    a.ldi32(0, 'r4'); fix['third'] = len(a.code) - 4; a.ldi8(len(THIRD), 'r5'); a.pop('rp'); a.ret()
    # ================= SN(list r4, n r5, val r6): r4 = first index with list[i] >= val, else n-1 (leaf) =======
    a.label('SN')
    a.ldi8(0, 'r0'); a.mov('r5', 'r1'); a.ldi32(0xFFFFFFFF, 'r12'); a.addn('r12', 'r1')   # r1 = n-1
    a.label('SN1')
    a.cmp('r1', 'r0'); a.b('bge', 'SN2')                                    # i >= n-1
    a.mov('r0', 'r2'); a.lsli(1, 'r2'); a.mov('r4', 'r13'); a.lduh13('r2', 'r3')
    a.cmp('r6', 'r3'); a.b('bnc', 'SN2')                                    # list[i] >= val (unsigned)
    a.addni(1, 'r0'); a.b('bra', 'SN1')
    a.label('SN2'); a.mov('r0', 'r4'); a.ret()
    # ================= RS(cam r4): restore the saved profile once after power-on =================
    a.label('RS')
    a.push('rp'); a.push('r8'); a.push('r9'); a.push('r10')
    a.mov('r4', 'r8'); a.ldi32(STATE, 'r9')
    a.ldi8(0x1C, 'r13'); a.ld13('r9', 'r0'); a.cmpi(0, 'r0'); a.b('bne', 'RSx')
    a.ldi8(1, 'r0'); a.st13('r0', 'r9')
    a.mov('r8', 'r4'); a.ldi20(SET_PROF, 'r5'); a.ldi32(GETSET, 'r12'); a.call('r12')
    a.cmpi(0, 'r4'); a.b('beq', 'RSx')
    a.ldi32(PROF_TAB, 'r12'); a.ld('r12', 'r0'); a.cmp('r4', 'r0'); a.b('bc', 'RSx')
    a.ldi8(0x10, 'r13'); a.st13('r4', 'r9'); entry(a, 'r4', 'r10')
    a.ldi8(0x1E, 'r13'); a.lduh13('r10', 'r0'); a.ldi8(4, 'r13'); a.st13('r0', 'r9')   # aperture = exact f/max
    a.label('RSx')
    a.pop('r10'); a.pop('r9'); a.pop('r8'); a.pop('rp'); a.ret()
    # ================= G: F x10 getter =================
    a.label('G')
    a.push('rp'); a.push('r4'); a.push('r8'); a.mov('r4', 'r8')
    a.mov('r8', 'r4'); a.ldi32(LENSTYPE, 'r12'); a.call('r12'); a.cmpi(2, 'r4'); B(a, 'bne', 'Go')
    a.ldi8(0, 'r4')
    state(a, 'Gt'); a.cmpi(0, 'r3'); a.b('beq', 'Gr')
    a.mov('r8', 'r4'); CALL(a, 'RS')
    a.ldi32(STATE + 4, 'r12'); a.ld('r12', 'r4')
    a.label('Gr')
    a.pop('r8'); a.emit(h(0xA301)); a.pop('rp'); a.ret()
    a.label('Go')
    a.pop('r8'); a.pop('r4'); a.pop('rp')
    a.emit(FGET_ORIG); a.ldi32(FGET_BACK, 'r12'); a.jmp('r12')
    # ================= L: LV F-number "no aperture" branch =================
    a.label('L')
    a.emit(HX('7ff0'))
    a.ldi20(0x38E, 'r13'); a.ldub13('r8', 'r12'); a.cmpi(0, 'r12'); a.b('bne', 'Ly')
    a.ldi8(0x54, 'r13'); a.ld13('r8', 'r4'); a.cmpi(0, 'r4'); a.b('beq', 'Ln')
    a.ldi32(LENSTYPE, 'r12'); a.call('r12'); a.cmpi(2, 'r4'); a.b('bne', 'Ln')
    state(a, 'Ls'); a.cmpi(0, 'r3'); a.b('beq', 'Ln')
    a.label('Ly'); a.ldi32(LV_YES, 'r12'); a.jmp('r12')
    a.label('Ln'); a.ldi32(LV_NO, 'r12'); a.jmp('r12')
    code = bytearray(a.finish())
    for o, lab in FAR + CALLS: code[o:o + 4] = a.labels[lab].to_bytes(4, 'big')
    while (CAVE + len(code)) % 2: code += b'\xff'
    for k, lst in (('half', HALF), ('third', THIRD)):
        code[fix[k]:fix[k] + 4] = (CAVE + len(code)).to_bytes(4, 'big'); code += b''.join(v.to_bytes(2, 'big') for v in lst)
    labs = a.labels
    hf = Asm(FWD); hf.ldi32(labs['F'], 'r12'); hf.jmp('r12')
    hg = Asm(FGET); hg.ldi32(labs['G'], 'r12'); hg.jmp('r12')
    hl = Asm(LV_SITE); hl.ldi32(labs['L'], 'r12'); hl.jmp('r12')
    return bytes(code), [(FWD, FWD_ORIG, hf.finish()), (FGET, FGET_ORIG, hg.finish()), (STAT_SITE, STAT_ORIG, STAT_NEW),
                         (LV_SITE, LV_ORIG, hl.finish())], labs


# ---------------------------------------------------------------------------------- EXIF (FNumber, LensModel)
EXIF_CAVE = 0x107D1800
APPEND, CTOR, ASET, RATSET = A(0x10568A7E), A(0x10568E7E), A(0x10568F48), A(0x10568F34)
E_HOOK, E_ORIG, E_CONT = A(0x10580C84), HX('8ba49f8c10568f34'), A(0x10580C8C)
D_HOOK, D_ORIG, D_CONT = A(0x1058087E), HX('178117080550' '9b01a001'), A(0x10580888)
SITES = [A(0x10577668), A(0x1057C2C2), A(0x1057C69C), A(0x1057EAB0), A(0x1065EA38), A(0x106AC38C), A(0x106AC6E6)]
SITE_ORIG = HX('9f8c10568a7e')
LENSMODEL, HIDDEN, NLEN = 0xA434, 0xA4FF, 26
FLAG = 0x20                      # state +0x20 (STATE 0xC003CC80 + 0x20 < arena end 0xC003CCA4)


def exif_guard(a, tag):
    """r12 = STATE when HWM < GUARD and magic OK, else branch to tag. Uses r0, r12, r13."""
    a.ldi32(HWM, 'r12'); a.ld('r12', 'r12'); a.ldi20(GUARD, 'r13'); a.cmp('r13', 'r12'); a.b('bnc', tag)
    a.ldi32(STATE, 'r12'); a.ld('r12', 'r0'); a.ldi32(MAGIC, 'r13'); a.cmp('r13', 'r0'); a.b('bne', tag)


def build_exif():
    a = Asm(EXIF_CAVE)
    # ---------------- E: FNumber value (r6 = camera F x10, r10 = tag) ----------------
    a.label('E')
    exif_guard(a, 'Ex')
    a.ldi8(0, 'r0'); a.cmpi(0, 'r6'); a.b('bne', 'Ef')
    a.ldi8(4, 'r13'); a.ld13('r12', 'r6'); a.ldi8(1, 'r0')
    a.label('Ef'); a.ldi8(FLAG, 'r13'); a.st13('r0', 'r12')
    a.label('Ex')
    a.mov('r10', 'r4'); a.ldi32(RATSET, 'r12'); a.ldi32(E_CONT, 'r13'); a.jmp('r13')
    # ---------------- D: value dispatcher entry (r4 provider, r5 tag) ----------------
    a.label('D')
    a.emit(h(0x0550))                                            # lduh @r5, r0
    a.ldi20(LENSMODEL, 'r12'); a.cmp('r12', 'r0'); a.b('beq', 'Dm')
    a.ldi20(HIDDEN, 'r12'); a.cmp('r12', 'r0'); a.b('beq', 'Dm')
    a.label('Do')
    a.push('rp'); a.push('r8'); a.ldi20(0xA001, 'r1'); a.ldi32(D_CONT, 'r12'); a.jmp('r12')
    a.label('Dm')                                                # check type 2, count 26
    a.ldi8(2, 'r13'); a.lduh13('r5', 'r1'); a.cmpi(2, 'r1'); a.b('bne', 'Do')
    a.ldi8(4, 'r13'); a.ld13('r5', 'r1'); a.ldi8(NLEN, 'r12'); a.cmp('r12', 'r1'); a.b('bne', 'Do')
    a.push('rp'); a.push('r8'); a.push('r9')
    a.mov('r5', 'r9'); a.ldi20(HIDDEN, 'r8'); a.ldi32(0, 'r5'); ZFIX = len(a.code) - 4
    exif_guard(a, 'Ds')
    a.ldi8(FLAG, 'r13'); a.ld13('r12', 'r1'); a.ldi8(0, 'r0'); a.st13('r0', 'r12')     # take + clear the flag
    a.cmpi(1, 'r1'); a.b('bne', 'Ds')
    a.ldi8(0x10, 'r13'); a.ld13('r12', 'r1'); a.cmpi(0, 'r1'); a.b('beq', 'Ds')       # profile
    a.ldi32(PROF_TAB, 'r12'); a.ld('r12', 'r0'); a.cmp('r1', 'r0'); a.b('bc', 'Ds')   # count < profile
    entry(a, 'r1', 'r5'); a.ldi20(LENSMODEL, 'r8')
    a.label('Ds')
    a.sth('r8', 'r9')                                            # tag id
    a.mov('r9', 'r4'); a.ldi8(NLEN, 'r6'); a.ldi32(ASET, 'r12'); a.call('r12')
    a.ldi8(1, 'r4')
    a.pop('r9'); a.pop('r8'); a.pop('rp'); a.ret()
    # ---------------- AP: append 0xA40C, then our tag (r4 list, r5 tag) ----------------
    a.label('AP')
    a.push('rp'); a.push('r8'); a.push('r9')
    a.mov('r4', 'r8'); a.ldi32(APPEND, 'r12'); a.call('r12')
    a.addsp(-4); a.ldi8(0, 'r0'); a.st('r0', 'r15')
    a.ldi8(0, 'r4'); a.ldi20(HIDDEN, 'r5'); a.ldi8(2, 'r6'); a.ldi8(NLEN, 'r7'); a.ldi32(CTOR, 'r12'); a.call('r12')
    a.addsp(4)
    a.cmpi(0, 'r4'); a.b('beq', 'APx')
    a.mov('r4', 'r9')
    a.ldi32(0, 'r5'); ZFIX2 = len(a.code) - 4; a.ldi8(NLEN, 'r6'); a.ldi32(ASET, 'r12'); a.call('r12')
    a.mov('r8', 'r4'); a.mov('r9', 'r5'); a.ldi32(APPEND, 'r12'); a.call('r12')
    a.label('APx')
    a.pop('r9'); a.pop('r8'); a.pop('rp'); a.ret()
    code = bytearray(a.finish())
    while len(code) % 4: code += b'\x00'
    z = EXIF_CAVE + len(code); code += bytes(32)                      # zero source (>= NLEN)
    for o in (ZFIX, ZFIX2): code[o:o + 4] = z.to_bytes(4, 'big')
    labs = a.labels
    he = Asm(E_HOOK); he.ldi32(labs['E'], 'r12'); he.jmp('r12')
    hd = Asm(D_HOOK); hd.ldi32(labs['D'], 'r12'); hd.jmp('r12'); hd.nop()
    hooks = [(E_HOOK, E_ORIG, he.finish()), (D_HOOK, D_ORIG, hd.finish())]
    for s in SITES:
        hooks.append((s, SITE_ORIG, h(0x9F8C) + labs['AP'].to_bytes(4, 'big')))
    labs = dict(labs); labs['ZERO'] = z
    return bytes(code), hooks, labs


def apply(img, lens_text='', lbl=None):
    """lbl = lvfocal's LBL address (lvfocal.apply(img, lensprofile=this module) returns it)."""
    assert lbl is not None, 'lensprofile needs lvfocal (built with lensprofile)'
    code, hooks, _ = build_main(lbl)
    img.assert_free(CAVE, len(code)); img.put_free(CAVE, code)
    assert CAVE + len(code) <= PROF_TAB
    for a, old, new in hooks:
        img.put(a, old, new)
    tab = table(parse(lens_text))
    assert PROF_TAB + len(tab) <= EXIF_CAVE
    img.assert_free(PROF_TAB, len(tab)); img.put_free(PROF_TAB, tab)
    xc, xh, _ = build_exif()
    img.assert_free(EXIF_CAVE, len(xc)); img.put_free(EXIF_CAVE, xc)
    for a, old, new in xh:
        img.put(a, old, new)
