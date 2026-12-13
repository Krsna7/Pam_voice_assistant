"""Phone keypad (DTMF) input (features 2.2, 2.3, 2.4, 2.5).

Two uses, decided in code:
- While the caller still has to be verified, digits are their phone number: collected until `#` or a
  quiet spell, then checked like a spoken number (it uses one of the spoken-number attempts).
- Otherwise a digit is a menu key that maps to a transfer target in the profile. A menu key goes through
  the same checks as a spoken request: verification, opening hours, one transfer per call.

Presses are debounced, ignored while a transfer runs, and ignored unless they come from the SIP caller.
Each press is logged as a kind and an outcome, never as digits.
"""
from __future__ import annotations

import asyncio
import logging
import time

import prompt
import tools

logger = logging.getLogger("phone-assistant")


class Keypad:
    def __init__(self, controller) -> None:
        self.c = controller
        self.state = controller.state
        self.profile = controller.profile
        self.cfg = self.profile.keypad if self.profile is not None else None
        self._digits = ""
        self._timer: asyncio.Task | None = None
        self._last: tuple[str, float] = ("", 0.0)
        self.presses = 0
        self.entries = 0
        self.path: list[str] = []  # sub-menu ids the caller has opened, outermost first

    # ---------- wiring ----------
    def enabled(self) -> bool:
        return self.cfg is not None and (bool(self.cfg.menu) or self.cfg.number_entry)

    def on_dtmf(self, event) -> None:
        """Handler for the room's `sip_dtmf_received` event."""
        participant = getattr(event, "participant", None)
        if participant is not None and not _is_sip(participant):
            return  # only the phone caller has a keypad
        asyncio.create_task(self.press(str(getattr(event, "digit", ""))))

    # ---------- one press ----------
    def _mode(self) -> str:
        if self.state.verification_required and not self.state.verified and self.state.attempts < self.state.max_attempts:
            return "entry" if self.cfg.number_entry else "none"
        return "menu" if self.cfg.menu else "none"

    async def press(self, digit: str) -> str:
        """Handle one key. Returns the outcome (also logged); never raises."""
        try:
            return await self._press(digit)
        except Exception:
            logger.exception("[keypad] press failed")
            return "error"

    async def _press(self, digit: str) -> str:
        if self.cfg is None or len(digit) != 1 or digit not in "0123456789*#":
            return self._log("ignored", "bad_key")
        now = time.monotonic()
        if digit == self._last[0] and now - self._last[1] < self.cfg.debounce_s:
            return self._log("ignored", "debounced")
        self._last = (digit, now)
        if self.c._busy():
            return self._log("ignored", "busy")
        self.presses += 1
        self.state.keypad_presses += 1
        mode = self._mode() if not self._digits else "entry"
        if mode == "entry":
            return await self._entry(digit)
        if mode == "menu":
            return await self._menu(digit)
        return self._log("ignored", "no_keypad_use")

    # ---------- number entry (2.4) ----------
    async def _entry(self, digit: str) -> str:
        if digit == "*":
            self._digits = ""
            self._cancel_timer()
            return self._log("entry", "cleared")
        if digit == "#":
            return await self._finish_entry()
        if len(self._digits) >= self.cfg.max_digits:
            return self._log("entry", "too_long")
        self._digits += digit
        self._cancel_timer()
        self._timer = asyncio.create_task(self._entry_timeout())
        return self._log("entry", "digit")  # the digit itself is never logged

    async def _entry_timeout(self) -> None:
        try:
            await asyncio.sleep(self.cfg.entry_timeout_s)
        except asyncio.CancelledError:
            return
        await self._finish_entry()

    def _cancel_timer(self) -> None:
        if self._timer is not None and self._timer is not asyncio.current_task() and not self._timer.done():
            self._timer.cancel()
        self._timer = None

    async def _finish_entry(self) -> str:
        digits, self._digits = self._digits, ""
        self._cancel_timer()
        if not digits:
            return self._log("entry", "empty")
        self.entries += 1
        result = await tools.check_spoken_number(self.state, digits)
        await self.c.tell_model(prompt.keypad_entry_result(result))
        return self._log("entry", result)

    # ---------- menu (2.2, 2.3) ----------
    def _current(self) -> tuple[dict[str, str], str]:
        """The keys and the spoken line of the menu the caller is in."""
        if self.path:
            sub = self.cfg.submenus[self.path[-1]]
            return sub.keys, sub.line
        return self.cfg.menu, self.cfg.menu_line

    async def _say_menu(self) -> None:
        _, line = self._current()
        await self.c.tell_model(prompt.menu_prompt(line))

    async def _menu(self, digit: str) -> str:
        cfg = self.cfg
        keys, _ = self._current()
        if digit == cfg.repeat_key and (cfg.submenus or digit not in keys):
            await self._say_menu()
            return self._log("menu", "repeat")
        if digit == cfg.back_key and cfg.submenus and digit not in keys:
            if self.path:
                self.path.pop()
                await self._say_menu()
                return self._log("menu", "back")
            await self._say_menu()
            return self._log("menu", "repeat")
        value = keys.get(digit)
        if not value:
            await self.c.tell_model(prompt.KEYPAD_UNKNOWN_KEY)
            return self._log("menu", "unmapped_key")
        sub = cfg.submenu_ref(value)
        if sub:
            self.path.append(sub)
            await self._say_menu()
            return self._log("menu", "submenu", depth=len(self.path))
        route = value
        target = self.profile.transfer_targets[route]
        result = await self.c.route(route, source="keypad", reason="requested", summary=f"Pressed key for {target.label}")
        if result != "transferred":
            await self.c.tell_model(prompt.route_refused(result, target.spoken or target.label))
        else:
            self.path.clear()
        return self._log("menu", result, route=route)

    def _log(self, kind: str, outcome: str, **extra) -> str:
        logger.info("[keypad] %s outcome=%s%s", kind, outcome, "".join(f" {k}={v}" for k, v in extra.items()))
        return outcome


def _is_sip(participant) -> bool:
    kind = getattr(participant, "kind", None)
    return kind is None or "SIP" in str(kind).upper()
