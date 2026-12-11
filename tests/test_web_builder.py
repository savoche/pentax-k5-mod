"""The browser builder (docs/builder) must reproduce build.py byte for byte. Needs K5_FW and node.

Runs builder.js + pfwcrypt.js in node on the official file (as .bin and as a deflate zip) and compares the sha256
with the Python builder, also with lens lists for lensprofile; the JavaScript lens-list parser must give the same
profiles (or the same error) as k5mod/lensprofile.py for 1500 random lists. A wrong file, an empty selection,
lensprofile without lvfocal and a bad lens list must be refused.
"""
import json, os, random, subprocess, tempfile, zipfile
import _fw
import build as B
from k5mod import lensprofile as L
from k5mod.firmware import Image, decrypt, read_official, sha256

ROOT = _fw.ROOT
enc = read_official(_fw.firmware_path())
page = open(os.path.join(ROOT, 'docs', 'builder', 'index.html'), encoding='utf-8').read()
man = page[page.index('/*MANIFEST*/') + 12:page.index('/*END*/')]
assert man != 'null', 'run tools/export_web.py first'


def py_build(feats, lenses=''):
    img = Image(decrypt(enc))
    for f in B.FEATURES:
        if f in feats:
            getattr(B, 'p_' + f)(img, feats, lenses)
    return sha256(img.finish())


LIST = open(os.path.join(ROOT, 'tests', 'data', 'lenses_test.txt'), encoding='utf-8').read()
rnd = random.Random(5)
WORDS = ['Super', 'Takumar', 'Pentax-M', 'SMC', 'Carl', 'Zeiss', 'Jena', 'Helios', '44-2', 'Industar', 'Tokina',
         'Macro', 'Zenitar', 'Porst', 'Color', 'Auto', 'MC', 'Weltblick', 'Lensbaby', 'DG', 'T*', 'Planar', 'Pentasix']


def rnd_line():
    k = rnd.random()
    if k < 0.04: return rnd.choice(['', '   ', '# comment', '\t', ',,', 'x', 'no comma here', ' , , '])
    w = [rnd.choice(WORDS) for _ in range(rnd.randint(0, 6))]
    mm = rnd.choice([16, 24, 28, 35, 50, 55, 58, 85, 135, 300, 0, 2500, 7])
    foc = rnd.choice([f'{mm}mm', f'{mm} mm', f'{mm}-{mm * 2}mm', f'{mm} f/2', f'{mm}', ''])
    w.insert(rnd.randint(0, len(w)), foc)
    if rnd.random() < 0.15: w.insert(0, 'Carl Zeiss')
    name = ' '.join(w)
    if rnd.random() < 0.03: name += rnd.choice(['\u00e9', '\u00a0', '\x7f', '\ufeff'])
    fa = rnd.choice(['1.4', '2', '2.8', '5.6', '1.0', '32', '0.9', '33', '1.25', 'f/2', '', ' 3.5 ', '1,4', '22'])
    sep = rnd.choice([', ', ',', ' ,\t'])
    line = name + sep + fa
    r = rnd.random()
    if r < 0.5: line += sep + rnd.choice(['S', 'M', 's', 'm', 'A', 'a', 'K', '', 'SM'])
    return rnd.choice(['', ' ', '\t']) + line + rnd.choice(['', ' ', '\r'])


def good_line():
    w = [rnd.choice(WORDS) for _ in range(rnd.randint(0, 6))]
    w.insert(rnd.randint(0, len(w)), rnd.choice(['%dmm', '%d mm', '%d-200mm', '%d f/2']) % rnd.choice([16, 28, 50, 58, 135, 300]))
    return ' '.join(w) + ', ' + rnd.choice(['1.4', '2', '2.8', '3.5', '5.6']) + rnd.choice(['', ', S', ', M', ', A'])


def rnd_list():
    n = rnd.choice([0, 1, 3, 10, 30, 52])
    if rnd.random() < 0.5:
        return '\n'.join(good_line() if rnd.random() < 0.97 else rnd_line() for _ in range(n))
    return '\n'.join(rnd_line() for _ in range(n))


