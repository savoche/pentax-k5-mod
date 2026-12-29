#!/usr/bin/env python3
"""k5usb: read the memory of a Pentax K-5 (firmware 1.16) over USB. Read only. Windows.

Camera: USB Connection = MSC, SD card inserted. Switch it on, then plug in the cable. Run from a command prompt
opened as administrator (Windows needs that for SCSI pass-through). Python 3.8 or newer, nothing to install.

    python k5usb.py list                                  find the camera
    python k5usb.py selftest                              header and a few known bytes
    python k5usb.py read 0x10000024 0x30                  hex dump
    python k5usb.py read 0x10000000 0x100000 -o rom.bin   to a file
    python k5usb.py pools                                 the firmware's heap pools
    python k5usb.py probe                                 which read sizes work

It uses the camera's vendor SCSI commands, the ones pkTriggerCord uses for its "download". Protocol, other models
and the memory map: docs/porting.md. The camera does not check addresses, and the same command group can also change
memory: this tool has no code path for that, and tests/test_research.py checks it."""
import argparse
import ctypes
import os
import struct
import sys
import time

# Allowed by default. Reading an unmapped address could hang the camera (take the battery out to recover);
# --any-address lifts this.
SAFE_RANGES = [
    (0x10000000, 0x10A00000),   # main firmware image (flash; the code runs from here)
    (0xC0000000, 0xE0000000),   # SDRAM: .data / .bss from 0xC0004590, heap pools 1 and 2 from 0xC0900000
    (0x80200000, 0x80900000),   # heap pools 3 to 5
]
BLOCK = 0x1000                  # 0x1F0 to 0x1000 bytes per read all came back right (the K-3 fails from 0x200)
# A read that starts at an address not divisible by 4 comes back shifted, so read() always fetches whole words.

GROUP_DOWNLOAD, CMD_SET, CMD_READ = 0x06, 0x00, 0x02

# (name, address, expected hex, what) in K-5 1.16
SAMPLES = [
    ('version', 0x1000005c, '4b2d350056657273696f6e20312e3136', 'text'),
    ('reset',   0x100f04ae, '9f8f6a01700087109f80', 'code'),
    ('vendor',  0x10795fec, '002426494f', 'table'),
]


class CameraError(Exception):
    pass


# --------------------------------------------------------------------------- transport (Windows)

