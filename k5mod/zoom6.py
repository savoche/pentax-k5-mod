"""Live View magnifier starts at 6x on the K-5 1.16 ("inverted" magnifier).

The INFO/magnify button in Live View cycles 6x -> 4x -> 2x -> off instead of 2x -> 4x -> 6x -> off.
Case 0 (cycle) of the zoom-step function 0x10358648 in the main image (0x10000000):
  original  idx' = idx+1 > max ? 0 : idx+1      (0 off -> 1 2x -> 2 4x -> 3 6x -> 0)
  patched   idx' = idx == 0 ? 3 : idx-1         (0 off -> 3 6x -> 2 4x -> 1 2x -> 0)
"""
import hashlib

from .target import A, HX

# The 16 original bytes are checked by their sha256 (longer original code is not stored in this repository).
SITE = A(0x10358708)
OLD_SHA256 = '5a6bbd3c38c59a11cfe3a344f4d1c3d9e905977089334e9dd1a1a2a87bc0d20b'
NEW = '0180a800f305a1f0c0309fa09fa09fa0'


def apply(img):
    new = HX(NEW)
    old = img.orig(SITE, len(new))
    if hashlib.sha256(old).hexdigest() != OLD_SHA256:
        raise AssertionError(f'{SITE:#x}: unexpected code (zoom step function)')
    img.put(SITE, old, new)
