#!/usr/bin/env python3
"""Build a modified Pentax K-5 (original K-5, not K-5 II / K-5 IIs) firmware 1.16 from the official update file.

    python build.py --fw k5_v116m.zip                 # all features -> build/fwdc209b.bin
    python build.py --fw fwdc209b.bin --only loupe
    python build.py --list

The output must not be redistributed: it contains Ricoh's firmware.
"""
import argparse
import os

from k5mod import loupe, lvfocal, shotcount, zoom6
from k5mod.firmware import FW_NAME, Image, decrypt, read_official, sha256

FEATURES = {
    'zoom6':   'Live View magnifier starts at 6x (6x, 4x, 2x, off)',
    'loupe':   'focus frame shown and movable in MF in Live View; the magnifier opens at the frame',
    'shotcount': 'shutter count after the version on the MENU-at-power-on screen ("VER:1.16 12345")',
    'lvfocal': 'focal length in Live View, bottom left ("43mm"; SR focal length for lenses without data)',
}


def p_zoom6(img):
    zoom6.apply(img)


def p_loupe(img):
    loupe.apply(img)


def p_shotcount(img):
    shotcount.apply(img)


def p_lvfocal(img):
    lvfocal.apply(img)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--fw', help='official k5_v116m.zip or the fwdc209b.bin inside it')
    ap.add_argument('--out', default=os.path.join('build', FW_NAME), help='output file (default build/fwdc209b.bin)')
    ap.add_argument('--only', help='comma-separated feature list (default: all)')
    ap.add_argument('--skip', help='comma-separated features to leave out')
    ap.add_argument('--list', action='store_true', help='list features and exit')
    a = ap.parse_args()
    if a.list:
        for k, v in FEATURES.items():
            print(f'{k:10} {v}')
        return
    if not a.fw:
        ap.error('--fw is required (official k5_v116m.zip or fwdc209b.bin)')
    feats = list(FEATURES) if not a.only else [f.strip() for f in a.only.split(',') if f.strip()]
    if a.skip:
        feats = [f for f in feats if f not in {s.strip() for s in a.skip.split(',')}]
    bad = [f for f in feats if f not in FEATURES]
    if bad:
        ap.error(f'unknown feature(s): {", ".join(bad)} (see --list)')
    if not feats:
        ap.error('no features selected')

    img = Image(decrypt(read_official(a.fw)))
    for f in FEATURES:                  # fixed order, independent of the command line
        if f in feats:
            globals()['p_' + f](img)
            print('  +', f)
    out = img.finish()
    n, regions = img.changed_regions()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    open(a.out, 'wb').write(out)
    print(f'{a.out}: {len(out):#x} bytes, {n} bytes changed in {len(regions)} regions')
    print('sha256', sha256(out))
    print('Do not share this file: it contains Ricoh firmware.')


if __name__ == '__main__':
    main()
