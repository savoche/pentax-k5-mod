# pentax-k5-mod

Firmware modifications for the original **Pentax K-5** (not the K-5 II / K-5 IIs), firmware **1.16**.
Sister project of [pentax-k3-mod](https://github.com/savoche/pentax-k3-mod).

> **Use at your own risk.** Flashing modified firmware can brick the camera. The features below have
> been tested on one K-5 body, nothing more. This repository contains no Ricoh firmware: you build
> the image yourself from Ricoh's official update file.

## Features

| Feature | What it does | Status |
|---|---|---|
| `zoom6` | **Magnifier starts at 6x.** The Live View magnifier cycles 6x → 4x → 2x → off instead of 2x → 4x → 6x → off. | works |
| `loupe` | **Focus frame in manual focus.** With a Live View AF method that has a movable focus frame, the frame is also shown in MF (body switch at MF, or a manual lens): hold OK to switch the 4-way keys to moving the frame (arrows as in AF), and the magnifier opens at the frame. The frame keeps its position when the magnifier closes and when you switch from AF to MF. AF behaves as before. | works |
| `shotcount` | **Shutter count.** Switch the camera on while holding MENU (with no firmware file on the card): the version screen shows the shutter count after the version, `VER:1.16 12345`. It is the count saved at the last power-off, i.e. that of your last picture. Read-only. | works |
| `lvfocal` | **Focal length in Live View.** The focal length is shown at the bottom left, just above the info line (`43mm`), and follows the zoom ring. With a lens that reports no focal length (manual lenses), it shows the focal length you entered for Shake Reduction. Hidden while the magnifier is on (the magnifier's `x6` label uses the same place). | works |
| `lensprofile` | **Lenses without contacts: aperture and lens profiles.** With a K/M or M42 lens in Av or M, the rear dial sets the aperture you use (1/2 or 1/3 stops, following EV Steps); it is shown where the camera shows the F-number and written to the pictures (EXIF FNumber). The bin button switches to choosing a lens from your list with the rear dial: its name shows in Live View, it limits the aperture to the lens's maximum, sets the Shake Reduction focal length and goes into the pictures as the lens model (EXIF LensModel). The choice is kept over power-off. It does **not** change the exposure (the camera meters stopped down as usual). Needs `lvfocal`; your lens list goes in with `--lenses` or in the web builder. | works |
| `focuszoom` | **Zoom opens at the focus point.** In instant review and in playback, zooming in with the rear dial opens at the focus point: the AF frame for Live View pictures, the selected AF point for viewfinder pictures with AF point Select (auto and spot: the centre, as before). In playback, going to the next picture while zoomed shows that picture's focus point, unless you moved the zoomed area with the 4-way keys: then that area is kept (for comparing pictures) until you zoom in again. | works |

Details and addresses: [docs/features.md](docs/features.md).

![loupe: focus frame and magnifier in manual focus](docs/images/loupe.svg)

![zoom6: magnifier steps](docs/images/zoom6.svg)

![shotcount: shutter count on the version screen](docs/images/shotcount.svg)

![lvfocal: focal length in Live View](docs/images/lvfocal.svg)

*(Illustrations, not captures of the camera screen. The loupe scene is a photo by savoche, © all rights reserved; see [NOTICE.md](NOTICE.md).)*

The camera keeps reporting version 1.16, and the updater screen shows the same version on both sides when you
flash a modded image. Ricoh's official 1.16 can be flashed back at any time (the same version is accepted).

## Build in your browser (easiest)

Open the **[firmware builder page](https://savoche.github.io/pentax-k5-mod/builder/)**, choose Ricoh's
`k5_v116m.zip`, tick the features you want and download your `fwdc209b.bin`. No installation and no command
line. Everything runs locally in the browser: the firmware file is not uploaded anywhere. The page produces
exactly the same file as the Python builder below (`tests/test_web_builder.py` checks this). You can also open
`docs/builder/index.html` from a downloaded copy of this repository.

## Build with Python

Needs Python 3.9+.

```sh
pip install -r requirements.txt
# download k5_v116m.zip from Ricoh Imaging's K-5 firmware page, then:
python build.py --fw k5_v116m.zip                      # all features -> build/fwdc209b.bin
python build.py --list                                 # feature names
python build.py --fw k5_v116m.zip --only loupe,shotcount
python build.py --fw k5_v116m.zip --lenses my_lenses.txt    # with your lens list for lensprofile
```

The lens list for `lensprofile` is a text file with one lens per line, `name with focal length, max aperture, kind`
(kind S for K/M lenses, M for manual stop-down lenses such as M42); see
[docs/lenses-example.txt](docs/lenses-example.txt). Without `--lenses`, `lensprofile` still gives the aperture dial,
just without profiles to choose.

The builder checks the sha256 of the official file, refuses to patch any byte that isn't exactly
what it expects, writes new code only into unused (0xFF) areas, never touches the flash-writer block,
fixes the firmware checksum and round-trips the result. Builds of the official 1.16:

```
all features, tests/data/lenses_test.txt  sha256 9d7a587c32667d51d10529fc65d83714f64b41a10ae962f1c23fab17062ea8a8
all features, no lens list          sha256 cd86c027075773d0e6b09642e473f4c8050a579a92dca6ba343de2d7928f299f
focuszoom only                      sha256 7973572de4259d1adb49e25bbb73c7bccee2267657ecfd4dcb168c5ec4fb0032
zoom6 + loupe + shotcount + lvfocal sha256 4e9c76d5427151576cb3dbdb120c6bb43760b5de130ddb98e936e4f23a2fe124
zoom6 + loupe + shotcount           sha256 64963345876e05a9a92925471ad522c7a810ac0ec41f24fc10851e21f2102e0b
zoom6 + loupe                       sha256 f82cea769fab79822d6b8cc35f06051437440fdea3972b3b082546f2950cfa47
zoom6 only                          sha256 fc7c527c5ab2abd2ac98d74253a66e68f17e0f5bbfe4abd29562bdf0e8a174fb
loupe only                          sha256 e653dc89034b5cc42d28ce3a35e8a1d4dc600dd143006ab58596fc09e3e72bd1
shotcount only                      sha256 61c1dd56bac4b0cdeacfc3d7b0e5643ef6e82302e9ecc929c51dc43e086b337c
lvfocal only                        sha256 81105dc271069e02efc5a5174043b36ecdbb0b37ed8d2766a97c57be43f2059b
```

## Flash

Same as an official update: copy `build/fwdc209b.bin` to the root of a freshly formatted SD card,
fully charged battery, hold MENU while switching on, follow the prompts. That's all: after the update the mod is
installed and running.

**Going back to stock (only if you want to remove the mod):** flash Ricoh's original `fwdc209b.bin` from
`k5_v116m.zip` the same way. This is not part of installing the mod.

## Tests

```sh
python tests/test_fr.py               # assembler and the flashed code bytes; no firmware needed
export K5_FW=path/to/k5_v116m.zip
python tests/test_build.py            # build.py gives the reference images above
python tests/test_web_builder.py      # browser builder == build.py (also with lens lists); also needs node
python tests/test_research.py         # the research tools; partly without firmware
python tests/test_port.py             # K-5, and with K52_FW / K52S_FW set to the files also K-5 II / K-5 IIs
```

All FR code and every changed branch were checked during development in a p-code emulator of the Fujitsu FR CPU
running the real firmware around them (for `focuszoom` also with real K-5 JPEG headers and corrupted ones); that
emulator is `research/fremu.py`. `tests/test_fr.py` pins the code that was flashed and tested.

## Repository layout

```
build.py        command-line builder
k5mod/          firmware handling (firmware.py), FR assembler (fr.py), one module per feature
pfwcrypt/       firmware (de)obfuscation, separate GPL-2.0 tool
tests/          tests (see above)
docs/           feature details; porting.md: notes for developers; lenses-example.txt
docs/builder/   browser builder (GitHub Pages); patch data from tools/export_web.py
tools/          export_web.py: refreshes the browser builder's patch data
research/       tools for developers: USB memory reader, disassembler, emulator, address matcher
```

## Porting to other cameras

[docs/porting.md](docs/porting.md) collects what we know about the firmware of the K-5 and its relatives: file format,
memory map, USB memory reading, button events, settings, and what turned out to be impossible.

**K-5 II / K-5 IIs (1.07), experimental:** `build.py` also takes `fwdc216b.bin` (K-5 II) and `fwdc218b.bin` (K-5 IIs).
These builds have **only run in an emulator, never on a camera**, and no way back is known for a camera that doesn't
start any more. The browser builder and everything marked "works" above are for the K-5 with 1.16 only.

## Problems and questions

Please open an issue using the template and include your camera body, the firmware version shown in
the menu, the exact build command and the sha256 the builder printed. The builder only accepts the
official K-5 1.16 file, so "it won't build" is almost always a different firmware file.

## License

PolyForm Noncommercial 1.0.0 (see [LICENSE](LICENSE)), like pentax-k3-mod and the K-3 II mod it is based on.
The firmware decryptor in [`pfwcrypt/`](pfwcrypt/) is a separate GPL-2.0 program (derived from pfwtool) that the
builder only runs as a subprocess. See [NOTICE.md](NOTICE.md).

Ricoh, Pentax and K-5 are trademarks of Ricoh Imaging Company, Ltd. Not affiliated with Ricoh.
