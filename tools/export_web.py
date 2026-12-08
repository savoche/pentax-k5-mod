#!/usr/bin/env python3
"""Export the patch set for the browser builder (docs/builder/).

    python tools/export_web.py --fw k5_v116m.zip

Runs every feature of build.py on the official firmware and records each write as
(address, check, new bytes). The check is the original bytes for short sites (FR instructions, as the
Python builder already contains), "free" for unused 0xFF areas, or a sha256 for longer original regions,
so no Ricoh code ends up in the manifest. The result is written into docs/builder/index.html between the
MANIFEST markers. The page reproduces build.py byte for byte (checked by tests/test_web_builder.py).
"""
import argparse
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build as B                                                       # noqa: E402
from k5mod.firmware import BASE, Image, K5_116_SHA256, decrypt, read_official   # noqa: E402

PAGE = os.path.join(ROOT, 'docs', 'builder', 'index.html')
SHORT = 8


class Recorder(Image):
    def __init__(self, dec):
        super().__init__(dec)
        self.ops = []

    def put(self, a, old, new):
        super().put(a, old, new)
        o = self.off(a)
        if old == b'\xff' * len(old):
            chk = {'free': len(old)}
        elif len(old) <= SHORT:
            chk = {'old': old.hex()}
        else:
            chk = {'sha': hashlib.sha256(old).hexdigest(), 'len': len(old)}
        self.ops.append(dict(a=BASE + o, new=new.hex(), **chk))


def record(dec, fn):
    r = Recorder(dec)
    fn(r)
    return r.ops


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--fw', required=True, help='official k5_v116m.zip or fwdc209b.bin')
    ap.add_argument('--out', default=PAGE)
    a = ap.parse_args()
    dec = bytes(decrypt(read_official(a.fw)))
    feats = [{'id': k, 'desc': d, 'ops': record(dec, getattr(B, 'p_' + k))} for k, d in B.FEATURES.items()]
    man = {'fw_sha256': K5_116_SHA256, 'features': feats, 'order': list(B.FEATURES)}
    js = json.dumps(man, separators=(',', ':'))
    page = open(a.out, encoding='utf-8').read()
    s, e = '/*MANIFEST*/', '/*END*/'
    i, j = page.index(s) + len(s), page.index(e)
    open(a.out, 'w', encoding='utf-8', newline='\n').write(page[:i] + js + page[j:])
    print(f'{a.out}: manifest {len(js)} bytes, {sum(len(f["ops"]) for f in feats)} ops')


if __name__ == '__main__':
    main()
