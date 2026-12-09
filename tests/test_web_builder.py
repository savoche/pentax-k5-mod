"""The browser builder (docs/builder) must reproduce build.py byte for byte. Needs K5_FW and node.

Runs builder.js + pfwcrypt.js in node on the official file (as .bin and as a deflate zip) and compares the sha256
with the Python builder; a wrong file and an empty selection must be refused.
"""
import json, os, subprocess, tempfile, zipfile
import _fw
import build as B
from k5mod.firmware import Image, decrypt, read_official, sha256

ROOT = _fw.ROOT
enc = read_official(_fw.firmware_path())
page = open(os.path.join(ROOT, 'docs', 'builder', 'index.html'), encoding='utf-8').read()
man = page[page.index('/*MANIFEST*/') + 12:page.index('/*END*/')]
assert man != 'null', 'run tools/export_web.py first'


def py_build(feats):
    img = Image(decrypt(enc))
    for f in B.FEATURES:
        if f in feats:
            getattr(B, 'p_' + f)(img)
    return sha256(img.finish())


cases = [list(B.FEATURES), list(B.FEATURES), ['zoom6'], ['loupe'], ['shotcount'], ['lvfocal'], ['zoom6', 'loupe'],
         ['zoom6', 'loupe', 'shotcount']]
d = tempfile.mkdtemp()
binp = os.path.join(d, 'fwdc209b.bin'); open(binp, 'wb').write(enc)
zipp = os.path.join(d, 'k5_v116m.zip')
with zipfile.ZipFile(zipp, 'w', zipfile.ZIP_DEFLATED) as z:
    z.writestr('k5_v116m/fwdc209b.bin', enc)
js = f"""
const fs=require('fs'); require({json.dumps(os.path.join(ROOT,'docs','builder','pfwcrypt.js'))});
const B=require({json.dumps(os.path.join(ROOT,'docs','builder','builder.js'))});
const man={man};
const cases={json.dumps(cases)};
const ab=p=>{{const f=fs.readFileSync(p); return f.buffer.slice(f.byteOffset,f.byteOffset+f.length);}};
(async()=>{{
  const out=[];
  for (const [i,f] of cases.entries()) out.push((await B.buildImage(ab(i%2 ? {json.dumps(zipp)} : {json.dumps(binp)}), man, {{features:f}})).sha256);
  let refused=false; try {{ await B.buildImage(new Uint8Array(1000).buffer, man, {{features:['zoom6']}}); }} catch(e) {{ refused=true; }}
  let empty=false; try {{ await B.buildImage(ab({json.dumps(binp)}), man, {{features:[]}}); }} catch(e) {{ empty=/No feature/.test(e.message); }}
  console.log(JSON.stringify({{out, refused, empty}}));
}})().catch(e=>{{console.error(e); process.exit(1);}});
"""
jsf = os.path.join(d, 't.js'); open(jsf, 'w').write(js)
r = subprocess.run(['node', jsf], capture_output=True, text=True, timeout=600)
assert r.returncode == 0, r.stderr
res = json.loads(r.stdout.strip().splitlines()[-1])
for f, s in zip(cases, res['out']):
    exp = py_build(f)
    assert s == exp, (f, s, exp)
    print('ok', s[:16], ','.join(f))
assert res['refused'] and res['empty']
print('web builder matches build.py for', len(cases), 'selections (.bin and .zip); a wrong file and an empty selection are refused')
