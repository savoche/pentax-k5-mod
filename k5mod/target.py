"""The camera a patch is built for: K-5 1.16 (default), K-5 II 1.07 or K-5 IIs 1.07.

The feature modules keep the K-5 1.16 addresses they were written with, wrapped in
    A(addr)     a ROM address (code or table)
    R(addr)     a RAM address
    HX('hex')   original / new code bytes; addresses loaded by ldi:32 inside them are translated
    V(k5, ii)   a value that differs between the K-5 and the K-5 II / IIs
For the K-5 all of them return their argument, so the K-5 build doesn't change. For the K-5 II / IIs, ROM addresses
come from addr_map.json: K-5 address -> [K-5 II, K-5 IIs, how it was found]. See docs/porting.md.

Addresses are resolved when a feature module is imported, so call select() first; one camera per process.
"""
import json
import os
import struct
from collections import namedtuple

Model = namedtuple('Model', 'key name version fw size sha256 model_id column cksum_word')
MODELS = {m.key: m for m in (
    Model('k5', 'K-5', '1.16', 'fwdc209b.bin', 0xA80000,
          'ac347bdcc9f80cce63fe13f7546223616f29812eafec8aaf95ce14da12b7bfd6', 0x1F9, None, 0xFC),
    # correction word at the end of the free 64 KiB sector our code is in: the start-up sector stays as shipped
    Model('k5ii', 'K-5 II', '1.07', 'fwdc216b.bin', 0xAC0000,
          '661f84e0b5de45c082f8b0cbb11124509f6690777fe79747bc03fb71bd4c2d04', 0x218, 0, 0x7DFFFC),
    Model('k5iis', 'K-5 IIs', '1.07', 'fwdc218b.bin', 0xAC0000,
          '36b626a9ecd02e22161a1f3ef4e764f7641c2565bb82c866977aeb9eaad5ac97', 0x21D, 1, 0x7DFFFC),
)}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'addr_map.json'), encoding='utf-8') as _f:
    ADDR = json.load(_f)
model = MODELS['k5']
_used = False                                     # an address was resolved: too late to change the camera

# RAM, K-5 -> K-5 II / IIs (the same on both)
ARENA, ARENA_SIZE, ARENA_SHIFT = 0xC0023CA4, 0x19000, 0xC0023F18 - 0xC0023CA4    # buffer whose tail holds our state
RAM = {
    0xC0004F54: 0xC0004F54,                       # high-water mark of that buffer
    0x6A01423C: 0x6A01423C,                       # milliseconds since start
    0xC0980000: 0xC0980000,                       # image buffer pool
    0xC006C3E4: 0xC006C774,                       # camera data block (shutter count)
    0xC000D818: 0xC000D8FC + 0x7C,                # playback zoom object: singleton + 0x7C
    0xC005F628: 0xC005F574 + 0x3AC,               # file buffer pointer: singleton + 0x3AC (K-5: 0xC005F280 + 0x3A8)
}


def select(key):
    global model
    if _used and key != model.key:
        raise RuntimeError(f'the feature modules are already loaded for the {model.name}')
    model = MODELS[key]


def _k5():
    global _used
    _used = True
    return model.column is None


def A(a):
    return a if _k5() else int(ADDR['%08X' % a][model.column], 16)


def R(a):
    if _k5():
        return a
    if a in RAM:
        return RAM[a]
    if not ARENA <= a < ARENA + ARENA_SIZE:
        raise KeyError(f'{a:#x}: no {model.name} address for this RAM address')
    return a + ARENA_SHIFT


def V(k5, ii):
    return k5 if _k5() else ii


def HX(hexstr):
    b = bytearray(bytes.fromhex(hexstr))
    o = 0
    while not _k5() and o + 6 <= len(b):
        w, v = struct.unpack_from('>HI', b, o)
        if w & 0xFFF0 == 0x9F80:                  # ldi:32 #v,Ri
            if 0x10000000 <= v < 0x10A00000:
                struct.pack_into('>I', b, o + 2, A(v))
            o += 6
        else:
            o += 2
    return bytes(b)
