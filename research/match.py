#!/usr/bin/env python3
"""Find K-5 1.16 code addresses in the firmware of a relative (or any two PRIME II images).

  python research/match.py A_dec.bin B_dec.bin                 every address used in k5mod/
  python research/match.py A_dec.bin B_dec.bin 0x10358648 ...  these addresses

Takes the halfwords after each address in A, masks what moves between versions (ldi:32 / ldi:20 immediates,
relative calls and branches) and looks for the same pattern in B. It starts with a long window and shortens it
until something is found. One hit is a good candidate, not proof: compare the disassembly before you use it.
Decrypt the update files first with pfwcrypt/pfwcrypt.py. Needs numpy."""
import glob
import os
import re
import sys

import numpy as np

BASE, END = 0x10000000, 0x109FFFFF


def pattern(h, i, n):
    """[(offset, mask, value)] in halfwords, instruction by instruction from index i"""
    p, k = [], 0
    while k < n:
        w = int(h[i + k])
        if w & 0xFFF0 == 0x9F80: p.append((k, 0xFFFF, w)); k += 3; continue        # ldi:32 #imm,Ri
        if w & 0xFF00 == 0x9B00: p.append((k, 0xFF0F, w & 0xFF0F)); k += 2; continue   # ldi:20 #imm,Ri
        if w >> 12 == 0xD: p.append((k, 0xF800, w & 0xF800)); k += 1; continue      # call label
        if w >> 12 in (0xE, 0xF): p.append((k, 0xFF00, w & 0xFF00)); k += 1; continue  # branches
        p.append((k, 0xFFFF, w)); k += 1
    return p


def find(h, p):
    n = len(h) - p[-1][0]
    p = sorted(p, key=lambda x: -bin(x[1]).count('1'))
    c = np.flatnonzero((h[p[0][0]:p[0][0] + n] & p[0][1]) == p[0][2])
    for k, m, v in p[1:]:
        c = c[(h[c + k] & m) == v]
    return c


def match(a, b, addr):
    """-> (window length in halfwords, [addresses in b])"""
    for n in (64, 40, 24, 16, 10):
        c = find(b, pattern(a, (addr - BASE) // 2, n))
        if len(c): return n, [BASE + 2 * int(x) for x in c]
    return 0, []


def main(argv):
    if len(argv) < 2: sys.exit(__doc__)
    a, b = (np.frombuffer(open(f, 'rb').read()[:0xA00000], '>u2').astype(np.uint16) for f in argv[:2])
    if len(argv) > 2: addrs = [int(x, 0) for x in argv[2:]]
    else:
        src = ''.join(open(f, encoding='utf-8').read() for f in glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'k5mod', '*.py')))
        addrs = sorted({int(x, 16) for x in re.findall(r'0x10[0-9A-Fa-f]{6}\b', src)})
    addrs = [x for x in addrs if BASE <= x < END - 0x100 and not x & 1]
    one = 0
    for x in addrs:
        if (a[(x - BASE) // 2:][:16] == 0xFFFF).all(): print('%#x  free space in A' % x); continue
        n, c = match(a, b, x); one += len(c) == 1
        print('%#x  ' % x + ('not found' if not c else ('%#x (%+#x), window %d' % (c[0], c[0] - x, n)) if len(c) == 1 else '%d places, window %d' % (len(c), n)))
    print('%d of %d found in exactly one place' % (one, len(addrs)))


if __name__ == '__main__': main(sys.argv[1:])