class WinScsi:
    """SCSI pass-through to one Windows device path (\\\\.\\E: or \\\\.\\PhysicalDrive2)."""

    IOCTL_SCSI_PASS_THROUGH_DIRECT = 0x4D014
    IOCTL_STORAGE_QUERY_PROPERTY = 0x2D1400
    DATA_OUT, DATA_IN, DATA_NONE = 0, 1, 2

    def __init__(self, path):
        if os.name != 'nt':
            raise CameraError('the USB transport only works on Windows')
        from ctypes import wintypes
        self.k32 = ctypes.WinDLL('kernel32', use_last_error=True)
        k = self.k32
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k.DeviceIoControl.restype = wintypes.BOOL
        k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                      ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                      ctypes.c_void_p]
        k.VirtualAlloc.restype = ctypes.c_void_p
        k.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        self.path = path
        GENERIC_READ, GENERIC_WRITE = 0x80000000, 0x40000000
        h = k.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, 3, None, 3, 0, None)   # share r/w, OPEN_EXISTING
        if h in (None, ctypes.c_void_p(-1).value):
            err = ctypes.get_last_error()
            hint = ' (run the command prompt as administrator)' if err == 5 else ''
            raise CameraError(f'cannot open {path}: Windows error {err}{hint}')
        self.h = h
        # page-aligned transfer buffer (satisfies any adapter alignment mask)
        self.buf = k.VirtualAlloc(None, 0x10000, 0x3000, 0x04)
        if not self.buf:
            raise CameraError('VirtualAlloc failed')

        class SPTD(ctypes.Structure):
            _fields_ = [('Length', ctypes.c_ushort), ('ScsiStatus', ctypes.c_ubyte), ('PathId', ctypes.c_ubyte),
                        ('TargetId', ctypes.c_ubyte), ('Lun', ctypes.c_ubyte), ('CdbLength', ctypes.c_ubyte),
                        ('SenseInfoLength', ctypes.c_ubyte), ('DataIn', ctypes.c_ubyte),
                        ('DataTransferLength', ctypes.c_ulong), ('TimeOutValue', ctypes.c_ulong),
                        ('DataBuffer', ctypes.c_void_p), ('SenseInfoOffset', ctypes.c_ulong),
                        ('Cdb', ctypes.c_ubyte * 16)]

        class SPTDWB(ctypes.Structure):
            _fields_ = [('sptd', SPTD), ('Filler', ctypes.c_ulong), ('Sense', ctypes.c_ubyte * 32)]
        self.SPTDWB = SPTDWB

    def close(self):
        self.k32.CloseHandle(self.h)

    def query_ids(self):
        """(vendor, product) from IOCTL_STORAGE_QUERY_PROPERTY, as pkTriggerCord checks them."""
        from ctypes import wintypes
        q = (ctypes.c_ubyte * 12)()                 # PropertyId=0, QueryType=0
        out = (ctypes.c_ubyte * 512)()
        n = wintypes.DWORD()
        if not self.k32.DeviceIoControl(self.h, self.IOCTL_STORAGE_QUERY_PROPERTY, q, 12, out, 512,
                                        ctypes.byref(n), None):
            return '', ''
        raw = bytes(out)

        def s(off):
            if not off or off >= len(raw):
                return ''
            return raw[off:raw.index(b'\0', off)].decode('ascii', 'replace').strip()
        vo, po = struct.unpack_from('<II', raw, 12)
        return s(vo), s(po)

    def xfer(self, cdb, direction, data=b'', length=0):
        w = self.SPTDWB()
        w.sptd.Length = ctypes.sizeof(w.sptd)
        w.sptd.CdbLength = len(cdb)
        w.sptd.SenseInfoLength = 32
        w.sptd.SenseInfoOffset = self.SPTDWB.Sense.offset
        w.sptd.TimeOutValue = 10
        # no-data commands go out as DATA_OUT with length 0, as pkTriggerCord sends them
        w.sptd.DataIn = self.DATA_OUT if direction == self.DATA_NONE else direction
        if direction == self.DATA_OUT:
            ctypes.memmove(self.buf, data, len(data))
            length = len(data)
        w.sptd.DataTransferLength = length
        w.sptd.DataBuffer = self.buf if length else None
        for i, b in enumerate(cdb):
            w.sptd.Cdb[i] = b
        from ctypes import wintypes
        n = wintypes.DWORD()
        ok = self.k32.DeviceIoControl(self.h, self.IOCTL_SCSI_PASS_THROUGH_DIRECT, ctypes.byref(w),
                                      ctypes.sizeof(w), ctypes.byref(w), ctypes.sizeof(w), ctypes.byref(n), None)
        if not ok:
            raise CameraError(f'DeviceIoControl failed: Windows error {ctypes.get_last_error()}')
        if w.sptd.ScsiStatus:
            raise CameraError(f'SCSI status {w.sptd.ScsiStatus:#x}, sense {bytes(w.Sense)[:18].hex()}')
        if direction == self.DATA_IN:
            got = w.sptd.DataTransferLength
            return ctypes.string_at(self.buf, got)
        return b''


def candidate_paths():
    paths = [f'\\\\.\\{c}:' for c in 'DEFGHIJKLMNOPQRSTUVWXYZ']
    paths += [f'\\\\.\\PhysicalDrive{i}' for i in range(16)]
    return paths


