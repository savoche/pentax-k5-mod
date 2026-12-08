"""The FR assembler and the move wrapper: pinned encodings (no firmware needed).

The wrapper bytes below are the ones flashed and tested on a K-5 (test 10, 2026-12-08); they were checked
instruction by instruction with a disassembler and in a p-code emulator of the FR CPU against the original move
function. This test makes sure the assembler still produces exactly them.
"""
import _fw  # noqa: F401
from k5mod import fr, loupe, shotcount, zoom6

MOVEW_HEX = ('1781170417059f8c1035d442971c07050704cf5d0240a800e204cf6d0240a810e23a9b0d03100140a800e2359b0101e1aa10'
             'e5319b0d03120140a800e22caa10e52a9b0d03040040ca8d1040cb8d10409b0d03080040cacd1040cbcd10409b0d030c0040'
             'cb0d1040cc0d10409b0d03100040cb4d1040cc4d1040c010ca8d1240cb8d124017041705c0159f8c1035d6ac971c07050704'
             '07819720')
# shotcount wrapper + format string, as flashed in test 11 (2026-12-08; checked in the emulator with the camera's own
# sprintf and a RAM snapshot of the body: "VER:1.16 12921")
SHOTCOUNT_HEX = ('9f8c10794fe4aac5e30f9f8cc006c3e404cd9f80a55a5aa5aa0de306c04d00c014f09f85107d06309f8c106e89de970c'
                 '5645523a25642e2530326420256400')
n = 0
assert loupe.build_movew().hex() == MOVEW_HEX; n += 1
assert shotcount.build().hex() == SHOTCOUNT_HEX; n += 1

# single instructions (FR manual encodings)
CASES = [
    (lambda a: a.ldi32(0x1035D442, 'r12'), '9f8c1035d442'),
    (lambda a: a.ldi20(0x310, 'r13'), '9b0d0310'),
    (lambda a: a.ldi8(0xF5, 'r13'), 'cf5d'),
    (lambda a: a.ld13('r4', 'r0'), '0040'),
    (lambda a: a.ldub13('r4', 'r0'), '0240'),
    (lambda a: a.lduh13('r4', 'r0'), '0140'),
    (lambda a: a.st13('r0', 'r4'), '1040'),
    (lambda a: a.stb13('r0', 'r4'), '1240'),
    (lambda a: a.cmpi(1, 'r0'), 'a810'),
    (lambda a: a.cmp('r1', 'r0'), 'aa10'),
    (lambda a: a.push('rp'), '1781'), (lambda a: a.pop('rp'), '0781'),
    (lambda a: a.push('r4'), '1704'), (lambda a: a.pop('r5'), '0705'),
    (lambda a: a.call('r12'), '971c'), (lambda a: a.ret(), '9720'), (lambda a: a.jmp('r12'), '970c'),
    (lambda a: a.ld('r12', 'r13'), '04cd'), (lambda a: a.st('r0', 'r15'), '14f0'),
    (lambda a: a.mov('r5', 'r12'), '8b5c'),
]
for f, exp in CASES:
    a = fr.Asm(0x107D0000); f(a)
    assert a.finish().hex() == exp, (exp, a.finish().hex()); n += 1
# branches: forward and backward displacement
a = fr.Asm(0x1000); a.label('top'); a.b('bra', 'end'); a.ret(); a.b('bne', 'top'); a.label('end')
assert a.finish().hex() == 'e002' + '9720' + 'e3fd', a.finish().hex(); n += 1
# every patch site: original and new have the same length, sites don't overlap, nothing in the flash-writer block
sites = [(zoom6.SITE, len(zoom6.NEW) // 2)] + [(x, len(o) // 2) for x, o, _, _ in loupe.FRAME_F5 + loupe.MF_BRANCHES]
sites += [(c, 6) for c in loupe.MOVE_CALLERS] + [(loupe.MOVEW, len(loupe.build_movew()))]
sites += [(shotcount.HOOK, 6), (shotcount.CAVE, len(shotcount.build()))]
for x, o, nw, _ in loupe.FRAME_F5 + loupe.MF_BRANCHES:
    assert len(o) == len(nw)
sites.sort()
for (a1, l1), (a2, _) in zip(sites, sites[1:]):
    assert a1 + l1 <= a2, hex(a1)
assert all(not (0x100F0000 <= x < 0x10100000) for x, _ in sites); n += 3
print('fr checks passed:', n)
