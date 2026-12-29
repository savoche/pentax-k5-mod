#!/usr/bin/env python3
"""Disassemble Fujitsu FR code (PRIME II bodies). Usage: frdis.py IMAGE_dec.bin ADDRESS [COUNT]

Needs pypcode with the FR processor files added; see research/README.md."""
import sys

import pypcode

BASE = 0x10000000


def context():
    for a in pypcode.Arch.enumerate():
        for lang in a.languages:
            if lang.id == 'Fujitsu:BE:32:FR8n': return pypcode.Context(lang)
    sys.exit('the FR processor files are not installed in pypcode: see research/README.md')


def lines(img, addr, count, ctx=None):
    """[(address, bytes, text)]"""
    ctx = ctx or context(); out = []
    while len(out) < count:
        o = addr - BASE
        d = ctx.disassemble(img[o:o + 64], addr, 0, 0).instructions      # a bounded buffer
        if not d: out.append((addr, img[o:o + 2], '.half')); addr += 2; continue
        for i in d[:count - len(out)]:
            out.append((i.addr.offset, img[i.addr.offset - BASE:][:i.length], (i.mnem + ' ' + i.body).strip())); addr = i.addr.offset + i.length
    return out


if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit(__doc__)
    for a, b, t in lines(open(sys.argv[1], 'rb').read(), int(sys.argv[2], 0), int(sys.argv[3], 0) if len(sys.argv) > 3 else 40):
        print('%08x  %-14s %s' % (a, b.hex(), t))