def find_cameras():
    found = []
    for p in candidate_paths():
        try:
            t = WinScsi(p)
        except CameraError:
            continue
        try:
            v, pr = t.query_ids()
        finally:
            t.close()
        if v.upper() in ('PENTAX', 'RICOHIMG') or 'DIGITAL_CAMERA' in pr.upper():
            found.append((p, v, pr))
    return found

# --------------------------------------------------------------------------- protocol

class K5:
    def __init__(self, t):
        self.t = t

    def write_args(self, *words):
        data = b''.join(struct.pack('>I', w & 0xffffffff) for w in words)
        cdb = bytes([0xF0, 0x4F, 0, 0, len(data) & 0xff, len(data) >> 8, 0, 0])
        self.t.xfer(cdb, WinScsi.DATA_OUT, data)

    def command(self, group, cmd, argbytes):
        if group == GROUP_DOWNLOAD and cmd not in (CMD_SET, CMD_READ):
            raise CameraError('only "set address" and "read" are allowed')
        self.t.xfer(bytes([0xF0, 0x24, group, cmd, argbytes, 0, 0, 0]), WinScsi.DATA_NONE)

    def status(self):
        s = self.t.xfer(bytes([0xF0, 0x26, 0, 0, 0, 0, 0, 0]), WinScsi.DATA_IN, length=8)
        return s.ljust(8, b'\0')

    def wait(self, timeout=3.0):
        t0 = time.time()
        while True:
            s = self.status()
            if s[7] != 0x01:
                return s
            if time.time() - t0 > timeout:
                raise CameraError('camera stays busy')
            time.sleep(0.02)

    def read_block(self, addr, n):
        self.write_args(addr, n)
        self.command(GROUP_DOWNLOAD, CMD_SET, 8)
        s = self.wait()
        if s[7]:
            raise CameraError(f'set address: camera error {s[7]:#x} (status {s.hex()})')
        data = self.t.xfer(bytes([0xF0, 0x24, GROUP_DOWNLOAD, CMD_READ, 0, 0, 0, 0]), WinScsi.DATA_IN, length=n)
        s = self.wait()
        if s[7]:
            raise CameraError(f'read: camera error {s[7]:#x} (status {s.hex()})')
        return data

    def read(self, addr, n, progress=False, any_address=False, block=BLOCK):
        check_range(addr, n, any_address)
        a0 = addr & ~3
        n0 = (addr + n + 3 & ~3) - a0
        if (a0, n0) != (addr, n):
            return self.read(a0, n0, progress, any_address, block)[addr - a0:addr - a0 + n]
        out = bytearray()
        while len(out) < n:
            a = addr + len(out)
            blk = min(block, n - len(out))
            for attempt in range(3):
                try:
                    d = self.read_block(a, blk)
                    break
                except CameraError:
                    if attempt == 2:
                        raise
                    time.sleep(0.2)
            if not d:
                raise CameraError(f'{a:#x}: camera returned no data')
            out += d
            if progress and n > block:
                print(f'\r  {len(out) * 100 // n:3d}%  {a:#010x}', end='', file=sys.stderr, flush=True)
        if progress and n > block:
            print(file=sys.stderr)
        return bytes(out[:n])


def check_range(addr, n, any_address):
    if n <= 0:
        raise CameraError('length must be > 0')
    if any_address:
        return
    for lo, hi in SAFE_RANGES:
        if lo <= addr and addr + n <= hi:
            return
    raise CameraError(f'{addr:#x}+{n:#x} is outside the known-safe ranges '
                      + ', '.join(f'{lo:#x}-{hi:#x}' for lo, hi in SAFE_RANGES)
                      + ' (use --any-address only if you know the area is mapped)')


def hexdump(data, addr):
    for i in range(0, len(data), 16):
        row = data[i:i + 16]
        asc = ''.join(chr(b) if 32 <= b < 127 else '.' for b in row)
        print(f'{addr + i:08x}  {row.hex(" ")}  {asc}')


