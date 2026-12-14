"""The action layer (Phase 4: 13.1 to 13.9, 8.10).

Every write, booking, payment or disclosure goes through `ActionLayer.run`. Code decides, the model speaks:

* 13.1  each action has a tier (read, write, money); a business can switch a tier off.
* 13.2  each action names the verification it needs (none, caller_id, step_up); `CallState` carries the result.
* 13.3  a write or money action first returns a read-back and a one-time token; it runs only when called again
        with that token and the same arguments (the caller said yes).
* 13.4  the same action with the same arguments in the same call runs once; a repeat returns the first result.
* 13.5, 8.10  a timeout, a retry for reads, and a circuit breaker per connector.
* 13.6  an audit line per attempt: names and outcomes, never argument values.
* 13.7  an action may name its undo; `undo_last` runs it through the same checks.
* 13.8  per-caller daily limits, kept across calls.
* 13.9  results are cut down to the fields the action lists as visible to the model.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

import tracing

logger = logging.getLogger("phone-assistant")
ROOT = Path(__file__).resolve().parent.parent

TIERS = ("read", "write", "money")
VERIFY_LEVELS = ("none", "caller_id", "step_up")  # step_up = a PIN, date of birth or one-time code passed this call
CONFIRM_TTL_S = 120.0

# statuses returned to the tool, and what the model is told to do
OK, NEEDS_CONFIRMATION, REFUSED, FAILED, DUPLICATE, UNAVAILABLE, DECLINED = (
    "ok", "needs_confirmation", "refused", "failed", "duplicate", "unavailable", "declined")


class Declined(Exception):
    """A business rule said no (the slot is taken, the class is full, the amount is not approved). Not an outage:
    it does not trip the circuit breaker, and its text is safe for the model to act on."""

    def __init__(self, code: str, say: str = "") -> None:
        super().__init__(code)
        self.code, self.say = code, say


@dataclass
class ActionSpec:
    name: str
    tier: str
    handler: Callable[[dict, "ActionEnv"], Awaitable[dict]]
    verify: str = "caller_id"
    confirm: bool | None = None  # None: yes for write and money, no for read
    timeout_s: float = 8.0
    retries: int = 0  # extra tries; set on a write only if its connector call is idempotent
    connector: str = ""  # the circuit breaker is per connector
    read_back: Callable[[dict], str] | None = None  # what the caller is asked to confirm
    visible: tuple[str, ...] = ()  # result fields the model may see; empty keeps all
    undo: Callable[[dict, dict], tuple[str, dict] | None] | None = None  # (args, result) -> (action name, args)
    daily_limit: int = 0  # per caller per day across calls; 0 = none
    failure_line: str = "I couldn't complete that just now. I can take a message or connect you with someone."

    def needs_confirmation(self) -> bool:
        return self.tier != "read" if self.confirm is None else self.confirm


@dataclass
class ActionEnv:
    """What a handler may use. Handlers never see the caller's number unless the connector needs it."""

    state: Any
    connectors: Any
    tenant: str
    caller: str = ""


@dataclass
class Result:
    status: str
    detail: str = ""
    data: dict = field(default_factory=dict)
    token: str = ""
    read_back: str = ""

    def for_model(self) -> str:
        """A short, fixed-shape string the model can act on."""
        if self.status == NEEDS_CONFIRMATION:
            return (f"needs_confirmation: ask the caller to confirm: {self.read_back} "
                    f"If they say yes, call again with confirm_token={self.token}.")
        if self.status == OK:
            return "ok" + (": " + json.dumps(self.data, default=str, ensure_ascii=False) if self.data else "")
        if self.status == DUPLICATE:
            return "ok: already done" + (": " + json.dumps(self.data, default=str, ensure_ascii=False) if self.data else "")
        return f"{self.status}: {self.detail}".strip(": ")


class CircuitBreaker:
    """Opens after `threshold` failures in a row; lets one try through after `cooldown_s`."""

    def __init__(self, threshold: int = 3, cooldown_s: float = 30.0, clock=time.monotonic) -> None:
        self.threshold, self.cooldown_s, self.clock = threshold, cooldown_s, clock
        self.failures = 0
        self.opened_at = 0.0

    def allow(self) -> bool:
        if self.failures < self.threshold:
            return True
        if self.clock() - self.opened_at >= self.cooldown_s:
            self.opened_at = self.clock()  # half open: one probe
            return True
        return False

    def success(self) -> None:
        self.failures = 0

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.opened_at = self.clock()


_BREAKERS: dict[str, CircuitBreaker] = {}