def py_parse(text):
    try:
        return [L.table(L.parse(text)).hex()]
    except L.LensListError as e:
        return ['error', str(e)]


lists = [rnd_list() for _ in range(1500)] + [LIST, '', '# only a comment\n']
cases = [(list(B.FEATURES), LIST), (list(B.FEATURES), ''), (['zoom6'], ''), (['loupe'], ''), (['shotcount'], ''),
         (['lvfocal'], ''), (['zoom6', 'loupe'], ''), (['zoom6', 'loupe', 'shotcount'], ''), (['focuszoom'], ''),
         (['lvfocal', 'lensprofile'], LIST), (['zoom6', 'loupe', 'shotcount', 'lvfocal'], ''),
         (['lvfocal', 'lensprofile', 'focuszoom'], 'Helios 44-2 58mm f/2, 2, M\n')]
valid = sorted((t for t in lists if py_parse(t)[0] != 'error'), key=lambda t: -len(L.parse(t)))
for t in valid[:4] + valid[40:42]:
    cases.append((list(B.FEATURES), t))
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
const lists={json.dumps(lists)};
const ab=p=>{{const f=fs.readFileSync(p); return f.buffer.slice(f.byteOffset,f.byteOffset+f.length);}};
(async()=>{{
  const out=[];
  for (const [i,[f,l]] of cases.entries()) out.push((await B.buildImage(ab(i%2 ? {json.dumps(zipp)} : {json.dumps(binp)}), man, {{features:f, lenses:l}})).sha256);
  const parsed=lists.map(t=>{{ try {{ return [Buffer.from(B.lensTable(B.parseLenses(t))).toString('hex')]; }} catch(e) {{ if(!e.lensList) throw e; return ['error', e.message]; }} }});
  let needs=false; try {{ await B.buildImage(ab({json.dumps(binp)}), man, {{features:['lensprofile']}}); }} catch(e) {{ needs=/needs lvfocal/.test(e.message); }}
  let badlist=false; try {{ await B.buildImage(ab({json.dumps(binp)}), man, {{features:['lvfocal','lensprofile'], lenses:'no focal, 2, M'}}); }} catch(e) {{ badlist=/line 1/.test(e.message); }}
  let refused=false; try {{ await B.buildImage(new Uint8Array(1000).buffer, man, {{features:['zoom6']}}); }} catch(e) {{ refused=true; }}
  let empty=false; try {{ await B.buildImage(ab({json.dumps(binp)}), man, {{features:[]}}); }} catch(e) {{ empty=/No feature/.test(e.message); }}
  console.log(JSON.stringify({{out, refused, empty, parsed, needs, badlist}}));
}})().catch(e=>{{console.error(e); process.exit(1);}});
"""
jsf = os.path.join(d, 't.js'); open(jsf, 'w').write(js)
r = subprocess.run(['node', jsf], capture_output=True, text=True, timeout=600)
assert r.returncode == 0, r.stderr
res = json.loads(r.stdout.strip().splitlines()[-1])
for (f, l), s in zip(cases, res['out']):
    exp = py_build(f, l)
    assert s == exp, (f, s, exp)
    print('ok', s[:16], ','.join(f), f'({len(L.parse(l))} lenses)' if 'lensprofile' in f else '')
nerr = 0
for t, js_r in zip(lists, res['parsed']):
    py_r = py_parse(t)
    assert py_r == js_r, (repr(t), py_r, js_r)
    nerr += py_r[0] == 'error'
assert res['refused'] and res['empty'] and res['needs'] and res['badlist']
print(f'lens-list parser: Python and JavaScript identical for {len(lists)} lists ({nerr} with errors)')
print('web builder matches build.py for', len(cases), 'selections (.bin and .zip); a wrong file, an empty selection, '
      'lensprofile without lvfocal and a bad lens list are refused')
