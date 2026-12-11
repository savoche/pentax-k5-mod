"""focuszoom: review and playback zoom open at the focus point (instant review: focus_review; PLAY: focus_play)."""
from . import focus_play, focus_review


def apply(img):
    for m in (focus_review, focus_play):
        code, hooks, _ = m.build()[:3]
        img.assert_free(m.CAVE, len(code))
        img.put_free(m.CAVE, code)
        for a, old, new in hooks:
            img.put(a, old, new)
