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


## `lensprofile`: lenses without contacts — aperture and lens profiles

For K/M lenses (automatic aperture, no contacts) and manual stop-down lenses such as M42. The K-3 feature with the
same purpose is called `amode` and also controls the exposure; the K-5 version doesn't (yet), hence the different
name. Needs `lvfocal`.

### What you get

- **Aperture on the rear dial.** With such a lens in Av or M, the rear dial sets the aperture you are using. The steps
  are the camera's own 1/2- or 1/3-stop values (custom setting EV Steps). The value is shown where the camera shows the
  F-number (status screen and Live View) and goes into the pictures as EXIF FNumber. The rear dial is left alone while
  +/- is held (EV compensation).
- **Lens profiles.** Press the bin (delete) button to choose a lens from your list with the rear dial (`none`
  first); press it again to finish. The name shows in Live View while choosing (`> name`) and for 3 s after a change,
  then the focal length again. A profile
  - limits the aperture to the lens's maximum (its exact value is the first step, e.g. f/1.2 on 1/2 stops),
  - sets the Shake Reduction focal length to the nearest value the camera offers,
  - goes into the pictures as EXIF LensModel (the lens name, up to 24 characters).
- The chosen profile is kept over power-off.
- **Unchanged:** exposure (the camera meters stopped down, as stock), lenses with contacts, other modes.

### Lens list

One lens per line, `name with the focal length, max aperture, kind` — see [lenses-example.txt](lenses-example.txt).
The name must contain the focal length (`50mm`, `50 mm`, `28-80mm` takes the first number, or `50 f/`); kind S
(K/M lenses) or M (manual stop-down); A lines (lenses with contacts) are skipped. Up to 50 lenses; longer names are
shortened (`Carl Zeiss` → `CZ`, then words without digits are dropped from the end). The web builder has the same
parser (`tests/test_web_builder.py` compares them on 1500 random lists).

### How it works

- **Screen events** go through the forwarder 0x1022FC6C (rear dial 0x2F/0x30, bin button 0x10) for the Live View,
  status and info screens. Lens type 0x104F1B44(cam) == 2 (no contacts), mode 0x104F1CDE(cam) Av (4) or M (5).
  +/- is the switch-information item 0x17 (read as the camera's API 0x104F1814 does).
- **Displayed F-number:** the F×10 getter 0x104F2406 returns the chosen aperture for such a lens; the status screen
  (0x1027F39E) and Live View (0x103534E8) "no aperture" branches are taken out for it.
- **State** in RAM at 0xC003CC80 (bump-arena tail; used only while the arena high-water mark 0xC0004F54 is below
  0x18000): aperture F×10, profile, choose mode, time stamp. The profile is saved in global setting 0x11D (unused by
  the firmware) with 0x104F7F28 and restored on first use.
- **Profile table** at 0x107D1100: u32 count, then 32-byte entries (name[26], SR focal index, 0, focal mm u16,
  max aperture ×10 u16).
- **EXIF:** FNumber at 0x10580C84 (the value the writer gets is 0 for such a lens; the chosen aperture is used
  instead). The K-5 firmware has no LensModel tag (EXIF 2.21): the seven EXIF IFD builders append, after 0xA40C, a
  26-byte ASCII entry; the value dispatcher 0x1058087E writes it as LensModel 0xA434 with the profile name, or as an
  empty hidden tag 0xA4FF when there is no profile (a tag's presence is fixed when the list is built).
- **Live View name:** lvfocal (built in its lensprofile form at 0x107D2000) shows the name instead of the focal length.
- Code at 0x107D0A00 and 0x107D1800 (unused areas).

### Known limits

- Tested on one body with the author's lenses (tests 20b–23, 2026-12-10/11).
- Without a profile, every picture carries the hidden empty 26-byte 0xA4FF entry.
- Going from a profile back to `none` leaves the Shake Reduction focal length at the last value passed.
- In-camera RAW development may write the currently chosen profile.

## `focuszoom`: zoom opens at the focus point

In instant review and in playback (PLAY), zooming in with the rear dial opens at the focus point instead of the
centre (the K-3 II mod has a similar feature):

- **Live View pictures:** the AF frame (the one stored as MakerNote 0x0231).
- **Viewfinder pictures** with AF point Select: the selected point. The positions of the 11 points were measured on
  a K-5 (target shots under each point, 50 mm). AF point Auto and Spot: the centre, as stock.
- **Playback, going to the next picture while zoomed:** that picture's focus point. If you moved the zoomed area with
  the 4-way keys, the camera's own behaviour applies instead: the same area is kept on every picture (for comparing),
  until you zoom out and in again or leave playback. Changing the magnification is not a move.
- Zooming further, scrolling, the green button, thumbnails and INFO are unchanged.

### How it works

- **Instant review** (`k5mod/focus_review.py`, code at 0x107D1A00). When a picture is written, the MakerNote setters
  for 0x0231 (0x1058830E) and 0x000E AF point selected (0x10585BE6) copy the shot's AF data into a small record in RAM
  (0xC003C000). The review screen's zoom command (0x1025FF3E, level += step) sets the screen's centre (+0xF0/+0xF2)
  from it on the first zoom-in after the shot, clamped to half the new window.
- **Playback** (`k5mod/focus_play.py`, code at 0x107D2400). PLAY zooms with a global zoom object (0xC000D818). When it
  opens the zoom (0x10597AF2 called from 0x10597AE4, centre 0), the JPEG being shown is in memory (pointer at
  0xC005F628); the patch reads IFD0 → Exif IFD → MakerNote itself, every offset checked against the APP1 length:
  0x000E = 0 means a Live View picture (frame 0x0231), 1..11 the viewfinder point. The centre is written before the
  camera's recalculation (0x10598F98), which keeps a non-zero centre. When the buffer has been reused (zoom out to the
  smallest step and in again), the last point found is used again unless another picture was loaded (the two stores
  of the buffer pointer, 0x105A2876 / 0x105A2A3E, count pictures). Browsing while zoomed: the camera then puts back the
  area it remembers with SetCentre 0x10598464; the patch replaces it with the new focus point unless that area
  differs from the camera's last fresh zoom/magnification position (= you moved it).
- Records in RAM at 0xC003C000 / 0xC003C100 (bump-arena tail, used only while the arena high-water mark is below
  0x18000).

### Known limits

- Tested on one body (tests 24c–30, 2026-12-11), JPEG pictures. Viewfinder AF point Auto: centre (the K-5 MakerNote
  doesn't record which point the camera chose).
- Zoomed far out (around 1.4x) the view no longer follows the focus point when browsing (hardly relevant there).
