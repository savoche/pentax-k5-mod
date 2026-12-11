"""The FR assembler and the move wrapper: pinned encodings (no firmware needed).

The wrapper bytes below are the ones flashed and tested on a K-5 (test 10, 2026-12-08); they were checked
instruction by instruction with a disassembler and in a p-code emulator of the FR CPU against the original move
function. This test makes sure the assembler still produces exactly them.
"""
import _fw  # noqa: F401
import hashlib
from k5mod import focus_play, focus_review, fr, lensprofile, loupe, lvfocal, shotcount, zoom6

MOVEW_HEX = ('1781170417059f8c1035d442971c07050704cf5d0240a800e204cf6d0240a810e23a9b0d03100140a800e2359b0101e1aa10'
             'e5319b0d03120140a800e22caa10e52a9b0d03040040ca8d1040cb8d10409b0d03080040cacd1040cbcd10409b0d030c0040'
             'cb0d1040cc0d10409b0d03100040cb4d1040cc4d1040c010ca8d1240cb8d124017041705c0159f8c1035d6ac971c07050704'
             '07819720')
# shotcount wrapper + format string, as flashed in test 11 (2026-12-08; checked in the emulator with the camera's own
# sprintf and a RAM snapshot of the body: "VER:1.16 12921")
SHOTCOUNT_HEX = ('9f8c10794fe4aac5e30f9f8cc006c3e404cd9f80a55a5aa5aa0de306c04d00c014f09f85107d06309f8c106e89de970c'
                 '5645523a25642e2530326420256400')
# lvfocal cave and hooks, as flashed in test 13e (2026-12-09; emulator test with every firmware call stubbed, 1300
# checks: call arguments, frame pointers, rounding, table bounds, null paths, registers as stock at every resume point)
LVFOCAL_HEX = (
               '178117081709170a170ba3d08b489f85015d006c9f8c1022fd86971ca804e3049f8c107d087a970c8b49c00a9f80ffffffff8bf1'
               'cb0ca2c11410c000c04d1010c54d008ba80be3049f8c107d07e4970cc0cd00b0a800e236c4cd00b08bf1cb4ca2c114108bf4c08c'
               'a2c49f8c104930f2971cc0cd00b48bf5c08ca2c59f8c1049100a971cc4cd00b48bf5c08ca2c59f8c1047b4c2971c8b4a8bf1cb0c'
               'a2c114148bf4c08ca2c4c0259f8c1049314c971cc32ca2cac000c64caacae403aecaa010e0fb8b0aa80ae30e8bb4c9459f8c104f'
               '7f3c971cc22caac4e505b4149f8d10771524014aa80ae30c8b94c28d004cc08d01c0c0cd00cc97a0a204c005971ce03d8bf4c68c'
               'a2c49f85107d096c8ba68bf1cb0ca2c10417c04d001014f09f8c106e89de971c8b948bf5c68ca2c59f8c101f698c971c8bf5ca8c'
               'a2c59f800000001014509f800000017cc04d10508b94c28d004cc180a20cc00d01c0c04d00cc97a0a204971c8b94c28d004cc08d'
               '01c0c0cd00cc97a0a204c015971ca330070b070a0709070807819720178117088b489f8c1034abd0971ca804e3058b849f8c107d'
               '0700971c8b840708078117810f078ff0a3fe9f8c1035a236970c178117088b48a805e2069f8c1034abd0971ca804e3068b849f8c'
               '107d0700971ce0168b849f85015d006c9f8c1022fd86971ca804e20c8b408b04c28d004cc08d01c0c0cd00cc97a0a204c015971c'
               '070807819720178117088b489f8c1034abd0971ca804e3058b849f8c107d0700971c8b840708078117810f048ff08b489f8c1034'
               '8724970c17811708170a8b488b5a8b949f8c1034abd0971ca804e2068b848ba59f8c101f698c971c070a07080781972025646d6d'
               '00')
