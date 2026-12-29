# Notes for developers: the K-5 firmware and its relatives

What we learned while making this mod, for anyone who wants to port it or start on another PRIME II body.
Addresses are for the **K-5 with firmware 1.16** unless stated otherwise.

How sure we are: **[camera]** = seen on a real K-5; everything else comes from reading the code or running it in the
emulator. No Ricoh code or data is included. Please don't share firmware images or memory dumps.

- [Relatives](#relatives)
- [Update file](#update-file)
- [Two processors](#two-processors)
- [Memory](#memory)
- [Reading memory over USB](#reading-memory-over-usb)
- [Buttons, dials and screens](#buttons-dials-and-screens)
- [Settings and status](#settings-and-status)
- [EXIF](#exif)
- [Dead ends](#dead-ends)
- [Way of working](#way-of-working)
- [The K-5 II / K-5 IIs port](#the-k-5-ii--k-5-iis-port)

## Relatives

**K-5 II / K-5 IIs (1.07): very close.** Same file format plus one more image, same processor. `research/match.py`
looks up the 108 addresses this mod uses outside its own free space: 99 turn up in exactly one place in the K-5 II's
1.07, almost all of them with 64 identical halfwords (apart from addresses in the code). The rest are mostly data
tables, plus a few functions that exist more than once. The shift grows through the image: +0x474 around 0x1022xxxx,
+0x1890 in the Live View code (0x1034xxxx), +0x441C in the USB code (0x105Exxxx).
The six features **build for both and pass the emulator tests, but nobody has flashed one**; see
[The K-5 II / K-5 IIs port](#the-k-5-ii--k-5-iis-port).

**K10D:** Penth4x's [k10d-firmware-c](https://github.com/Penth4x/k10d-firmware-c) reconstructs its firmware in C, with
an emulator that boots it and a GCC for FR code. The K10D also has a main and a control processor, and the updater
has much in common with the K-5's. Its `docs/` are worth reading before you start.

**K-7, K-r, K-x, 645D:** not looked at. If they are Fujitsu FR as well, the tools and the way of working should
apply, but expect to find every address again.

**K-3 and later** are ARM. Nothing here carries over except the ideas; see
[pentax-k3-mod](https://github.com/savoche/pentax-k3-mod).

```sh
python pfwcrypt/pfwcrypt.py fwdc209b.bin k5_dec.bin        # K-5 1.16
python pfwcrypt/pfwcrypt.py fwdc216b.bin k52_dec.bin       # K-5 II 1.07
python research/match.py k5_dec.bin k52_dec.bin            # every address used in k5mod/
```

## Update file

Big-endian, not compressed, obfuscated with a keyed XOR (`pfwcrypt/`).

| Offset | Size | K-5 `fwdc209b.bin` | Clear part |
|---|---|---|---|
| 0x000000 | 0xA00000 | main firmware, runs from flash at 0x10000000 | first 0x100 bytes |
| 0xA00000 | 0x80000 | control processor | first 0x80 bytes |
| 0xA80000 | 0x40000 | K-5 II only: a third image, which starts like an ARM Cortex-M program | – |

- **Checksum:** the sum of all big-endian 32-bit words of each image is 0. The compensation word of the main image is
  at 0xFC, that of the control processor at 0x7C of its image. The camera accepts a modified file with the same
  version number **[camera]**. We found no signature.
- **Header:** model code at 0x10 (0x1F9 K-5, 0x218 K-5 II, 0x21D K-5 IIs), model name, then `Version x.xx`.
- **Markers:** the model code twice as 16-bit words, then A55A5AA5, at 0x1F8, 0xFFFF0, 0x7FFFF8, 0x800008 and 0x9FFFF8
  of the main image, on all three cameras. Leave them alone.
- **Boot area 0x0F0000–0x0FFFFF: never touch it.** It holds the code that writes the flash, and a rescue loader
  (0x100F0CA4) that needs no working main firmware. Penth4x found it in the K10D
  ([recovery.md](https://github.com/Penth4x/k10d-firmware-c/blob/master/docs/recovery.md)); the K-5's works the same
  way, and the K-5 II's code is identical at the same place. It runs only if two input lines have the right level at
  power-on (0x5A3 bit 6 low, 0x5A8 bit 0 high). It then reads the first 10 MB of the card directly, without a file
  system, and compares the model code with the one in flash. **Nobody knows yet which lines these are, and it has never
  been tried**, so still assume that a camera that doesn't start can't be rescued.
- **Free space** (all 0xFF): 0x107C5796 + 0x3A862 bytes and 0x109E3BEC + 0x1C404. The mod uses the first one.
- **Menu texts** are strings with 9 subtracted from every byte, so a search for plain text finds nothing.

## Two processors

- The **main processor** (Fujitsu FR; Ricoh's texts call it DSP) does Live View, menus, playback, image files
  and USB. We don't know the exact core. The code we walked through uses only instructions that tools for the older
  FR60 also know, so those tools work here.
- A separate **control processor** (also FR code) does viewfinder metering and exposure, the metering lever, the mode
  dial and the **aperture lever**.
- They exchange short messages: sending goes through 0x1048E598, receiving through 0x104919A6. A message has a
  command, a data pointer and a size. The commands we logged carry 14 bytes **[camera]**.
- Sent: 0x05 = settings blocks 0 to 5 (block 0, byte 4 is exposure compensation, 0x40 = 0); 0x01 = state changes,
  also at each shot; 0x03 = remaining shots.
- Received: record type 1 = switches and dials, type 3 = status, 0x19 bytes. In type 3, byte 0xD bits 4–7 are the
  metering mode in use (0 multi, 1 centre, 2 spot) and byte 7 bit 7 is "lens with contacts" **[camera]**.

A mistake in the control processor's firmware could affect power, shutter and mirror. We have never changed it.

## Memory

| What | Where |
|---|---|
| Firmware image | 0x10000000–0x109FFFFF |
| Initialised data | 0xC0004590, 0x4E18 bytes, copied from 0x1000A988 |
| Zeroed data | 0xC00093A8–0xC00772BC |
| Table of heap pools | 0xC000A06C, 8 entries of 0x14 bytes: used, first, last, id |
| Pool used by `operator new` | 0x80300000–0x806FFFFF **[camera]** |
| Large pools | 0xC0900000–0xC097FFFF, 0xC0980000–0xDFFFFFFF **[camera]** |
| Milliseconds since start | 0x6A01423C |

The mod keeps its few bytes of state near 0xC003CC80, at the end of a buffer (0xC0023CA4 + 0x19000).

## Reading memory over USB

`research/k5usb.py` reads a running camera **[camera]**. It is the best help there is: check what was really flashed,
find objects in RAM, or let a test build write a log to RAM and fetch it afterwards.

- USB mode MSC and Pentax's vendor SCSI commands, the ones pkTriggerCord uses. Opcode table 0x10795FEC, handler
  0x105EC3F0, command group 6 at 0x105FE68A.
- While the cable is in, the camera is a card reader. Take the pictures first, leave it switched on and plug in.

| Step | Command block | Data |
|---|---|---|
| Arguments | `F0 4F 00 00 08 00 00 00` | out: address, length (32-bit **big-endian**; the K-3 wants little-endian) |
| Store them | `F0 24 06 00 08 00 00 00` | – |
| Status | `F0 26 00 00 00 00 00 00` | in: 8 bytes; byte 7 = 1 busy, 0 ok, other = error |
| Read | `F0 24 06 02 00 00 00 00` | in: `length` bytes |

- Reads up to 0x1000 bytes work. The address must be divisible by 4, otherwise the data comes back shifted.
- **The camera checks nothing.** An unmapped address could hang it. The same command group can also change memory, so
  don't try out other commands.

## Buttons, dials and screens

Every screen object gets numbered events through 0x1022FC6C(screen, event, parameter) **[camera]**:

| Event | | Event | |
|---|---|---|---|
| 0x2D / 0x2E | front dial right / left | 0x15 | AE-L |
| 0x2F / 0x30 | rear dial right / left | 0x16 | green button |
| 0x05 | OK | 0x17 | preview |
| 0x07–0x0A | arrow keys | 0x0D | +/- |
| 0x10 | delete (bin) | 0x0F | RAW/Fx |

- For the dials the parameter is the number of clicks since the last event.
- The events mean "function", not "switch". A half-press gives 0x00 or 0x04 depending on the settings, and in manual
  focus only the first one gives an event at all. There is no event for letting go.

| Screen | How to recognise it (first word of the object) |
|---|---|
| Live View | 0x1072BFC4; event function 0x1034DF52; magnifier step at +0x336 |
| Status screen | 0x10711130 (0x10708E20 with the display switched off) |
| Instant review | 0x1070D460; event function 0x1025DA06 |
| Playback | 0x1072BBB8 |

## Settings and status

`cam` = [screen + 0x54].

| What | Where |
|---|---|
| Read / write a setting | 0x104F7F3C(cam, id) / 0x104F7F28 |
| Settings kept over power-off, ids 0x100–0x1AF | store + 0x11C + (id − 0x100), store = [cam + 0x10] |
| Ids below 0x100 | stored once per user mode |
| Exposure mode | 0x104F1CDE(cam): P 0, Sv 1, Tv 2, TAv 3, Av 4, M 5, B 6, X 7, green 8, video 30 |
| Lens | 0x104F1B44(cam): 1 with contacts, 2 without |
| Aperture × 10 | 0x104F2406 |
| EV Steps | id 0xC9: 0 = 1/2, 1 = 1/3 |

The mod stores the lens profile in id 0x11D. These ids were also 0 on our camera and never named in the code as a
constant: 0x119, 0x11E, 0x11F, 0x14F, 0x15B, 0x16D–0x16F, 0x177, 0x17F, 0x182, 0x183, 0x185–0x187, 0x19A,
0x1A1–0x1A3. Tables could still use them, so check a value before you trust it.

## EXIF

- 0x1058087E(provider, tag) fills in the value of a tag. FNumber goes to 0x10580C26, ExposureTime to 0x10580B0C,
  FocalLength to 0x10580FE2.
- Tags are created by 0x105680E4 and added to a list by 0x10568A7E. The firmware has no LensModel (0xA434). Seven
  functions build the EXIF list, and `lensprofile` changes all of them.
- The lists are built once and used for many pictures. Whether a tag is there and how long it is can't change from
  picture to picture, only its contents.
- MakerNote: 0x003F lens type; 0x000E AF point (0 for a Live View picture); 0x0231 AF frame in 720 × 480.

## Dead ends

- **Av exposure for K/M lenses** (stop down at the shot): the control processor moves the aperture lever and gets no
  order for it from the main processor. Commands are the same for f/2.8 and f/8, and in Av and M **[camera]**.
- **Multi-segment metering without lens contacts:** the control processor already reports centre-weighted, whatever
  the lever says **[camera]**.
- **Focus peaking:** neither the K-5 nor the K-5 II has any, so there is no code to switch on.
- **Text in the status screen:** writing our own text into element 0x470070 locked up the camera **[camera]**.
- **Magnifier on half-press:** see the events above; it would need the switch state itself.

## Way of working

1. Start with a harmless change, such as a menu text, to prove that the file is accepted.
2. Find the place by reading code, then prove it with a build that only **logs** to RAM; read the log over USB.
3. Run the new code in the emulator together with the original code around it, including bad pointers and every way
   out of the function.
4. Check the original bytes before patching (`k5mod/firmware.py` refuses anything unexpected) and compare the
   finished file with the official one: only the intended bytes and the compensation word may differ.
5. Change one thing per test build, and keep the official file on a second card.

## The K-5 II / K-5 IIs port

**Emulator only: nothing here has run on a K-5 II or K-5 IIs.**

The feature modules keep their K-5 1.16 addresses. `k5mod/target.py` translates them when a module is loaded for another
camera; for the K-5 it changes nothing, and the K-5 images are the same as before, byte for byte.

- **Code and tables:** `k5mod/addr_map.json`, K-5 address → [K-5 II, K-5 IIs, how it was found]. Code was found by
  aligning the images around the address ("code": equal halfwords before + after it), and data and functions by looking
  at what the matching `ldi:32` instructions load ("refs": how many agree). `research/match.py` works differently and
  finds 98 of the 107 in exactly one place, always the same one. For the others it finds several places or none (tables),
  or they are the two below.
- **K-5 II and K-5 IIs** have the same code, but from about 0x1058xxxx on some of it is 2 or 4 bytes apart. RAM is the same.
- **RAM** has moved in places: the camera data block with the shutter count is at 0xC006C774, and the buffer whose end
  holds our state starts at 0xC0023F18 instead of 0xC0023CA4.
- **Structures:** the block with the Live View byte and the AF frame has grown by 4 bytes (0x738 → 0x73C), and so has the
  one with the file buffer pointer (0x3A8 → 0x3AC).
- **AF point (`focuszoom`), the one place with different code:** on the K-5 every case of the MakerNote 0x000E setter ends
  in a common tail, where the hook is. On the K-5 II / IIs the viewfinder case writes the tag itself, in the function at
  0x1058DFD8, with the tag in r11 instead of r9. The hook is there. `match.py` finds the old tail, which this case no
  longer uses.
- **Checksum:** the compensation is written to 0x7DFFFC, at the end of the free 64 KiB our code is in, so the start-up
  sector stays as Ricoh shipped it. On the K-5 it stays at 0xFC, as tested.

Still open: somebody who tests it, one small feature first (`zoom6` or `shotcount`). Whether the AF points are numbered as
on the K-5 is an assumption. The browser builder is for the K-5 only.
