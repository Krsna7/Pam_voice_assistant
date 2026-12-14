"""Step-up verification for sensitive actions (features 3.7, 18.16): a PIN, a date of birth or a one-time code.

The caller ID check already ran. This is the second factor before a payment link or an account change. Three tries,
then locked for the call. The answer comes from the business's own record (the contact connector) or, for a shared
PIN, from the environment, and is compared in constant time. Nothing here logs what the caller said.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import time

MAX_TRIES = 3
CODE_TTL_S = 300


def _norm(kind: str, value: str) -> str:
    v = str(value or "")
    if kind == "dob":
        import dates

        r = dates.resolve(v)  # "march 4 1985" has no year support in dates; accept ISO or digits
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", v)
        if m:
            return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", v)
        if m:
            return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
        return re.sub(r"\W", "", v.lower())
    return re.sub(r"\D", "", v) if kind in ("pin", "code", "last4") else v.strip().lower()


def _same(a: str, b: str) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(hashlib.sha256(a.encode()).digest(), hashlib.sha256(b.encode()).digest())


class StepUp:
    def __init__(self, state, kind: str, *, contacts=None, sms=None, pin_env: str = "", clock=time.monotonic) -> None:
        self.state, self.kind, self.contacts, self.sms, self.pin_env, self.clock = state, kind, contacts, sms, pin_env, clock
        self.tries = 0
        self._code_hash = ""
        self._code_until = 0.0

    def required(self) -> bool:
        return self.kind != "none"

    def locked(self) -> bool:
        return self.tries >= MAX_TRIES

    async def send_code(self, to: str) -> bool:
        if self.kind != "code" or self.sms is None or not to:
            return False
        code = f"{secrets.randbelow(10**6):06d}"
        self._code_hash = hashlib.sha256(code.encode()).hexdigest()
        self._code_until = self.clock() + CODE_TTL_S
        await self.sms.send(to, f"Your verification code is {code}. It expires in 5 minutes.", f"code-{self.state.room}-{self.tries}-{int(self.clock())}")
        return True

    async def check(self, value: str) -> str:
        """'ok' | 'wrong' | 'locked' | 'unavailable'."""
        s = self.state
        if self.locked():
            return "locked"
        got = _norm(self.kind if self.kind != "code" else "code", value)
        want = ""
        if self.kind == "pin":
            want = _norm("pin", os.getenv(self.pin_env, "") if self.pin_env else "")
            if not want and self.contacts is not None:
                rec = await self.contacts.find(getattr(s, "caller_key", "")) or {}
                want = _norm("pin", rec.get("pin", ""))
        elif self.kind == "dob":
            rec = (await self.contacts.find(getattr(s, "caller_key", "")) if self.contacts is not None else None) or {}
            want = _norm("dob", rec.get("dob", ""))
        elif self.kind == "code":
            if not self._code_hash or self.clock() > self._code_until:
                return "unavailable"
            ok = hmac.compare_digest(hashlib.sha256(got.encode()).hexdigest(), self._code_hash)
            self.tries += 0 if ok else 1
            if ok:
                s.step_up_ok = True
                return "ok"
            return "locked" if self.locked() else "wrong"
        if not want:
            return "unavailable"
        if _same(got, want):
            s.step_up_ok = True
            return "ok"
        self.tries += 1
        return "locked" if self.locked() else "wrong"
