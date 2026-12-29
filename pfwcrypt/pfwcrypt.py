# SPDX-License-Identifier: GPL-2.0-only
#
# Pentax firmware (de)obfuscation for the K-5 generation (Fujitsu FR CPU, PRIME II): big-endian XOR keystream,
# the same transform in both directions. Python reimplementation of the algorithm in pfwtool
# (https://github.com/twang2218/pentax-firmware-tool, Tao Wang, building on work by MooseV2, svenpeter42 and
# bootcoder): the same 32-word key derived from a 16-byte IV and decremented per 0x80-byte block, applied to
# big-endian words. Because it follows pfwtool's algorithm, this file is licensed under the GNU General Public
# License version 2, not under the license of the rest of this repository. See NOTICE.md and COPYING here.
#
# This is a separate, stand-alone program. The rest of the repository does not import it; the builder only runs
# it as a subprocess on files.
#
# Usage:  python pfwcrypt.py <in.bin> <out.bin>      (the transform is its own inverse)
import struct
import sys

try:
    import numpy as np
except ImportError:          # pure-Python fallback below (slower)
    np = None

M = 0xFFFFFFFF
BLOCK = 0x80


def _key_of(iv):
    t0 = (iv[0] + (~iv[2] & M)) & M
    t1 = (iv[1] + (~iv[3] & M)) & M
    tmp = (t0, t1, ~t0 & M, ~t1 & M)
    k = [0] * 32
    for i in range(4):
        for j in range(4):
            k[i + 8 * j] = (tmp[i] + iv[j] - 1) & M
            k[i + 8 * j + 4] = (tmp[i] - iv[j] - 1) & M
    return k


def _xor_region(buf, base, iv_off, start, length):
    assert start % 4 == 0 and length % BLOCK == 0
    key = _key_of(struct.unpack_from('>4I', buf, base + iv_off))
    nblk = length // BLOCK
    p = base + start
    if np is None:
        for b in range(nblk):
            off = b * BLOCK + start
            words = struct.unpack_from('>32I', buf, p)
            struct.pack_into('>32I', buf, p, *[w ^ ((k - off) & M) for w, k in zip(words, key)])
            p += BLOCK
        return
    key = np.array(key, dtype=np.uint64)
    offs = (np.arange(nblk, dtype=np.uint64) * BLOCK + start)[:, None]
    ks = ((key[None, :] - offs) & M).astype('>u4')
    a = np.frombuffer(bytes(buf[p:p + length]), '>u4').reshape(nblk, 32)
    buf[p:p + length] = (a ^ ks).astype('>u4').tobytes()     # ufunc results are native-endian


def regions(n):
    """(base, iv offset, start, length) of each obfuscated image in an update file of n bytes."""
    if n not in (0xA80000, 0xAC0000):
        raise ValueError(f'unexpected size {n:#x} (K-5 generation update files are 0xA80000 or 0xAC0000 bytes)')
    r = [(0, 0, 0x100, 0xA00000 - 0x100),          # main FR image, header 0..0xFF in clear
         (0xA00000, 0, 0x80, 0x80000 - 0x80)]      # second image
    if n == 0xAC0000:
        r.append((0xA80000, 0x3FF80, 0, 0x3FF80))
    return r


def transform(data):
    """Obfuscate or deobfuscate a K-5 generation firmware image (the operation is its own inverse)."""
    buf = bytearray(data)
    if b'Version ' not in buf[0x58:0x80]:           # after the model name: 0x60 for the K-5, 0x63 for the K-5 II
        raise ValueError('not a K-5 generation Pentax firmware image (no "Version " in the header)')
    for base, iv, start, length in regions(len(buf)):
        _xor_region(buf, base, iv, start, length)
    return buf


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('usage: python pfwcrypt.py <in.bin> <out.bin>')
    out = transform(open(sys.argv[1], 'rb').read())
    open(sys.argv[2], 'wb').write(out)
    print('ok', hex(len(out)))
