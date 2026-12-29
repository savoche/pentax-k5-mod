#!/usr/bin/env python3
"""Build a modified Pentax K-5 firmware 1.16 from the official update file.

Also builds for the K-5 II 1.07 (fwdc216b.bin) and K-5 IIs 1.07 (fwdc218b.bin): EXPERIMENTAL, these builds have only
run in an emulator, never on a camera. The camera is recognised by the update file.

    python build.py --fw k5_v116m.zip                 # all features -> build/fwdc209b.bin
    python build.py --fw fwdc209b.bin --only loupe
    python build.py --fw k5_v116m.zip --lenses my_lenses.txt   # lensprofile with your lens list
    python build.py --list

The output must not be redistributed: it contains Ricoh's firmware.
"""
import argparse
import os

from k5mod import target
from k5mod.firmware import Image, decrypt, identify, read_official, sha256

FEATURES = {
    'zoom6':   'Live View magnifier starts at 6x (6x, 4x, 2x, off)',
    'loupe':   'focus frame shown and movable in MF in Live View; the magnifier opens at the frame',
    'shotcount': 'shutter count after the version on the MENU-at-power-on screen ("VER:1.16 12345")',
    'lvfocal': 'focal length in Live View, bottom left ("43mm"; SR focal length for lenses without data)',
    'lensprofile': 'lenses without contacts: aperture on the rear dial in Av/M, lens profiles (bin button), '
                   'FNumber and LensModel in EXIF (needs lvfocal; lens list with --lenses)',
    'focuszoom': 'instant review and playback zoom open at the focus point (LV AF frame or selected AF point)',
}
NEEDS = {'lensprofile': 'lvfocal'}


# Each p_<feature>(img, sel, lenses) applies one feature; sel = the selected features (lvfocal is built differently
# when lensprofile is selected), lenses = the lens list text for lensprofile. The modules are imported here and not at
# the top because they resolve their addresses at import, after target.select().
def p_zoom6(img, sel=(), lenses=''):
    from k5mod import zoom6
    zoom6.apply(img)


def p_loupe(img, sel=(), lenses=''):
    from k5mod import loupe
    loupe.apply(img)


def p_shotcount(img, sel=(), lenses=''):
    from k5mod import shotcount
    shotcount.apply(img)


def p_lvfocal(img, sel=(), lenses=''):
    from k5mod import lensprofile, lvfocal
    lvfocal.apply(img, lensprofile=lensprofile if 'lensprofile' in sel else None)


def p_lensprofile(img, sel=(), lenses=''):
    from k5mod import lensprofile, lvfocal
    lensprofile.apply(img, lenses, lbl=lvfocal.LP_CAVE)          # lvfocal's LBL is at the start of its cave


def p_focuszoom(img, sel=(), lenses=''):
    from k5mod import focuszoom
    focuszoom.apply(img)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--fw', help='official k5_v116m.zip or the fwdc209b.bin inside it; or the K-5 II / IIs file')
    ap.add_argument('--out', help='output file (default build/<name of the update file>)')
    ap.add_argument('--only', help='comma-separated feature list (default: all)')
    ap.add_argument('--skip', help='comma-separated features to leave out')
    ap.add_argument('--lenses', help='lens list for lensprofile (text file; see docs/lenses-example.txt)')
    ap.add_argument('--list', action='store_true', help='list features and exit')
    a = ap.parse_args()
    if a.list:
        for k, v in FEATURES.items():
            print(f'{k:10} {v}')
        return
    if not a.fw:
        ap.error('--fw is required (official k5_v116m.zip or fwdc209b.bin)')
    enc = read_official(a.fw)
    cam = identify(enc)
    target.select(cam.key)
    from k5mod import lensprofile
    out_path = a.out or os.path.join('build', cam.fw)
    print(f'{cam.name} {cam.version}')
    if cam.key != 'k5':
        print('  EXPERIMENTAL: never run on a camera, only in an emulator. Flashing it can brick the camera.')
    feats = list(FEATURES) if not a.only else [f.strip() for f in a.only.split(',') if f.strip()]
    if a.skip:
        feats = [f for f in feats if f not in {s.strip() for s in a.skip.split(',')}]
    bad = [f for f in feats if f not in FEATURES]
    if bad:
        ap.error(f'unknown feature(s): {", ".join(bad)} (see --list)')
    if not feats:
        ap.error('no features selected')
    for f, need in NEEDS.items():
        if f in feats and need not in feats:
            ap.error(f'{f} needs {need}')
    lenses = ''
    if a.lenses:
        if 'lensprofile' not in feats:
            ap.error('--lenses is for lensprofile, which is not selected')
        lenses = open(a.lenses, encoding='utf-8').read()
    if 'lensprofile' in feats:
        try:
            profs = lensprofile.parse(lenses)
        except lensprofile.LensListError as e:
            ap.error(f'lens list: {e}')
        print(f'  lens list: {len(profs)} lenses' + ('' if a.lenses else ' (no --lenses: aperture dial only)'))

    img = Image(decrypt(enc))
    for f in FEATURES:                  # fixed order, independent of the command line
        if f in feats:
            globals()['p_' + f](img, feats, lenses)
            print('  +', f)
    out = img.finish()
    n, regions = img.changed_regions()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    open(out_path, 'wb').write(out)
    print(f'{out_path}: {len(out):#x} bytes, {n} bytes changed in {len(regions)} regions')
    print('sha256', sha256(out))
    print('Do not share this file: it contains Ricoh firmware.')


if __name__ == '__main__':
    main()
