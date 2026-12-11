// Browser firmware builder for the Pentax K-5 1.16 mod. Reproduces build.py byte for byte from the manifest that
// tools/export_web.py writes into index.html. Runs entirely locally; nothing is uploaded anywhere.
// Needs pfwTransform() from pfwcrypt.js (a separate, GPL-2.0 file).
(function (root) {
  'use strict';
  var BASE = 0x10000000, FW_SIZE = 0xA80000, MAIN = 0xA00000, CKSUM_WORD = 0xFC, FW_NAME = 'fwdc209b.bin';

  // ---- sha256 (small, dependency-free; fast enough for 16 MB) ----
  var K = new Uint32Array([0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,
    0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,
    0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,
    0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,
    0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
  function sha256(bytes) {
    var len = bytes.length, nblk = ((len + 9 + 63) >> 6), buf = new Uint8Array(nblk * 64);
    buf.set(bytes); buf[len] = 0x80;
    var dv = new DataView(buf.buffer), bits = len * 8;
    dv.setUint32(buf.length - 8, Math.floor(bits / 0x100000000)); dv.setUint32(buf.length - 4, bits >>> 0);
    var h = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
    var w = new Uint32Array(64);
    for (var b = 0; b < nblk; b++) {
      for (var i = 0; i < 16; i++) w[i] = dv.getUint32(b * 64 + i * 4);
      for (i = 16; i < 64; i++) {
        var x = w[i - 15], y = w[i - 2];
        var s0 = ((x >>> 7) | (x << 25)) ^ ((x >>> 18) | (x << 14)) ^ (x >>> 3);
        var s1 = ((y >>> 17) | (y << 15)) ^ ((y >>> 19) | (y << 13)) ^ (y >>> 10);
        w[i] = (w[i - 16] + s0 + w[i - 7] + s1) | 0;
      }
      var a = h[0], c1 = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
      for (i = 0; i < 64; i++) {
        var S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
        var t1 = (hh + S1 + ((e & f) ^ (~e & g)) + K[i] + w[i]) | 0;
        var S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
        var t2 = (S0 + ((a & c1) ^ (a & c) ^ (c1 & c))) | 0;
        hh = g; g = f; f = e; e = (d + t1) | 0; d = c; c = c1; c1 = a; a = (t1 + t2) | 0;
      }
      h[0] += a; h[1] += c1; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
    }
    var out = '';
    for (i = 0; i < 8; i++) out += ('00000000' + h[i].toString(16)).slice(-8);
    return out;
  }

  // ---- zip: find fwdc209b.bin (stored or deflate) ----
  function u16(b, o) { return b[o] | (b[o + 1] << 8); }
  function u32(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0; }
  async function inflateRaw(data) {
    var ds = new DecompressionStream('deflate-raw');
    var stream = new Blob([data]).stream().pipeThrough(ds);
    return new Uint8Array(await new Response(stream).arrayBuffer());
  }
  async function extract(file) {
    var b = new Uint8Array(file);
    if (u32(b, 0) !== 0x04034b50) return b;                       // not a zip: the .bin itself
    var e = b.length - 22;
    while (e >= 0 && u32(b, e) !== 0x06054b50) e--;
    if (e < 0) throw new Error('This zip file looks damaged.');
    var n = u16(b, e + 10), p = u32(b, e + 16);
    for (var i = 0; i < n; i++) {
      var method = u16(b, p + 10), csize = u32(b, p + 20), nl = u16(b, p + 28), el = u16(b, p + 30), cl = u16(b, p + 32);
      var lho = u32(b, p + 42), name = new TextDecoder().decode(b.subarray(p + 46, p + 46 + nl));
      if (name.toLowerCase().endsWith(FW_NAME)) {
        var d = lho + 30 + u16(b, lho + 26) + u16(b, lho + 28), raw = b.subarray(d, d + csize);
        if (method === 0) return raw.slice();
        if (method === 8) return inflateRaw(raw);
        throw new Error('Unsupported compression in the zip file.');
      }
      p += 46 + nl + el + cl;
    }
    throw new Error('No ' + FW_NAME + ' inside this zip file.');
  }

  function wsum(img, lo, hi) {                         // 32-bit big-endian word sum
    var dv = new DataView(img.buffer, img.byteOffset, img.byteLength), s = 0;
    lo = lo || 0; hi = hi || MAIN;
    for (var i = lo; i < hi; i += 4) s = (s + dv.getUint32(i)) >>> 0;
    return s;
  }
  function hex2bytes(h) {
    var out = new Uint8Array(h.length / 2);
    for (var i = 0; i < out.length; i++) out[i] = parseInt(h.substr(i * 2, 2), 16);
    return out;
  }
  function bytes2hex(b) { var s = ''; for (var i = 0; i < b.length; i++) s += ('0' + b[i].toString(16)).slice(-2); return s; }
  function applyOps(img, ops, label) {
    ops.forEach(function (op) {
      var o = op.a >= BASE ? op.a - BASE : op.a, nw = hex2bytes(op.new);
      if (op.free !== undefined) {
        for (var i = 0; i < op.free; i++) if (img[o + i] !== 0xff) throw new Error(label + ': area 0x' + op.a.toString(16) + ' is not free');
      } else if (op.old !== undefined) {
        var old = hex2bytes(op.old);
        for (i = 0; i < old.length; i++) if (img[o + i] !== old[i]) throw new Error(label + ': unexpected bytes at 0x' + op.a.toString(16));
      } else if (sha256(img.subarray(o, o + op.len)) !== op.sha) {
        throw new Error(label + ': unexpected code at 0x' + op.a.toString(16));
      }
      img.set(nw, o);
    });
  }

  // ---- lensprofile: lens list parser and profile table (same rules as k5mod/lensprofile.py) ----
  var NAME_MAX = 24, MAX_LENSES = 50;
  var FOCALS = [8, 10, 12, 15, 18, 20, 24, 28, 30, 35, 40, 45, 50, 55, 65, 70, 75, 85, 100, 120, 135, 150, 180, 200,
    250, 300, 350, 400, 450, 500, 550, 600, 700, 800];
  function strip(s) {                                   // Python str.strip(' \t\r')
    var a = 0, b = s.length;
    while (a < b && ' \t\r'.indexOf(s[a]) >= 0) a++;
    while (b > a && ' \t\r'.indexOf(s[b - 1]) >= 0) b--;
    return s.slice(a, b);
  }
  function rsplit2(s) {                                 // Python s.rsplit(',', 2)
    var out = [], rest = s;
    for (var k = 0; k < 2; k++) {
      var i = rest.lastIndexOf(',');
      if (i < 0) break;
      out.unshift(rest.slice(i + 1)); rest = rest.slice(0, i);
    }
    out.unshift(rest);
    return out;
  }
  function shorten(name) {
    var n = name.split('Carl Zeiss ').join('CZ ');
    var t = n.split(' ').filter(function (w) { return w.length > 0; });
    while (t.join(' ').length > NAME_MAX) {
      var c = -1;
      for (var i = t.length - 1; i > 0; i--) if (!/[0-9]/.test(t[i])) { c = i; break; }
      if (c < 0) break;
      t.splice(c, 1);
    }
    n = t.join(' ');
    if (n.length <= NAME_MAX) return n;
    n = n.slice(0, NAME_MAX);
    while (n.length && n[n.length - 1] === ' ') n = n.slice(0, -1);
    return n;
  }
  function LensListError(msg) { var e = new Error(msg); e.lensList = true; return e; }
  function parseLenses(text) {
    var out = [], lines = text.split('\n');
    for (var k = 0; k < lines.length; k++) {
      var no = k + 1, ln = strip(lines[k]);
      if (!ln || ln[0] === '#') continue;
      var parts = rsplit2(ln), name, fa;
      if (parts.length < 2) throw LensListError('line ' + no + ': expected "name, max aperture[, kind]"');
      if (parts.length === 3) {
        name = strip(parts[0]); fa = strip(parts[1]);
        var kind = strip(parts[2]).toUpperCase();
        if (kind === 'A') continue;
        if (kind !== 'S' && kind !== 'M') throw LensListError('line ' + no + ': kind must be S, M or A');
      } else { name = strip(parts[0]); fa = strip(parts[1]); }
      var okName = name.length > 0;
      for (var i = 0; i < name.length; i++) { var c = name.charCodeAt(i); if (c < 0x20 || c > 0x7e) okName = false; }
      if (!okName) throw LensListError('line ' + no + ': the name must be printable ASCII');
      var m = /^([0-9]+)(?:\.([0-9]))?$/.exec(fa);
      if (!m) throw LensListError('line ' + no + ': max aperture like 1.4, 2 or 5.6');
      var f10 = parseInt(m[1], 10) * 10 + (m[2] ? parseInt(m[2], 10) : 0);
      if (!(f10 >= 10 && f10 <= 320)) throw LensListError('line ' + no + ': max aperture between 1.0 and 32');
      m = /([0-9]+)(?:-[0-9]+)? *mm/.exec(name) || /([0-9]+) +f\//.exec(name);
      if (!m) throw LensListError('line ' + no + ': no focal length in the name (like "50mm")');
      var mm = parseInt(m[1], 10);
      if (!(mm >= 1 && mm <= 2000)) throw LensListError('line ' + no + ': focal length 1 to 2000 mm');
      var sr = 0;
      for (i = 1; i < FOCALS.length; i++) {
        var d = Math.abs(FOCALS[i] - mm), db = Math.abs(FOCALS[sr] - mm);
        if (d < db) sr = i;                             // ties keep the smaller focal length (as Python's min)
      }
      out.push({ name: shorten(name), mm: mm, f10: f10, sr: sr });
      if (out.length > MAX_LENSES) throw LensListError('more than ' + MAX_LENSES + ' lenses');
    }
    return out;
  }
  function lensTable(profs) {
    var b = new Uint8Array(4 + 32 * profs.length), n = profs.length;
    b[0] = n >>> 24; b[1] = (n >>> 16) & 255; b[2] = (n >>> 8) & 255; b[3] = n & 255;
    profs.forEach(function (p, k) {
      var o = 4 + 32 * k;
      for (var i = 0; i < p.name.length; i++) b[o + i] = p.name.charCodeAt(i);
      b[o + 26] = p.sr; b[o + 27] = 0;
      b[o + 28] = p.mm >> 8; b[o + 29] = p.mm & 255; b[o + 30] = p.f10 >> 8; b[o + 31] = p.f10 & 255;
    });
    return b;
  }

  // selection: {features: ['zoom6', 'loupe', 'shotcount'], lenses: 'lens list text'}. progress(msg) optional.
  async function buildImage(fileBytes, manifest, selection, progress) {
    progress = progress || function () {};
    progress('Reading the file');
    var enc = await extract(fileBytes);
    if (sha256(enc) !== manifest.fw_sha256)
      throw new Error('This is not Ricoh\'s official K-5 firmware 1.16 (' + FW_NAME + '). Please use the original k5_v116m.zip from Ricoh, unchanged.');
    progress('Unpacking the firmware');
    var img = pfwTransform(enc);
    if (wsum(img) !== 0 || wsum(img, MAIN, FW_SIZE) !== 0) throw new Error('The unpacked firmware fails its checksum.');
    var sel = selection.features.slice();
    if (!sel.length) throw new Error('No feature selected.');
    Object.keys(manifest.needs || {}).forEach(function (f) {
      if (sel.indexOf(f) >= 0 && sel.indexOf(manifest.needs[f]) < 0)
        throw new Error(f + ' needs ' + manifest.needs[f] + ': please tick it too.');
    });
    var table = null;
    if (sel.indexOf('lensprofile') >= 0) {
      table = lensTable(parseLenses(selection.lenses || ''));
      if (table.length > manifest.lens_table_max) throw new Error('lens list too long');
    }
    progress('Applying the selected features');
    manifest.order.forEach(function (id) {
      if (sel.indexOf(id) < 0) return;
      var f = manifest.features.filter(function (x) { return x.id === id; })[0];
      var ops = (id === 'lvfocal' && sel.indexOf('lensprofile') >= 0) ? f.ops_lp : f.ops;
      if (id === 'lensprofile') ops = ops.map(function (op) {
        return op.a === manifest.lens_table ? { a: op.a, free: table.length, new: bytes2hex(table) } : op;
      });
      applyOps(img, ops, id);
    });
    var dv = new DataView(img.buffer, img.byteOffset, img.byteLength);
    var old = dv.getUint32(CKSUM_WORD);
    dv.setUint32(CKSUM_WORD, (old - wsum(img)) >>> 0);
    if (wsum(img) !== 0) throw new Error('checksum fix failed');
    progress('Packing the update file');
    var out = pfwTransform(img);
    if (out.length !== FW_SIZE) throw new Error('unexpected output size');
    var back = pfwTransform(out);
    for (var i = 0; i < back.length; i += 1) if (back[i] !== img[i]) throw new Error('round trip failed');
    return { bytes: out, sha256: sha256(out) };
  }
  root.K5Builder = { buildImage: buildImage, sha256: sha256, parseLenses: parseLenses, lensTable: lensTable };
  if (typeof module !== 'undefined') module.exports = root.K5Builder;
})(typeof window !== 'undefined' ? window : globalThis);
