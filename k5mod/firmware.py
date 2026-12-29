"""Load the official K-5 1.16 firmware (or K-5 II / K-5 IIs 1.07), patch it safely, and write a flashable image.

Nothing from the Ricoh firmware is stored in this repository: every patch is applied to the
user's own copy and checked byte for byte against what the original is expected to contain.

Update file layout (fwdc209b.bin, 0xA80000 bytes): main Fujitsu FR image at file offset 0 (loaded at
0x10000000, 0xA00000 bytes; the first 0x100 bytes are a clear-text header), second image at 0xA00000.
Each image's 32-bit big-endian word sum must be 0; the main image's correction word sits at 0xFC.
The K-5 II / IIs files have a third image at 0xA80000. Only the main image is ever changed. What differs between
the cameras is in target.py.
"""
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import zipfile

import numpy as np

from . import target

# The (de)obfuscation is done by the separate GPL-2.0 program pfwcrypt/pfwcrypt.py, run as a subprocess on files.
# It is deliberately not imported, so the two remain separate programs (see NOTICE.md).
PFWCRYPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'pfwcrypt', 'pfwcrypt.py')

BASE = 0x10000000
MAIN = 0xA00000
IMAGES = (0, 0xA00000, 0xA80000, 0xAC0000)     # borders of the images; the K-5 has only the first two
# sha256 of the official K-5 firmware 1.16 update file (fwdc209b.bin from Ricoh's k5_v116m.zip)
K5_116_SHA256 = target.MODELS['k5'].sha256
BOOT = (0x0F0000, 0x100000)  # flash-writer block: never patched


def transform(data):
    """Run pfwcrypt on a byte string and return the result (the transform is its own inverse)."""
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, 'in.bin'), os.path.join(d, 'out.bin')
        with open(src, 'wb') as f:
            f.write(bytes(data))
        r = subprocess.run([sys.executable, '-I', PFWCRYPT, src, dst], capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit('pfwcrypt failed: ' + (r.stderr.strip() or r.stdout.strip()))
        with open(dst, 'rb') as f:
            return bytearray(f.read())


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def identify(enc):
    """-> target.Model of an official update file, or None"""
    s = sha256(enc)
    return next((m for m in target.MODELS.values() if m.sha256 == s), None)


def read_official(path):
    """Return the obfuscated official update file from a .bin or the Ricoh .zip."""
    if str(path).lower().endswith('.zip'):
        with zipfile.ZipFile(path) as z:
            fw = tuple(m.fw for m in target.MODELS.values())
            names = [n for n in z.namelist() if n.lower().endswith(fw)]
            if not names:
                raise SystemExit(f'{path}: no {" / ".join(fw)} inside')
            data = z.read(names[0])
    else:
        data = open(path, 'rb').read()
    if not identify(data):
        raise SystemExit(f'{path}: this is not the official K-5 firmware 1.16 (fwdc209b.bin) or K-5 II / IIs 1.07. '
                         'Download k5_v116m.zip from Ricoh Imaging and pass it (or the .bin inside).')
    return data


def wsum(img, lo=0, hi=MAIN):
    return int(np.frombuffer(bytes(img[lo:hi]), '>u4').astype(np.uint64).sum()) & 0xffffffff


def sums_ok(img):
    return all(wsum(img, a, b) == 0 for a, b in zip(IMAGES, IMAGES[1:]) if a < len(img))


def decrypt(enc):
    img = transform(enc)
    m = model_of(img)
    assert len(img) == m.size and sums_ok(img), 'decrypted image fails its checksum'
    assert b'Version ' + m.version.encode() in bytes(img[0x60:0x80])
    return img


def model_of(img):
    """-> target.Model of a decrypted image, from the model code in its header"""
    return next(m for m in target.MODELS.values() if m.model_id == struct.unpack_from('>I', img, 0x10)[0])


class Image:
    """A decrypted firmware image with checked patching."""

    def __init__(self, dec):
        self.model = model_of(dec)
        self.ref = bytes(dec)
        self.m = bytearray(dec)

    @staticmethod
    def off(a):
        return a - BASE if a >= BASE else a

    def orig(self, a, n):
        o = self.off(a)
        return self.ref[o:o + n]

    def put(self, a, old, new):
        """Replace bytes at address a; refuses unless the current bytes are exactly `old`."""
        o = self.off(a)
        assert len(old) == len(new)
        if o < BOOT[1] and o + len(new) > BOOT[0]:
            raise AssertionError(f'{a:#x}: refusing to patch the flash-writer block')
        if not o + len(new) <= MAIN:
            raise AssertionError(f'{a:#x}: outside the main image')
        cur = bytes(self.m[o:o + len(old)])
        if cur != old:
            raise AssertionError(f'{a:#x}: expected {old.hex()[:48]} found {cur.hex()[:48]}')
        self.m[o:o + len(new)] = new

    def put_free(self, a, code):
        """Write code into an area that must be unused (0xFF) in the original."""
        self.put(a, b'\xff' * len(code), code)

    def assert_free(self, a, n):
        assert self.orig(a, n) == b'\xff' * n, f'{a:#x}+{n:#x} is not free in this firmware'

    def finish(self):
        """Fix the main-image checksum and return the obfuscated, flashable update file."""
        at = self.model.cksum_word
        old = struct.unpack_from('>I', self.m, at)[0]
        assert at == 0xFC or old == 0xFFFFFFFF, 'the correction word is in use'
        struct.pack_into('>I', self.m, at, (old - wsum(self.m)) & 0xffffffff)
        assert sums_ok(self.m) and self.m[MAIN:] == self.ref[MAIN:]
        enc = transform(self.m)
        assert len(enc) == self.model.size
        assert transform(enc) == self.m, 'round trip failed'
        return bytes(enc)

    def changed_regions(self):
        d = np.flatnonzero(np.frombuffer(self.ref, np.uint8) != np.frombuffer(bytes(self.m), np.uint8))
        rg = []
        for x in d:
            if rg and x <= rg[-1][1] + 4:
                rg[-1][1] = x
            else:
                rg.append([x, x])
        return len(d), [(BASE + a, BASE + b) for a, b in rg]
