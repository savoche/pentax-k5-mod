# Research tools

Not needed to build or flash the mod. See [docs/porting.md](../docs/porting.md) for what they were used to find.

| File | What |
|---|---|
| `k5usb.py` | reads the memory of a running K-5 (1.16) over USB; Windows, read only |
| `match.py` | finds K-5 1.16 addresses in the firmware of a relative; needs numpy |
| `frdis.py` | Fujitsu FR disassembler for the command line |
| `fremu.py` | small FR emulator to run patches together with the real code around them |

`../tests/test_research.py` tests them.

## Disassembler and emulator setup

Both use [pypcode](https://pypi.org/project/pypcode/) (Ghidra's SLEIGH in Python) with the FR processor files of
[ghidra_fujitsu_fr](https://github.com/simeonpilgrim/ghidra_fujitsu_fr) (Apache-2.0), which are not included here.
The same files also work in Ghidra itself. Tested with pypcode 4.1.0 on Linux:

```sh
pip install pypcode numpy
git clone https://github.com/simeonpilgrim/ghidra_fujitsu_fr
P=$(python -c "import os, pypcode; print(os.path.dirname(pypcode.__file__))")
mkdir -p "$P/processors/FR" && cp -r ghidra_fujitsu_fr/data "$P/processors/FR/"
"$P/bin/sleigh" "$P/processors/FR/data/languages/fr-8n.slaspec"
"$P/bin/sleigh" "$P/processors/FR/data/languages/fr-n.slaspec"
```

```sh
python pfwcrypt/pfwcrypt.py fwdc209b.bin k5_dec.bin
python research/frdis.py k5_dec.bin 0x10358704 20
```

Good to know:

- `LDM0` / `LDM1` are lifted as stores by the processor files; `fremu.py` does these two by hand. Expect the
  same mistake in Ghidra's decompiler.
- `LSL Rj,Ri` uses only 4 bits of `Rj` in the processor files, the CPU 5, so shifts by 16 to 31 come out wrong in
  Ghidra. `fremu.py` corrects this, too.
- `DIV0S` / `DIV0U` do the whole division in one step in the processor files and `DIV1` to `DIV4S` nothing. The result is
  right, but a mistake in a sequence of division steps goes unnoticed.
- Delay slots (`:D`) belong to the branch before them. Never put a hook between the two, or a branch into the slot.
- Most calls are `ldi:32 address,r12` + `call:D @r12`, the rest `call:D label`. Search for both when you look for callers.
- For patches, `k5mod/fr.py` is a small assembler. Check its output with `frdis.py`.

## Another disassembler

[k10d-firmware-c](https://github.com/Penth4x/k10d-firmware-c) has its own `scripts/frdis.py`: one file, nothing to
install. On the K-5's code (1.8 million instructions, 20 659 functions) it agrees with ours on every instruction and its
length; only the notation differs, for example `ldm1 (0x03)` for `ldm1 (r8, r9)`. Neither met an unknown instruction.
