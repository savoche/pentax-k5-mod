# Notices

## Firmware

This repository contains no Ricoh/Pentax firmware, original or modified. The patches refer to
addresses in the official K-5 firmware 1.16 and are applied at build time to the user's own copy of
the update file, which the builder identifies by its sha256. Built images (`build/`, any
`fwdc209b.bin` you produce) contain Ricoh's firmware and must not be redistributed.

Ricoh, Pentax and K-5 are trademarks of Ricoh Imaging Company, Ltd. This project is not affiliated
with or endorsed by Ricoh Imaging.

## Origin

The K-5 features were found and written for the K-5 1.16 firmware and tested on a camera. The builder
(`build.py`, `k5mod/firmware.py`, the browser builder in `docs/builder/`) is adapted from
[pentax-k3-mod](https://github.com/savoche/pentax-k3-mod), which ports the K-3 II mod by evilpunisher78
and contributors (<https://github.com/evilpunisher78/pentax-k3ii-mod>). This repository is distributed
under the same PolyForm Noncommercial 1.0.0 license and keeps both projects' required notices.

## GPL-2.0 component

`pfwcrypt/` (firmware obfuscation/deobfuscation) reimplements the algorithm of
[pfwtool](https://github.com/twang2218/pentax-firmware-tool) by Tao Wang, which builds on work by
MooseV2, svenpeter42 and bootcoder, for the K-5's big-endian file layout. It is licensed under the GNU
General Public License version 2 (full text in `pfwcrypt/COPYING`), not under the license of this
repository. The same applies to its JavaScript port `docs/builder/pfwcrypt.js` used by the browser
builder.

It is kept as a separate, stand-alone program: no other code in this repository imports or links it.
The builder (`k5mod/firmware.py`) only runs `pfwcrypt/pfwcrypt.py` as a subprocess on files, the same way
it would run any other external tool. The browser builder loads `pfwcrypt.js` as a separate script file and
only calls its one function.

## Research tools

`research/frdis.py` and `research/fremu.py` use pypcode and the FR processor files of
[ghidra_fujitsu_fr](https://github.com/simeonpilgrim/ghidra_fujitsu_fr) (Apache-2.0). Neither is included; the user
installs them. `research/k5usb.py` is a Python tool that follows the camera protocol known from
[pkTriggerCord](https://github.com/asalamon74/pktriggercord), which is not included either.

## Photo in the documentation

The photo used as the scene in `docs/images/loupe.svg` is © savoche, all rights reserved. It is not covered by the
repository's license: it may be viewed as part of this repository, but not reused or redistributed separately.

## Disclaimer

Use at your own risk. Flashing modified firmware may permanently damage your camera and void any
remaining warranty. The authors accept no liability, as far as the law allows.
