"""The six features on the K-5 II 1.07 and K-5 IIs 1.07, and on the K-5: address map, build and emulator.

Set any of K5_FW, K52_FW (fwdc216b.bin) and K52S_FW (fwdc218b.bin) to the official update files:
    K5_FW=k5_v116m.zip K52_FW=fwdc216b.bin K52S_FW=fwdc218b.bin python tests/test_port.py

For each file: (1) the finished image has the expected sha256; (2) with K5_FW also set: every address in
k5mod/addr_map.json that research/match.py finds in exactly one place is the one it finds (except two set by hand); (3) the patches run in
research/fremu.py together with the firmware around them (needs pypcode, see research/README.md). In (3) many camera
functions are stand-ins (`stubs`), so this shows that the patches do what they should if the camera calls them the
way the K-5 does. It is no proof that they work on a camera.
"""
import os
import struct
import subprocess
import sys
import tempfile

import _fw
from k5mod import target
from k5mod.firmware import decrypt, identify, read_official, sha256, transform

ENV = {'k5': 'K5_FW', 'k5ii': 'K52_FW', 'k5iis': 'K52S_FW'}
LENSES = os.path.join(_fw.ROOT, 'tests', 'data', 'lenses_test.txt')
REF = {'k5': '9d7a587c32667d51d10529fc65d83714f64b41a10ae962f1c23fab17062ea8a8',        # tested on a K-5
       'k5ii': 'bf057a577e9e539b0baf55df278475925b103ecc2ce07bf8a04aca1002702698',      # emulator only
       'k5iis': '72f46b03f4b900ded94de4c07c9f8355ba19206d5d7de3217bf73ea4d896c555'}     # emulator only

if len(sys.argv) < 2:                                     # one process per camera: addresses are fixed at import
    keys = [k for k, e in ENV.items() if os.environ.get(e)]
    if not keys: sys.exit('set K5_FW, K52_FW or K52S_FW to an official update file')
    sys.exit(max(subprocess.run([sys.executable, os.path.abspath(__file__), k]).returncode for k in keys))

key = sys.argv[1]; M = target.MODELS[key]; target.select(key)
sys.path.insert(0, os.path.join(_fw.ROOT, 'research'))
n = 0


def ok(name, got, want):
    global n; n += 1
    assert got == want, (M.name, name, got, want)


