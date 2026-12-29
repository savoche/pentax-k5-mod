"""Tests of the research tools. k5usb and match need no firmware. The emulator / disassembler part runs when K5_FW is
set and pypcode has the FR processor files (research/README.md)."""
import os
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, 'research')]
import k5usb as U
import match as M
import numpy as np

n = 0


def ok(x, what=''):
    global n
    assert x, what
    n += 1


class Mock:
    """a camera that answers the vendor commands as K-5 1.16 does, with made-up memory"""
    def __init__(s): s.args = b''; s.addr = s.len = s.busy = 0; s.log = []

    def byte(s, a): return (a * 7 ^ a >> 9) & 0xFF

    def close(s): pass

    def xfer(s, cdb, direction, data=b'', length=0):
        s.log.append(bytes(cdb)); assert cdb[0] == 0xF0
        if cdb[1] == 0x4F: assert direction == U.WinScsi.DATA_OUT and len(data) == cdb[4]; s.args = data; return b''
        if cdb[1] == 0x26: st = bytes(7) + bytes([1 if s.busy else 0]); s.busy = max(0, s.busy - 1); return st
        assert cdb[1] == 0x24 and cdb[2] == 6 and cdb[3] in (0, 2), 'only "set address" and "read" may ever be sent'
        if cdb[3] == 0: s.addr, s.len = struct.unpack('>II', s.args); s.busy = 1; return b''
        assert direction == U.WinScsi.DATA_IN and length == s.len
        if s.addr % 4: return bytes([0x14, 0xC7]) * (length // 2)          # what the camera does
        return bytes(s.byte(s.addr + i) for i in range(length))


m = Mock(); cam = U.K5(m)
for a, k in ((0x10000000, 0x1234), (0x10010347, 9), (0x10010001, 1), (0x10010003, 0x2003), (0xC0001002, 6)):
    ok(cam.read(a, k) == bytes(m.byte(a + i) for i in range(k)), 'read %#x' % a)
for c in (1, 3, 4, 255):
    try: cam.command(6, c, 0); ok(False, 'command %d was sent' % c)
    except U.CameraError: ok(True)
ok(all(c[1] != 0x24 or c[3] in (0, 2) for c in m.log))
for a, k in ((0, 4), (0x109FFFFC, 8), (0xDFFFFFFC, 8), (0x6A000000, 4), (0x808FFFFC, 8), (0x10000000, 0)):
    try: cam.read(a, k); ok(False, 'range %#x allowed' % a)
    except U.CameraError: ok(True)

# match.py: code with moved addresses is found, other code is not
rnd = np.random.default_rng(1); a = rnd.integers(0x0100, 0x8FFF, 5000).astype(np.uint16)
a[1003] = 0x9F8C; a[1010] = 0xD123; a[1020] = 0x9B45
b = np.concatenate([rnd.integers(0x0100, 0x8FFF, 777).astype(np.uint16), a]); b[777 + 1004] ^= 0x55; b[777 + 1005] ^= 0x1234; b[777 + 1010] ^= 0x2F; b[777 + 1020] ^= 0x30; b[777 + 1021] ^= 9
ok(M.match(a, b, M.BASE + 2000) == (64, [M.BASE + 2 * 1777]))
b[777 + 1000:777 + 1064] = 1; ok(M.match(a, b, M.BASE + 2000)[1] == [])

try:
    if not os.environ.get('K5_FW'): raise ImportError('K5_FW is not set')
    import fremu
except ImportError as e:
    print('emulator part skipped:', e)
else:
    from k5mod import firmware
    img = firmware.decrypt(firmware.read_official(os.environ['K5_FW']))
    img = bytes(img)
    for old, new in ((0, 1), (1, 2), (2, 3), (3, 0)):                       # the stock magnifier button: off 2x 4x 6x off
        e = fremu.Emu(img); e.R('r8', 0xC0100000); e.R('r11', 3); e.wr(0xC0100336, 2, old)
        e.run(0x10358704, {0x10358718}); ok(e.R('r0') == new, 'zoom %d -> %d' % (old, e.R('r0')))
    for n_ in (0, 1, 15, 16, 31, 33):                                       # lsl r1,r4; also in the delay slot of ret:d
        for code, stop in ((b'\xB6\x14', 0x10000002), (b'\x9F\x20\xB6\x14', 0x10000100)):
            e = fremu.Emu(code + bytes(32)); e.R('r4', 0x80000003); e.R('r1', n_); e.R('rp', 0x10000100); e.run(0x10000000, {stop})
            ok(e.R('r4') == 0x80000003 << (n_ & 31) & 0xFFFFFFFF, 'lsl by %d' % n_)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, 'k5_dec.bin')
        with open(p, 'wb') as f: f.write(img)
        t = subprocess.run([sys.executable, os.path.join(ROOT, 'research', 'frdis.py'), p, '0x10358704', '3'], capture_output=True, text=True).stdout
    ok('lduh @(r13, r8), r12' in t, t)
    ok(M.match(*(np.frombuffer(img[:0xA00000], '>u2'),) * 2, 0x10358648) == (64, [0x10358648]))
print(n, 'checks passed')
