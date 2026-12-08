# pfwcrypt (GPL-2.0)

Stand-alone tool that obfuscates / deobfuscates Pentax K-5 generation firmware update files (the same XOR
transform in both directions; big-endian words, as the K-5 uses a Fujitsu FR CPU). It is a Python
reimplementation of the algorithm in [pfwtool](https://github.com/twang2218/pentax-firmware-tool) by Tao Wang,
building on work by MooseV2, svenpeter42 and bootcoder.

**License: GNU General Public License version 2** (see [COPYING](COPYING)). This folder is a separate program.
The rest of the repository (PolyForm Noncommercial 1.0.0) does not import or link it; the builder only runs it as
a subprocess on files.

```sh
python pfwcrypt.py fwdc209b.bin k5_dec.bin     # decrypt
python pfwcrypt.py k5_dec.bin fwdc209b.bin     # encrypt again
```