# ---- (1) build
enc = read_official(os.environ[ENV[key]]); ok('model', identify(enc), M)
with tempfile.TemporaryDirectory() as d:
    out = os.path.join(d, M.fw)
    r = subprocess.run([sys.executable, os.path.join(_fw.ROOT, 'build.py'), '--fw', os.environ[ENV[key]], '--out', out, '--lenses', LENSES],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    with open(out, 'rb') as f: built = f.read()
ok('sha256', sha256(built), REF[key]); ok('warning', 'EXPERIMENTAL' in r.stdout, key != 'k5')
print(f'{M.name}: builds the expected image')

# ---- (2) address map against research/match.py
if key != 'k5' and os.environ.get('K5_FW'):
    import match
    import numpy as np
    a, b = (np.frombuffer(bytes(decrypt(e)[:0xA00000]), '>u2').astype(np.uint16) for e in (read_official(os.environ['K5_FW']), enc))
    uniq = 0
    for k, v in target.ADDR.items():
        if v[2].startswith('by hand'): continue           # code that was rearranged; see docs/porting.md
        w, c = match.match(a, b, int(k, 16))
        if len(c) == 1: uniq += 1; ok('address ' + k, c[0], int(v[M.column], 16))
    print(f'{M.name}: {uniq} of {len(target.ADDR)} addresses confirmed by match.py, none contradicted')

# ---- (3) emulator
try: import fremu
except ImportError as e:
    print('emulator part skipped:', e); print(M.name + ':', n, 'checks passed'); sys.exit()
from k5mod import focus_play as FP, focus_review as FR, lensprofile as LP, loupe, lvfocal as LV, shotcount as SC, zoom6
from k5mod.target import R
rom = bytes(transform(built)[:0xA00000])
SP, HEAP, BUF, END = 0xC1F00000, 0xC1000000, 0xC2000000, 0x0DEAD000


class Mem:
    def __init__(s, e): s.e = e
    def rd(s, a, k): return s.e.rd(a, k)
    def wr(s, a, k, v): s.e.wr(a, k, v)


class Regs:
    def __init__(s, e): s.e = e
    def __getitem__(s, i): return [s.e.R(f'r{k}') for k in range(16)[i]] if isinstance(i, slice) else s.e.R(f'r{i}')
    def __setitem__(s, i, v):
        for k, x in zip(range(16)[i], v) if isinstance(i, slice) else ((i, v),): s.e.R(f'r{k}', x & 0xFFFFFFFF)


class CPU:
    """fremu with stand-ins for camera functions: stubs = {address: result in r4, or function(cpu) -> result}"""
    def __init__(s):
        s.e = fremu.Emu(rom); s.mem, s.r, s.stubs = Mem(s.e), Regs(s.e), {}
        rb = s.e.rb
        def zeroed(a):                                    # RAM we didn't write is 0; anything else is a stray pointer
            a &= 0xFFFFFFFF
            return 0 if a not in s.e.mem and (0xC0000000 <= a < 0xC2100000 or a & ~3 == 0x6A01423C) else rb(a)
        s.e.rb = zeroed
        s.r[15] = SP
        for i in range(8, 15): s.r[i] = 0xBAD00000 + i    # to see whether they are kept

    def run(s, pc, stop=(), rp=END, limit=100000):
        s.e.R('rp', rp)
        for _ in range(limit):
            if pc == rp or pc in stop: return pc
            if pc in s.stubs:
                f = s.stubs[pc]; s.r[4] = f(s) if callable(f) else f; pc = s.e.R('rp')
            else: pc = s.e.step(pc)
        raise AssertionError(f'no end, at {pc:#x}')


cpu = CPU


def w32(c, a, *v):
    for k, x in enumerate(v): c.mem.wr(a + 4 * k, 4, x)


def wb(c, a, b):
    for k, x in enumerate(b): c.mem.wr(a + k, 1, x)


def cstr(c, a):
    s = b''
    while (x := c.mem.rd(a + len(s), 1)): s += bytes([x])
    return s.decode()


def call(c, f, *args):
    c.r[15] = SP
    for k, v in enumerate(args): c.r[4 + k] = v
    keep = c.r[8:12] + c.r[14:15]                         # r12, r13 are scratch
    ok('return', c.run(f), END); ok('stack', c.r[15], SP); ok('kept registers', c.r[8:12] + c.r[14:15], keep)
    return c.r[4]


# ---- zoom6: off -> 6x -> 4x -> 2x -> off (object in r8, index at +0x336)
for i, want in ((0, 3), (3, 2), (2, 1), (1, 0)):
    c = cpu(); c.r[8] = HEAP; c.mem.wr(HEAP + 0x336, 2, i)
    r = c.run(zoom6.SITE - 4, stop=(zoom6.SITE + 0x16, zoom6.SITE + 0x20)); ok('zoom6 step', c.mem.rd(HEAP + 0x336, 2), want)

# ---- shotcount: wrapper + the camera's own sprintf
for count, magic, want in ((12345, 0xA55A5AA5, 'VER:1.07 12345'), (12345, 0, 'VER:1.07')):
    c = cpu(); w32(c, SC.BLOCK, magic, count); buf = HEAP
    c.r[15] = SP
    c.r[4:8] = [buf, SC.VER_FMT, 1, 7]
    c.r[15] = SP - 16
    ok('return', c.run(SC.CAVE), END)
    ok('shotcount', cstr(c, buf), want)

# ---- loupe: move wrapper
for f5, f6, wh, copied in ((0, 1, (100, 80), 1), (1, 1, (100, 80), 0), (1, 0, (100, 80), 1), (0, 1, (0, 80), 0), (0, 1, (100, 481), 0)):
    c = cpu(); o = HEAP; draws = []
    c.mem.wr(o + 0xF5, 1, f5); c.mem.wr(o + 0xF6, 1, f6)
    w32(c, o + 0x304, 0, 0x11111111, 0x22222222); c.mem.wr(o + 0x310, 2, wh[0]); c.mem.wr(o + 0x312, 2, wh[1])
    c.stubs = {loupe.MOVE: 0, loupe.DRAW: lambda q: draws.append(q.r[4:6]) or 0}
    call(c, loupe.MOVEW, o, 5)
    ok('loupe draw', draws, [[o, 1]] if copied else [])
    ok('loupe rect', (c.mem.rd(o + 0xAC, 4), c.mem.rd(o + 0xBC, 4)), (0x11111111,) * 2 if copied else (0, 0))

# ---- lvfocal: text shown in Live View (element, settings and lens snapshot are stand-ins; sprintf, table are real)
STATE = LP.STATE


def lv(c, focal, setting, f=LV.LP_CAVE):
    o, cam, el, vt = HEAP, HEAP + 0x1000, HEAP + 0x2000, HEAP + 0x3000
    w32(c, o + 0x54, cam); w32(c, cam + 0xC, HEAP + 0x4000); w32(c, el + 0x28, vt)
    w32(c, vt + 8, 0, 0x20000100); w32(c, vt + 0x18, 0, 0x20000200)
    out, before = {}, c.stubs
    def settxt(q): out['txt'] = cstr(q, q.r[5]); return 0
    def pos(q): out['pos'] = (q.mem.rd(q.r[5], 4), q.mem.rd(q.r[5] + 4, 4)); return 0
    def show(q): out['show'] = q.r[5]; return 0
    c.stubs = {LV.GETEL: el, LV.SETTXT: settxt, LV.MAGNIFIED: 0, LV.LCTOR: 0, LV.LSNAP: 0, LV.LFOCAL: focal, LV.LDTOR: 0,
               LV.GETSET: setting, 0x20000100: show, 0x20000200: pos}
    call(c, f, o); c.stubs = before
    return out


ok('lvfocal', lv(cpu(), 4300, 0), dict(txt='43mm', pos=(16, 380), show=1))
ok('lvfocal zoom', lv(cpu(), 13550, 0)['txt'], '136mm')
ok('lvfocal manual', lv(cpu(), 0, LP.FOCALS.index(50))['txt'], '50mm')
ok('lvfocal none', lv(cpu(), 0, 99), dict(show=0))

# ---- lensprofile: rear dial, bin button, F getter, EXIF
scr, cam = HEAP, HEAP + 0x1000
sett = {LP.SET_EVSTEP: 1, LP.SET_PROF: 0, LP.SET_SRFOCAL: 0}


def lens_cpu(kind=2, mode=4):
    c = cpu(); w32(c, scr, LP.VT_STATUS); w32(c, scr + 0x54, cam)
    def setset(q): sett[q.r[5]] = q.r[6]; return 0
    c.stubs = {LP.LENSTYPE: lambda q: kind, LP.MODEGET: lambda q: mode, LP.SETSET: setset,
               LP.GETSET: lambda q: sett.get(q.r[5], 0), LP.SWCTOR: 0, LP.SWCOPY: 0, LP.SWGET: 1, LP.SWDTOR: 0}
    return c


F = int.from_bytes(rom[LP.FWD - 0x10000000 + 2:][:4], 'big'); G = int.from_bytes(rom[LP.FGET - 0x10000000 + 2:][:4], 'big')


def ev(c, code, arg=1):
    """Run the forwarder up to the point where it resumes the stock function."""
    c.r[15] = SP; c.r[4:7] = [scr, code, arg]
    r = c.run(F, stop=(LP.FWD_BACK,)); assert r != END
    assert c.r[4:7] == [scr, code, arg]


tab = LP.PROF_TAB; c = lens_cpu(); count = c.mem.rd(tab, 4)
ev(c, LP.EV_RR, 0); ok('aperture default', call(c, G, cam), LP.START)
ev(c, LP.EV_RR, 1); ok('dial right', call(c, G, cam), 32)
ev(c, LP.EV_RL, 1); ev(c, LP.EV_RL, 1); ok('dial left', call(c, G, cam), 25)
if count:
    ev(c, LP.EV_TOGGLE); ev(c, LP.EV_RR, 1); ok('profile saved', sett[LP.SET_PROF], 1)
    name = cstr(c, tab + 4); fmax = c.mem.rd(tab + 4 + 0x1E, 2)
    ok('profile f/max', call(c, G, cam), fmax); ok('SR focal', sett[LP.SET_SRFOCAL], c.mem.rd(tab + 4 + 0x1A, 1))
    ok('LV while choosing', lv(c, 0, 5)['txt'], '> ' + name)
    c2 = lens_cpu(); ok('restored after power-on', call(c2, G, cam), fmax)
    ev(c, LP.EV_FR, 1)
c3 = lens_cpu(kind=1); ev(c3, LP.EV_RR, 1); ok('AF lens untouched', c3.mem.rd(STATE + 4, 4), LP.START)

# ---- focuszoom: instant review
W, H = 4928, 3264


def review(lv_shot, af=None, point=None, age=1000, param=1):
    c = cpu(); prov, S, scr2 = HEAP, HEAP + 0x1000, HEAP + 0x3000
    w32(c, prov + 0x64, S); w32(c, R(0x6A01423C), 5000)
    if point is not None:                                    # AF point setter tail
        c.r[4:7] = [0x111, 0, point]; c.r[int(FR.AFP_TAG[1:])] = 0x222
        tag = []
        c.stubs = {FR.AFP_FN: lambda q: tag.append((q.r[4], q.r[6])) or 0}
        r = c.run(FR.AFP, stop=(FR.AFP_CONT,)); assert r != END
        ok('AF point still written', tag, [(0x222, point)])
        c.stubs = {}
    c.mem.wr(S + FR.SH_LV, 1, int(lv_shot))
    if af: x, y, w, h = af; w32(c, S + FR.SH_AF, 720, 480, w, h); c.mem.wr(S + FR.SH_AF + 16, 2, x); c.mem.wr(S + FR.SH_AF + 18, 2, y)
    c.r[4:6] = [prov, 0x231]; c.r[15] = SP
    r = c.run(FR.SNAP, stop=(FR.SNAP_CONT,)); assert r != END
    ok('SNAP resumes as stock', (c.r[4], c.r[9], c.r[13]), (prov, 0x231, 0x64))
    w32(c, R(0x6A01423C), 5000 + age)
    for o, v in ((FR.SC_CX, W // 2), (FR.SC_CY, H // 2), (FR.SC_LVL, 0), (FR.SC_W, W), (FR.SC_H, H)): c.mem.wr(scr2 + o, 2, v)
    c.r[8] = scr2; c.r[11] = param; c.r[15] = SP
    r = c.run(FR.ZOOM, stop=(FR.ZOOM_CONT,)); assert r != END
    return c.mem.rd(scr2 + FR.SC_CX, 2), c.mem.rd(scr2 + FR.SC_CY, 2)


C = (W // 2, H // 2)
near = lambda got, x, y: abs(got[0] - x) <= 2 and abs(got[1] - y) <= 2
g = review(True, (400, 200, 60, 40), param=8); ok('LV frame', near(g, W * 430.5 / 720, H * 220.5 / 480), True)
g = review(True, (0, 0, 60, 40), param=1); ok('LV frame corner is clamped', g[0] > 100 and g[1] > 100 and g != C, True)
for p, (fx, fy) in enumerate(FR.PT_FRAC, 1): ok(f'AF point {p}', near(review(False, point=p, param=12), W * fx, H * fy), True)
ok('auto', review(False, point=0xFFFF), C); ok('spot', review(False, point=0xFFFE), C); ok('old shot', review(True, (400, 200, 60, 40), age=20000), C)

# ---- focuszoom: playback, on a synthetic JPEG with a Pentax MakerNote


def jpeg(point, frame):
    p = struct.pack
    val = 0x200
    t = bytearray(b'MM\0*' + p('>I', 8)).ljust(0x400, b'\0')
    def ifd(o, ents): t[o:o + 2 + 12 * len(ents)] = p('>H', len(ents)) + b''.join(ents)
    ifd(8, [p('>HHII', 0x8769, 4, 1, 0x40)]); ifd(0x40, [p('>HHII', 0x927C, 7, 0x100, 0x80)])
    t[0x80:0x86] = b'AOC\0MM'
    ifd(0x86, [p('>HHIHH', 0x0E, 3, 1, point, 0), p('>HHII', 0x231, 3, 4, val)])
    t[val:val + 8] = p('>4H', *frame)
    return b'\xff\xd8\xff\xe1' + p('>H', len(t) + 8) + b'Exif\0\0' + bytes(t)


def play(point, frame=(0, 0, 0, 0), mag=400):
    c = cpu(); Z = FP.ZOBJ; buf = 0xC2000000
    wb(c, buf, jpeg(point, frame)); w32(c, FP.BUFP, buf); w32(c, R(0x6A01423C), 9000)
    w32(c, Z + 4, W, H)
    c.stubs = {FP.SM_FN: 0}
    c.r[15] = SP; c.r[4:6] = [Z, mag]
    c.run(FP.SM, rp=FP.ENTRY_RP)                            # the zoom entry is recognised by its return address
    assert c.r[15] == SP
    ok('mag stored', c.mem.rd(Z + 0x36, 2), mag)
    return c.mem.rd(Z + 0x3C, 4), c.mem.rd(Z + 0x40, 4)


for p, (fx, fy) in enumerate(FR.PT_FRAC, 1): ok(f'play point {p}', near(play(p, mag=1000), W * fx, H * fy), True)
ok('play LV frame', near(play(0, (400, 200, 60, 40), 1000), W * 430.5 / 720, H * 220.5 / 480), True)
ok('play auto', play(0xFFFF), (0, 0)); ok('play spot', play(0xFFFE), (0, 0))
# new picture loaded: the store hooks keep the stock store and count the buffer generation
for site, cont, reg in ((FP.P1, FP.P1_CONT, 12), (FP.P2, FP.P2_CONT, 0)):
    c = cpu(); c.r[14] = HEAP; c.r[8] = HEAP + 0x1000; w32(c, HEAP + 8, 0xC2345678)
    r = c.run(site, stop=(cont,)); assert r != END
    ok('buffer pointer stored', c.mem.rd(HEAP + 0x1000 + target.V(0x3A8, 0x3AC), 4), 0xC2345678); ok('generation', c.mem.rd(FP.REC + 0x3C, 4), 2)

# ---- EXIF FNumber / LensModel
E_, D_ = LP.E_HOOK, LP.D_HOOK
c = lens_cpu(); sett[LP.SET_PROF] = 1 if count else 0
call(c, G, cam); f = c.mem.rd(STATE + 4, 4)
c.r[6] = 0; c.r[10] = 0x333; got = []; c.r[15] = SP
r = c.run(E_, stop=(LP.E_CONT,)); ok('EXIF F value', (c.r[6], c.r[4], c.r[12]), (f, 0x333, LP.RATSET))
if count:
    tagp = HEAP + 0x5000; c.mem.wr(tagp, 2, LP.HIDDEN); c.mem.wr(tagp + 2, 2, 2); w32(c, tagp + 4, LP.NLEN)
    c.stubs[LP.ASET] = lambda q: got.append(cstr(q, q.r[5])) or 0
    ok('LensModel handled', call(c, D_, HEAP + 0x6000, tagp), 1); ok('LensModel', (c.mem.rd(tagp, 2), got), (0xA434, [name]))
print(M.name + ':', n, 'checks passed')
