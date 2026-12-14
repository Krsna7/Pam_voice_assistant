"""Getting through another company's phone menu (features 2.8, 2.9), for outbound calls only.

`press_keys` sends the tones. `IvrWatch` notices a menu that keeps coming back (a loop) or long silence, and tells the
caller code to stop and fail toward a person: the assistant never keeps pressing keys forever. Tested with fakes only.
"""
from __future__ import annotations

import hashlib
import re
import time

from livekit.agents import RunContext, function_tool

from tools import _state

MAX_PRESSES = 12
LOOP_REPEATS = 3
_KEYS = re.compile(r"^[0-9*#]{1,10}$")


def _fingerprint(text: str) -> str:
    words = re.sub(r"[^a-z ]", " ", str(text or "").lower()).split()
    return hashlib.sha1(" ".join(words[:14]).encode()).hexdigest()[:10] if len(words) >= 4 else ""


class IvrWatch:
    def __init__(self, max_presses: int = MAX_PRESSES, loop_repeats: int = LOOP_REPEATS, silence_s: float = 25.0, clock=time.monotonic) -> None:
        self.max_presses, self.loop_repeats, self.silence_s, self.clock = max_presses, loop_repeats, silence_s, clock
        self.presses = 0
        self.seen: dict[str, int] = {}
        self.last_heard = clock()

    def heard(self, text: str) -> str:
        """'ok' or 'loop': the same menu opening has come back `loop_repeats` times."""
        self.last_heard = self.clock()
        fp = _fingerprint(text)
        if not fp:
            return "ok"
        self.seen[fp] = self.seen.get(fp, 0) + 1
        return "loop" if self.seen[fp] >= self.loop_repeats else "ok"

    def silent(self) -> bool:
        return self.clock() - self.last_heard > self.silence_s

    def may_press(self, keys: str) -> tuple[bool, str]:
        if not _KEYS.match(str(keys or "")):
            return False, "only the digits 0 to 9, star and pound, up to ten at a time"
        if self.presses + len(keys) > self.max_presses:
            return False, "too many key presses: stop and ask a person to take over"
        return True, ""


@function_tool
async def press_keys(ctx: RunContext, keys: str) -> str:
    """Press phone keys to choose a menu option on the other side (digits, star, pound)."""
    state = _state(ctx)
    watch = getattr(state, "ivr", None)
    if watch is None:
        return "not_allowed"
    ok, why = watch.may_press(keys)
    if not ok:
        return f"refused: {why}"
    room = getattr(state, "room_obj", None)
    if room is None:
        return "unavailable"
    for k in keys:
        code = {"*": 10, "#": 11}.get(k, int(k) if k.isdigit() else -1)
        await room.local_participant.publish_dtmf(code=code, digit=k)
    watch.presses += len(keys)
    return "pressed"