LVFOCAL_HOOKS = [('0x1035a22e', '17810f078ff0a3fe', '9f8c107d0888970c'), ('0x10358de0', '9f85015d006c9f8c1022fd869f1c', '8b848b959f8c107d08ba971ce00b'), ('0x10359b28', '9f8c101f698c', '9f8c107d0940'), ('0x1034871c', '17810f048ff08b48', '9f8c107d090e970c')]
n = 0
assert loupe.build_movew().hex() == MOVEW_HEX; n += 1
assert shotcount.build().hex() == SHOTCOUNT_HEX; n += 1
_c, _h, _ = lvfocal.build()
assert _c.hex() == LVFOCAL_HEX and [(hex(a), o.hex(), nw.hex()) for a, o, nw in _h] == LVFOCAL_HOOKS; n += 1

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
    (lambda a: a.addn('r12', 'r10'), 'a2ca'), (lambda a: a.addni(1, 'r0'), 'a010'), (lambda a: a.subn('r12', 'r10'), 'aeca'),
    (lambda a: a.lsli(1, 'r4'), 'b414'), (lambda a: a.extsh('r0'), '97a0'),
    (lambda a: a.addsp(-0xC0), 'a3d0'), (lambda a: a.addsp(0xC0), 'a330'),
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
sites += [(a, len(o)) for a, o, _ in _h] + [(lvfocal.CAVE, len(_c))]
for x, o, nw, _ in loupe.FRAME_F5 + loupe.MF_BRANCHES:
    assert len(o) == len(nw)
sites.sort()
for (a1, l1), (a2, _) in zip(sites, sites[1:]):
    assert a1 + l1 <= a2, hex(a1)
assert all(not (0x100F0000 <= x < 0x10100000) for x, _ in sites); n += 3
# lensprofile / focuszoom code as tested on a K-5 (tests 23-30, 2026-12-10/11): sha256 over code + hook records
def dig(code, hooks):
    m = hashlib.sha256(code)
    for a_, o_, n_ in hooks:
        m.update(a_.to_bytes(4, 'big') + o_ + n_)
    return m.hexdigest()
PINS = {'lvfocal for lensprofile': (lvfocal.build(lensprofile)[:2], 'b549abd82db9b573f51feb06a8e0455f53a3d9b23ae0ea299345b465d2b4b53f'),
        'lensprofile': (lensprofile.build_main(lvfocal.LP_CAVE)[:2], 'de90faa843b181227e2315feb083d421e53d1e4ab68945e3eea4a1ff4b5d7f54'),
        'lensprofile EXIF': (lensprofile.build_exif()[:2], '46124a7ec11ca184c92d10f701468a2cc40c4cdf8cf7b0608c6d7bb6901c1e47'),
        'focus_review': (focus_review.build()[:2], '982990262d89464cc9567459b15775fb347dfecfcce875eb3b1defc5fec3e7d0'),
        'focus_play': (focus_play.build()[:2], '974e5d2fed0fd3efa1287b1d47d79d185df9534f6d430252b0c38a68734d1d5a')}
for k, ((c_, h_), want) in PINS.items():
    assert dig(c_, h_) == want, k
    n += 1
# all features together (lvfocal in its lensprofile form): no overlapping sites or caves
sites = [(zoom6.SITE, len(zoom6.NEW) // 2)] + [(x, len(o) // 2) for x, o, _, _ in loupe.FRAME_F5 + loupe.MF_BRANCHES]
sites += [(c, 6) for c in loupe.MOVE_CALLERS] + [(loupe.MOVEW, len(loupe.build_movew()))]
sites += [(shotcount.HOOK, 6), (shotcount.CAVE, len(shotcount.build()))]
for (c_, h_), cave in ((lvfocal.build(lensprofile)[:2], lvfocal.LP_CAVE), (lensprofile.build_main(lvfocal.LP_CAVE)[:2], lensprofile.CAVE),
                       (lensprofile.build_exif()[:2], lensprofile.EXIF_CAVE), (focus_review.build()[:2], focus_review.CAVE),
                       (focus_play.build()[:2], focus_play.CAVE)):
    sites += [(a_, len(o_)) for a_, o_, _ in h_] + [(cave, len(c_))]
sites.append((lensprofile.PROF_TAB, 4 + 32 * lensprofile.MAX_LENSES))
sites.sort()
for (a1, l1), (a2, _) in zip(sites, sites[1:]):
    assert a1 + l1 <= a2, hex(a1)
assert all(not (0x100F0000 <= x < 0x10100000) for x, _ in sites); n += 2
# the extra instructions
a = fr.Asm(0x1000); a.and_('r1', 'r2'); a.sth13('r3', 'r4'); a.sth('r5', 'r6'); a.stb('r7', 'r8'); a.mov_rs('rp', 'r9'); a.nop()
assert a.finish().hex() == '8212' + '1143' + '1565' + '1687' + 'b719' + '9fa0'; n += 1
print('fr checks passed:', n)