def breaker(name: str) -> CircuitBreaker:
    return _BREAKERS.setdefault(name or "_", CircuitBreaker())


def reset_breakers() -> None:
    _BREAKERS.clear()


def _canon(args: dict) -> str:
    return json.dumps(args, sort_keys=True, default=str, ensure_ascii=False)


def fingerprint(name: str, args: dict, scope: str = "") -> str:
    return hashlib.sha256(f"{scope}|{name}|{_canon(args)}".encode()).hexdigest()[:24]


def _audit_dir() -> Path:
    return Path(os.getenv("AUDIT_DIR") or ROOT / "data" / "audit")


def audit(tenant: str, room: str, action: str, tier: str, status: str, detail: str = "", args: dict | None = None) -> None:
    """One line per attempt. Only argument NAMES are written, never values (rule 5)."""
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tenant": tenant, "room": room,
              "action": action, "tier": tier, "status": status, "detail": detail[:120],
              "args": sorted((args or {}).keys())}
    safe = re.sub(r"[^a-z0-9_-]", "_", (tenant or "default").lower())
    try:
        d = _audit_dir()
        d.mkdir(parents=True, exist_ok=True)
        with open(d / f"actions-{safe}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
    except OSError:
        logger.error("[actions] audit line not written")


class DailyLimits:
    """Per-caller counts per day, in a small file so a second call the same day sees the first."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or Path(os.getenv("LIMITS_FILE") or ROOT / "data" / "limits.json")

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except (FileNotFoundError, ValueError):
            return {}
        today = date.today().isoformat()
        return {k: v for k, v in data.items() if k.endswith("|" + today)}

    def count(self, key: str) -> int:
        return int(self._read().get(f"{key}|{date.today().isoformat()}", 0))

    def bump(self, key: str) -> None:
        data = self._read()
        k = f"{key}|{date.today().isoformat()}"
        data[k] = int(data.get(k, 0)) + 1
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(data), "utf-8")
        except OSError:
            logger.error("[actions] limits file not written")


class ActionLayer:
    def __init__(self, state, connectors=None, *, specs: dict[str, ActionSpec] | None = None, tiers_allowed=None,
                 limits: DailyLimits | None = None, caller_key: str = "") -> None:
        self.state, self.connectors = state, connectors
        self.specs: dict[str, ActionSpec] = dict(specs or {})
        self.tiers_allowed = dict(tiers_allowed or {"read": True, "write": True, "money": False})
        self.limits = limits or DailyLimits()
        self.caller_key = caller_key
        self._pending: dict[str, tuple[str, str, float]] = {}  # token -> (action, args fingerprint, expiry)
        self._done: dict[str, Result] = {}
        self._undo: list[tuple[str, dict]] = []
        self.counts = {"ok": 0, "refused": 0, "failed": 0, "duplicate": 0}
        self.names_ok: list[str] = []  # action names that succeeded, in order (outcome codes, containment)

    def register(self, spec: ActionSpec) -> None:
        if spec.tier not in TIERS or spec.verify not in VERIFY_LEVELS:
            raise ValueError(f"action {spec.name}: bad tier or verification level")
        self.specs[spec.name] = spec

    # ------------------------------------------------------------ checks
    def _refuse(self, spec: ActionSpec, args: dict, detail: str) -> Result:
        self.counts["refused"] += 1
        audit(self.state.tenant_id, self.state.room, spec.name, spec.tier, REFUSED, detail, args)
        return Result(REFUSED, detail)

    def _verified_enough(self, spec: ActionSpec) -> bool:
        s = self.state
        if spec.verify == "none":
            return True
        if spec.verify == "caller_id":
            return bool(s.verified) or not s.verification_required
        return bool(getattr(s, "step_up_ok", False))

    async def propose_or_run(self, name: str, args: dict, confirm_token: str = "") -> Result:
        return await self.run(name, args, confirm_token=confirm_token)

    async def run(self, name: str, args: dict, *, confirm_token: str = "", now: float | None = None) -> Result:
        with tracing.span("action.run", {"action": name}) as sp:
            res = await self._run(name, args, confirm_token=confirm_token, now=now)
            sp.set("status", res.status)
            return res

    async def _run(self, name: str, args: dict, *, confirm_token: str = "", now: float | None = None) -> Result:
        spec = self.specs.get(name)
        if spec is None:
            return Result(REFUSED, "unknown action")
        clock = now if now is not None else time.monotonic()
        args = {k: v for k, v in (args or {}).items()}
        if not self.tiers_allowed.get(spec.tier, False):
            return self._refuse(spec, args, f"{spec.tier} actions are off for this business")
        if not self._verified_enough(spec):
            return self._refuse(spec, args, "caller not verified for this" if spec.verify == "caller_id" else "needs a PIN or code first")
        if getattr(self.state, "transferring", False):
            return self._refuse(spec, args, "a transfer is in progress")
        if spec.daily_limit and self.caller_key and self.limits.count(f"{self.caller_key}|{name}") >= spec.daily_limit:
            return self._refuse(spec, args, "daily limit reached")

        fp = fingerprint(name, args, self.state.room)
        if fp in self._done and spec.tier != "read":
            self.counts["duplicate"] += 1
            audit(self.state.tenant_id, self.state.room, name, spec.tier, DUPLICATE, "", args)
            prior = self._done[fp]
            return Result(DUPLICATE, data=prior.data)

        if spec.needs_confirmation():
            ok, why = self._check_token(confirm_token, name, fp, clock)
            if not ok:
                if confirm_token:
                    return self._refuse(spec, args, why)
                token = secrets.token_hex(4)
                self._pending[token] = (name, fp, clock + CONFIRM_TTL_S)
                read_back = spec.read_back(args) if spec.read_back else f"{name.replace('_', ' ')}"
                audit(self.state.tenant_id, self.state.room, name, spec.tier, NEEDS_CONFIRMATION, "", args)
                return Result(NEEDS_CONFIRMATION, token=token, read_back=read_back)

        return await self._execute(spec, args, fp)

    def _check_token(self, token: str, name: str, fp: str, now: float) -> tuple[bool, str]:
        entry = self._pending.pop(token, None) if token else None
        if entry is None:
            return False, "no confirmation yet" if not token else "that confirmation is not valid; ask the caller again"
        action, pfp, expiry = entry
        if action != name or pfp != fp:
            return False, "the details changed after the caller confirmed; ask again"
        if now > expiry:
            return False, "the confirmation expired; ask again"
        return True, ""

    async def _execute(self, spec: ActionSpec, args: dict, fp: str) -> Result:
        br = breaker(spec.connector or spec.name)
        if not br.allow():
            audit(self.state.tenant_id, self.state.room, spec.name, spec.tier, UNAVAILABLE, "circuit open", args)
            return Result(UNAVAILABLE, spec.failure_line)
        env = ActionEnv(self.state, self.connectors, self.state.tenant_id)
        tries = 1 + max(0, spec.retries)  # a write sets retries only when its connector call is idempotent
        last = ""
        for attempt in range(tries):
            try:
                data = await asyncio.wait_for(spec.handler(args, env), timeout=spec.timeout_s)
                br.success()
                break
            except Declined as d:
                br.success()  # the connector answered; the answer was no
                audit(self.state.tenant_id, self.state.room, spec.name, spec.tier, DECLINED, d.code, args)
                self.counts["declined"] = self.counts.get("declined", 0) + 1
                return Result(DECLINED, f"{d.code}" + (f": {d.say}" if d.say else ""))
            except asyncio.TimeoutError:
                last = "timeout"
            except Exception as exc:  # a connector error: never show its text to the caller
                last = type(exc).__name__
            if attempt + 1 < tries:
                await asyncio.sleep(0)
        else:
            br.failure()
            self.counts["failed"] += 1
            audit(self.state.tenant_id, self.state.room, spec.name, spec.tier, FAILED, last, args)
            return Result(FAILED, spec.failure_line)
        data = data or {}
        if spec.visible:
            data = {k: v for k, v in data.items() if k in spec.visible}  # 13.9
        res = Result(OK, data=data)
        self.counts["ok"] += 1
        self.names_ok.append(spec.name)
        audit(self.state.tenant_id, self.state.room, spec.name, spec.tier, OK, "", args)
        if spec.tier != "read":
            self._done[fp] = res
            if spec.daily_limit and self.caller_key:
                self.limits.bump(f"{self.caller_key}|{spec.name}")
            if spec.undo is not None:
                undo = spec.undo(args, data)
                if undo is not None:
                    self._undo.append(undo)
        return res

    # ------------------------------------------------------------ 13.7 undo
    async def undo_last(self, confirm_token: str = "") -> Result:
        if not self._undo:
            return Result(REFUSED, "nothing to undo")
        name, args = self._undo[-1]
        res = await self.run(name, args, confirm_token=confirm_token)
        if res.status == OK:
            self._undo.pop()
        return res

    def summary(self) -> dict:
        return dict(self.counts)
