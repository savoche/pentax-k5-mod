// SPDX-License-Identifier: GPL-2.0-only
//
// Pentax K-5 generation firmware (de)obfuscation: big-endian XOR keystream, the same transform in both directions.
// JavaScript port of pfwcrypt/pfwcrypt.py, which reimplements the algorithm of pfwtool
// (https://github.com/twang2218/pentax-firmware-tool, Tao Wang, building on work by MooseV2, svenpeter42 and
// bootcoder). Because it follows pfwtool's algorithm, this file is licensed under the GNU General Public License
// version 2, not under the license of the rest of this repository. See NOTICE.md and pfwcrypt/COPYING.
//
// Stand-alone: it only defines pfwTransform(Uint8Array) -> Uint8Array (a new array; its own inverse).
(function (root) {
  'use strict';
  function keyOf(dv, off) {
    var iv = [dv.getUint32(off), dv.getUint32(off + 4), dv.getUint32(off + 8), dv.getUint32(off + 12)];
    var t0 = (iv[0] + (~iv[2] >>> 0)) >>> 0, t1 = (iv[1] + (~iv[3] >>> 0)) >>> 0;
    var tmp = [t0, t1, ~t0 >>> 0, ~t1 >>> 0], k = new Array(32);
    for (var i = 0; i < 4; i++) for (var j = 0; j < 4; j++) {
      k[i + 8 * j] = (tmp[i] + iv[j] - 1) >>> 0;
      k[i + 8 * j + 4] = (tmp[i] - iv[j] - 1) >>> 0;
    }
    return k;
  }
  function xorRegion(buf, base, ivOff, start, length) {
    if (start % 4 || length % 0x80) throw new Error('unaligned region');
    var dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
    var key = keyOf(dv, base + ivOff), p = base + start, nblk = length / 0x80;
    for (var b = 0; b < nblk; b++) {
      var off = b * 0x80 + start;
      for (var w = 0; w < 32; w++, p += 4) dv.setUint32(p, (dv.getUint32(p) ^ ((key[w] - off) >>> 0)) >>> 0);
    }
  }
  function pfwTransform(data) {
    var buf = new Uint8Array(data);                    // copy
    var s = 'Version ';
    for (var i = 0; i < s.length; i++) if (buf[0x60 + i] !== s.charCodeAt(i))
      throw new Error('not a K-5 generation Pentax firmware image (no "Version " at 0x60)');
    var n = buf.length;
    if (n !== 0xA80000 && n !== 0xAC0000) throw new Error('unexpected file size');
    xorRegion(buf, 0, 0, 0x100, 0xA00000 - 0x100);
    xorRegion(buf, 0xA00000, 0, 0x80, 0x80000 - 0x80);
    if (n === 0xAC0000) xorRegion(buf, 0xA80000, 0x3FF80, 0, 0x3FF80);
    return buf;
  }
  root.pfwTransform = pfwTransform;
  if (typeof module !== 'undefined') module.exports = pfwTransform;
})(typeof window !== 'undefined' ? window : globalThis);
