"""build.py reproduces the reference image (needs K5_FW).

References on the official 1.16 file. "all" is the image tested on a K-5 as test 11 (2026-12-08); "zoom6,loupe" is
test 10 and "zoom6" test 02, each minus those tests' "LiveV Mod" menu label.
"""
import os
import subprocess
import sys
import tempfile
import zipfile

import _fw
from k5mod.firmware import read_official, sha256

REF = {'all': '64963345876e05a9a92925471ad522c7a810ac0ec41f24fc10851e21f2102e0b',
       'zoom6,loupe': 'f82cea769fab79822d6b8cc35f06051437440fdea3972b3b082546f2950cfa47',
       'shotcount': '61c1dd56bac4b0cdeacfc3d7b0e5643ef6e82302e9ecc929c51dc43e086b337c',
       'zoom6': 'fc7c527c5ab2abd2ac98d74253a66e68f17e0f5bbfe4abd29562bdf0e8a174fb',
       'loupe': 'e653dc89034b5cc42d28ce3a35e8a1d4dc600dd143006ab58596fc09e3e72bd1'}
enc = read_official(_fw.firmware_path())
d = tempfile.mkdtemp()
binp = os.path.join(d, 'fwdc209b.bin'); open(binp, 'wb').write(enc)
zipp = os.path.join(d, 'k5_v116m.zip')
with zipfile.ZipFile(zipp, 'w', zipfile.ZIP_DEFLATED) as z:
    z.writestr('k5_v116m/fwdc209b.bin', enc)
for src, extra, ref in ((binp, [], 'all'), (zipp, ['--only', 'shotcount,loupe,zoom6'], 'all'),
                        (zipp, ['--skip', 'shotcount'], 'zoom6,loupe'), (zipp, ['--only', 'zoom6'], 'zoom6'),
                        (binp, ['--only', 'loupe'], 'loupe'), (binp, ['--only', 'shotcount'], 'shotcount')):
    out = os.path.join(d, 'out.bin')
    r = subprocess.run([sys.executable, os.path.join(_fw.ROOT, 'build.py'), '--fw', src, '--out', out] + extra,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    got = sha256(open(out, 'rb').read())
    assert got == REF[ref], (ref, got)
    print('ok', got[:16], os.path.basename(src), ' '.join(extra))
# a wrong file is refused
bad = os.path.join(d, 'bad.bin'); open(bad, 'wb').write(enc[:-1] + b'\0')
r = subprocess.run([sys.executable, os.path.join(_fw.ROOT, 'build.py'), '--fw', bad], capture_output=True, text=True)
assert r.returncode != 0 and 'not the official' in (r.stderr + r.stdout)
print('build.py reproduces the reference images; a wrong file is refused')