def num(s):
    return int(s, 0)


def open_camera(args):
    if args.device:
        path = args.device
    else:
        cams = find_cameras()
        if not cams:
            raise CameraError('no Pentax camera found (USB mode MSC, card inserted, administrator prompt?)')
        path = cams[0][0]
    return K5(WinScsi(path)), path


def cmd_list(args):
    cams = find_cameras()
    if not cams:
        print('no camera found')
    for p, v, pr in cams:
        print(f'{p:24} {v!r} {pr!r}')


def check_samples(cam, samples):
    ok = True
    for name, a, exp, what in samples:
        got = cam.read(a, len(exp) // 2).hex()
        good = got == exp
        ok &= good
        print(f'  {name:8} {a:#010x}  {"OK  " if good else "DIFF"} {what:5}  {got}' + ('' if good else f'  (expected {exp})'))
    return ok


def cmd_selftest(args):
    cam, path = open_camera(args)
    print('camera at', path)
    h = cam.read(0x10000024, 0x30)
    v = cam.read(0x1000005c, 0x14)
    print('  header :', h.split(b'\0')[0].decode('ascii', 'replace'))
    print('  model  :', v.split(b'\0')[0].decode('ascii', 'replace'), '|', v[4:16].decode('ascii', 'replace'))
    ok = check_samples(cam, SAMPLES)
    print('selftest', 'passed' if ok else 'FAILED (the samples are for the K-5 with 1.16)')
    return 0 if ok else 1


def cmd_read(args):
    cam, _ = open_camera(args)
    data = cam.read(args.addr, args.len, progress=True, any_address=args.any_address)
    if args.out:
        open(args.out, 'wb').write(data)
        print(f'{len(data)} bytes -> {args.out}')
    else:
        hexdump(data, args.addr)


POOLS = 0xC000A06C          # pool manager (0x101F509A): 8 entries of 0x14 bytes {u8 used, ..., lo @+4, hi @+8, id @+0xC}


def read_pools(cam):
    raw = cam.read(POOLS, 8 * 0x14)
    out = []
    for i in range(8):
        e = raw[i * 0x14:(i + 1) * 0x14]
        used, lo, hi, pid = e[0], *struct.unpack('>III', e[4:16])
        out.append((i, used, lo, hi, pid))
    return out


def cmd_pools(args):
    cam, _ = open_camera(args)
    for i, used, lo, hi, pid in read_pools(cam):
        print(f'  pool {i}: used {used}  {lo:#010x} .. {hi:#010x}  ({(hi - lo + 1) / 1048576:7.2f} MiB)  id {pid:#x}')


def cmd_probe(args):
    cam, _ = open_camera(args)
    ref = cam.read(0x10000000, 0x1000, block=0x100)          # small blocks: the reference
    for n in (0x1F0, 0x1FC, 0x200, 0x400, 0x1000):
        try:
            d = cam.read_block(0x10000000, n)
        except CameraError as e:
            print(f'  {n:#06x}: error {e}')
            continue
        same = d == ref[:n]
        print(f'  {n:#06x}: {len(d)} bytes, {"matches" if same else "DIFFERS (zeros?)" if not any(d) else "DIFFERS"}')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--device', help=r'device path, e.g. \\.\E: (default: the first Pentax found)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    for name, fn in (('list', cmd_list), ('selftest', cmd_selftest), ('pools', cmd_pools), ('probe', cmd_probe)):
        sub.add_parser(name).set_defaults(fn=fn)
    r = sub.add_parser('read')
    r.add_argument('addr', type=num)
    r.add_argument('len', type=num)
    r.add_argument('-o', '--out')
    r.add_argument('--any-address', action='store_true')
    r.set_defaults(fn=cmd_read)
    args = ap.parse_args(argv)
    try:
        return args.fn(args) or 0
    except CameraError as e:
        print('error:', e, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
