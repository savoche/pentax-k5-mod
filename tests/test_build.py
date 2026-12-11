"""build.py reproduces the reference image (needs K5_FW).

References on the official 1.16 file. "all+lenses" (all features, lens list tests/data/lenses_test.txt) is the
image tested on a K-5 as test 30 (2026-12-11); "zoom6,loupe,shotcount,lvfocal" is test 13e (2026-12-09),
"zoom6,loupe,shotcount" test 11, "zoom6,loupe" test 10 and "zoom6" test 02, the last two minus those tests'
"LiveV Mod" menu label.
"""
import os
import subprocess
import sys
import tempfile
import zipfile

import _fw
from k5mod.firmware import read_official, sha256

REF = {'all+lenses': '9d7a587c32667d51d10529fc65d83714f64b41a10ae962f1c23fab17062ea8a8',
       'all': 'cd86c027075773d0e6b09642e473f4c8050a579a92dca6ba343de2d7928f299f',
       'focuszoom': '7973572de4259d1adb49e25bbb73c7bccee2267657ecfd4dcb168c5ec4fb0032',
       'zoom6,loupe,shotcount,lvfocal': '4e9c76d5427151576cb3dbdb120c6bb43760b5de130ddb98e936e4f23a2fe124',
       'zoom6,loupe,shotcount': '64963345876e05a9a92925471ad522c7a810ac0ec41f24fc10851e21f2102e0b',
       'lvfocal': '81105dc271069e02efc5a5174043b36ecdbb0b37ed8d2766a97c57be43f2059b',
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
LENSES = os.path.join(_fw.ROOT, 'tests', 'data', 'lenses_test.txt')
for src, extra, ref in ((binp, ['--lenses', LENSES], 'all+lenses'), (zipp, [], 'all'),
                        (binp, ['--only', 'focuszoom'], 'focuszoom'),
                        (zipp, ['--only', 'lvfocal,shotcount,loupe,zoom6'], 'zoom6,loupe,shotcount,lvfocal'),
                        (binp, ['--skip', 'lensprofile,focuszoom'], 'zoom6,loupe,shotcount,lvfocal'),
                        (zipp, ['--only', 'zoom6,loupe,shotcount'], 'zoom6,loupe,shotcount'),
                        (binp, ['--only', 'lvfocal'], 'lvfocal'),
                        (zipp, ['--only', 'zoom6,loupe'], 'zoom6,loupe'), (zipp, ['--only', 'zoom6'], 'zoom6'),
                        (binp, ['--only', 'loupe'], 'loupe'), (binp, ['--only', 'shotcount'], 'shotcount')):
    out = os.path.join(d, 'out.bin')
    r = subprocess.run([sys.executable, os.path.join(_fw.ROOT, 'build.py'), '--fw', src, '--out', out] + extra,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    got = sha256(open(out, 'rb').read())
    assert got == REF[ref], (ref, got)
    print('ok', got[:16], os.path.basename(src), ' '.join(extra))
# lensprofile without lvfocal, a bad lens list and --lenses without lensprofile are refused
for extra, msg in ((['--only', 'lensprofile'], 'needs lvfocal'), (['--skip', 'lvfocal'], 'needs lvfocal'),
                   (['--only', 'zoom6', '--lenses', LENSES], 'not selected')):
    r = subprocess.run([sys.executable, os.path.join(_fw.ROOT, 'build.py'), '--fw', binp, '--out', os.path.join(d, 'x.bin')] + extra,
                       capture_output=True, text=True)
    assert r.returncode != 0 and msg in r.stderr, (extra, r.stderr)
badl = os.path.join(d, 'bad.txt'); open(badl, 'w').write('Lens without focal length, 2, M\n')
r = subprocess.run([sys.executable, os.path.join(_fw.ROOT, 'build.py'), '--fw', binp, '--lenses', badl], capture_output=True, text=True)
assert r.returncode != 0 and 'line 1' in r.stderr
# a wrong file is refused
bad = os.path.join(d, 'bad.bin'); open(bad, 'wb').write(enc[:-1] + b'\0')
r = subprocess.run([sys.executable, os.path.join(_fw.ROOT, 'build.py'), '--fw', bad], capture_output=True, text=True)
assert r.returncode != 0 and 'not the official' in (r.stderr + r.stdout)
print('build.py reproduces the reference images; a wrong file is refused')
