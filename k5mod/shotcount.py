"""Shutter count on the K-5 version screen (switch on with MENU held): "VER:1.16" becomes "VER:1.16 12345".

The version line is formatted by sprintf 0x106E89DE(buf, fmt, major, minor) at 0x105E6514 in the version screen
0x105E6480 (format "VER:%d.%02d" at 0x10794FE4; the detailed variant uses other formats and is left alone).
That call goes through a small wrapper: for the "VER:%d.%02d" format it passes our format "VER:%d.%02d %d" and the
shutter count as the fifth argument (the caller's outgoing stack slot @r15, as the detailed variant does for its
extra arguments), then jumps to sprintf.

The shutter count is the second word of the 0x90-byte camera data block the firmware keeps at 0xC006C3E4
(copied from the flash data area; magic 0xA55A5AA5 at both ends). It holds the count saved at the last power off,
which is the current count when the version screen shows at power on. If the magic is missing, the line is left as
it was.
"""
from .fr import Asm
from .target import A, HX, R

HOOK = A(0x105E6514)                      # ldi:32 0x106E89DE,r12 (then call:D @r12; mov r8,r4)
SPRINTF = A(0x106E89DE)
VER_FMT = A(0x10794FE4)                   # "VER:%d.%02d"
BLOCK, MAGIC = R(0xC006C3E4), 0xA55A5AA5  # camera data block; shutter count at +4
CAVE = 0x107D0600
FMT = b'VER:%d.%02d %d\x00'


def build():
    a = Asm(CAVE)
    a.ldi32(VER_FMT, 'r12'); a.cmp('r12', 'r5'); a.b('bne', 'go')
    a.ldi32(BLOCK, 'r12'); a.ld('r12', 'r13'); a.ldi32(MAGIC, 'r0'); a.cmp('r0', 'r13'); a.b('bne', 'go')
    a.ldi8(4, 'r13'); a.ld13('r12', 'r0'); a.st('r0', 'r15')            # 5th sprintf argument: the count
    a.ldi32(0, 'r5'); fix = len(a.code) - 4                                # r5 = our format (address below)
    a.label('go')
    a.ldi32(SPRINTF, 'r12'); a.jmp('r12')
    while (CAVE + len(a.code)) % 4:
        a.emit(b'\x9f\xa0')
    fmt_addr = CAVE + len(a.code)
    a.emit(FMT)
    code = bytearray(a.finish())
    code[fix:fix + 4] = fmt_addr.to_bytes(4, 'big')
    return bytes(code)


def apply(img):
    code = build()
    img.assert_free(CAVE, 0x100)
    img.put_free(CAVE, code)
    img.put(HOOK, HX('9f8c') + SPRINTF.to_bytes(4, 'big'), HX('9f8c') + CAVE.to_bytes(4, 'big'))
