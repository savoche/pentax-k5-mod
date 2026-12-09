# Features

All addresses are in the main firmware image, loaded at 0x10000000 (file offset = address − 0x10000000).
`obj` is the Live View object.

## `zoom6`: magnifier starts at 6x

![zoom6: magnifier steps](images/zoom6.svg)

The magnify button in Live View cycles 6x → 4x → 2x → off (stock: 2x → 4x → 6x → off). Case 0 of the zoom-step
function 0x10358648 now steps `idx == 0 ? 3 : idx − 1` instead of `idx + 1 > max ? 0 : idx + 1`.

## `loupe`: focus frame in manual focus

Same name as the K-3 feature with the same purpose ([pentax-k3-mod](https://github.com/savoche/pentax-k3-mod)); on the K-5 it uses the camera's own Live View focus frame.

![loupe: focus frame and magnifier in manual focus](images/loupe.svg)

### What you get

- **Focus frame in MF.** Choose a Live View AF method that has a movable focus frame. In AF this is stock behaviour;
  with the mod it also works with the body switch at MF and with manual lenses:
  - the frame is shown;
  - hold OK to switch the 4-way keys to moving the frame (arrows appear; hold OK again to leave);
  - the arrows turn green in the direction you move when you hold a key (a short press keeps them white);
  - the magnifier opens at the frame, the magnified view can be moved, and the frame keeps its position when the
    magnifier closes;
  - switching AF → MF keeps the frame where it was. Passing AF.C on the way still centres it (stock).
- **Unchanged:** AF behaviour, half-press, shooting.

### How it works

- `obj+0xF5` holds the focus mode (0 MF, 1 AF.S, 2 AF.C); `obj+0xF6` is 1 with an AF lens and 2 with a lens without
  AF contacts.
- **F5 checks (13 sites).** Several Live View paths allowed the frame only for `F5 == 1`; they now test `F5 != 2`,
  so MF behaves like AF.S. Among them: the OK frame-mode toggle 0x1035D302, the zoom start 0x10358B50, the Live View
  update and message handlers.
- **Move without a contrast-AF reply.** The frame move 0x1035D442 computes the new rectangle (`obj+0x304`) and sends
  it to the contrast-AF task. In AF the task's reply makes it the shown frame (`obj+0xA8`, copy at `+0xB8`) and
  redraws the frame and arrows. In MF no reply comes. The three callers of 0x1035D442 (0x1034987A, 0x1034EDEC,
  0x1034EDFE) therefore call a small wrapper at 0x107D0400 (an unused area). It runs the move; then, for MF or a lens
  without AF contacts, it copies the rectangle to the shown one and calls the frame/arrow drawer 0x1035D6AC(obj, 1).
- **Explicit MF branches bypassed (6 sites):**

  | Site | Function | Branch bypassed |
  |---|---|---|
  | 0x1035A2D6 | frame visibility 0x1035A22E | hide frame and arrows in MF |
  | 0x10358AB4 | magnifier position 0x10358AA0 | centre in MF |
  | 0x10349C66 | Live View message handler | move the frame to the centre in MF |
  | 0x1035D0E8, 0x1035D104 | frame placement 0x1035CF5E | erase the arrows in MF |
  | 0x103489A6 | Live View update | turn frame mode off and hide the frame when the focus mode changes to MF |

  The MF predicate itself (0x1035AA36) is unchanged; it has other users.

### Known limits

- Tested on one body with an AF lens (body at MF) and with a manual lens.

## `shotcount`: shutter count on the version screen

Switch the camera on while holding MENU (with no firmware file on the card). The version screen ("PENTAX K-5" /
"VER:1.16") then shows the shutter count after the version: `VER:1.16 12345`. Same name as the K-3 feature, which shows
the count in MENU › Firmware Info.

![shotcount: shutter count on the version screen](images/shotcount.svg)

### How it works

- The version line is formatted by the firmware's sprintf 0x106E89DE at 0x105E6514 (version screen 0x105E6480, format
  `VER:%d.%02d` at 0x10794FE4). That call goes through a small wrapper at 0x107D0600 (an unused area). For this format,
  the wrapper passes its own format `VER:%d.%02d %d` and the shutter count as the extra (stack) argument, as the
  screen's detailed variant does for its extra values, then jumps to sprintf. Other formats are passed through
  unchanged.
- The count is the second word of the camera data block the firmware copies from its flash data area to 0xC006C3E4 at
  start-up (magic 0xA55A5AA5 at both ends). It is the count saved at the last power-off, so it equals the count of the
  last picture. If the magic is missing, the line stays `VER:1.16`.

## `lvfocal`: focal length in Live View

The focal length is shown at the bottom left of the Live View screen, just above the info line, e.g. `43mm`
(same name as the K-3 feature). It follows the zoom ring. With a lens that reports no focal length (manual lenses,
or no contacts) it shows the focal length entered for Shake Reduction at power-on. While the magnifier is on, the
place shows the magnifier's own `x6` / `x4` / `x2` label as before.

![lvfocal: focal length in Live View](images/lvfocal.svg)

### How it works

- **Value.** The same sequence the camera's UI code uses (0x105D10F0): a lens-data object on the stack (constructor
  0x104930F2), a snapshot of the current lens data 0x1049100A([cam+0xC], buffer), the focal length x100 from
  0x1047B4C2 (the function EXIF uses too), then the destructor 0x1049314C. cam = [Live View object + 0x54].
  Rounded to mm. If it is 0, Shake Reduction setting 0x94 indexes the u16 focal-length table at 0x10771524
  (34 entries, 8..800 mm).
- **Where.** Live View has one text element on the normal screen that the firmware uses only while magnifying:
  the magnifier label (element 0x15D006C, "x%d"). Whenever the firmware would hide it, lvfocal sets its text, moves
  it to (16, 380) on the 720x480 screen (element vtable: set position +0x18/+0x1C with a pointer to {x, y}; show
  +8/+0xC) and shows it. The element holds 26 characters per line.
- **When.** The routine (code at 0x107D0700, an unused area) runs from four hooks:

  | Hook | Where | Effect |
  |---|---|---|
  | A | prologue of the frame-visibility function 0x1035A22E | update, unless magnified (0x1034ABD0) |
  | B | the label's show call in 0x10358D50 (at 0x10358DE0) | magnified: stock "show"; otherwise update |
  | C | the label's set-text call in 0x10359ACC (at 0x10359B28) | `x%d` is written only while magnified (the firmware calls it once more with `x1` when the loupe closes) |
  | D | prologue of the Live View update method 0x1034871C | update, unless magnified, so the value follows the zoom ring |

### Known limits

- Tested on one body with a zoom lens, the FA 43 and a manual lens.
- The text is refreshed whenever Live View updates; no flicker or lag was seen.

