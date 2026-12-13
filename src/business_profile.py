"""Business profile: everything that makes one business different from another, as data.

A profile is one YAML file in profiles/. It is validated on load, found by the number the caller
dialed, and rendered into the prompt (src/prompt.py). Hours, holidays, closures and transfer
permissions are evaluated here, in code, never by the model.

Real phone numbers do not belong in a profile file: use `number_env` / `direct_env` to name the
environment variable that holds them.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

logger = logging.getLogger("phone-assistant")

ROOT = Path(__file__).resolve().parent.parent
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_RANGE = re.compile(r"^(\d{2}):(\d{2})-(\d{2}):(\d{2})$")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- hours ----------
class Holiday(_Model):
    date: date
    name: str = ""
    hours: list[str] = Field(default_factory=list)  # empty = closed all day


class Closure(_Model):
    """A banner such as 'closed for the storm'. Closes the business between the two datetimes."""

    start: datetime
    end: datetime
    message: str


class Hours(_Model):
    timezone: str = "America/New_York"
    weekly: dict[str, list[str]] = Field(default_factory=dict)  # mon..sun -> ["09:00-17:00"]
    holidays: list[Holiday] = Field(default_factory=list)
    closures: list[Closure] = Field(default_factory=list)
    always_open: bool = False

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        ZoneInfo(v)
        return v

    @field_validator("weekly")
    @classmethod
    def _weekly(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        for day, ranges in v.items():
            if day not in DAYS:
                raise ValueError(f"unknown day {day!r}, use {DAYS}")
            for r in ranges:
                _parse_range(r)
        return v


def _parse_range(text: str) -> tuple[time, time]:
    m = _RANGE.match(text.strip())
    if not m:
        raise ValueError(f"hours must look like '09:00-17:00', got {text!r}")
    h1, m1, h2, m2 = (int(x) for x in m.groups())
    if (h2, m2) == (24, 0):
        end = time(23, 59, 59, 999999)
    elif h2 > 23 or m2 > 59:
        raise ValueError(f"bad time in {text!r}")
    else:
        end = time(h2, m2)
    if h1 > 23 or m1 > 59:
        raise ValueError(f"bad time in {text!r}")
    start = time(h1, m1)
    if end <= start:
        raise ValueError(f"{text!r}: end must be after start (split overnight hours across two days)")
    return start, end


@dataclass(frozen=True)
class OpenStatus:
    open: bool
    reason: str = ""  # "", "closed_hours", "holiday", "closure"
    message: str = ""  # banner or holiday name, for the greeting
    next_open: datetime | None = None


def _ranges_for(hours: Hours, d: date) -> tuple[list[str], str]:
    for h in hours.holidays:
        if h.date == d:
            return h.hours, h.name
    return hours.weekly.get(DAYS[d.weekday()], []), ""


def open_status(hours: Hours | None, now: datetime | None = None) -> OpenStatus:
    """Is this hours block open right now? `now` may be naive (taken as local) or aware."""
    if hours is None or hours.always_open:
        return OpenStatus(True)
    tz = ZoneInfo(hours.timezone)
    now = (now or datetime.now(tz))
    now = now.astimezone(tz) if now.tzinfo else now.replace(tzinfo=tz)
    for c in hours.closures:
        start, end = c.start.replace(tzinfo=c.start.tzinfo or tz), c.end.replace(tzinfo=c.end.tzinfo or tz)
        if start <= now < end:
            return OpenStatus(False, "closure", c.message, _next_open(hours, end))
    ranges, holiday = _ranges_for(hours, now.date())
    for r in ranges:
        a, b = _parse_range(r)
        if a <= now.time() < b:
            return OpenStatus(True)
    reason = "holiday" if holiday and not ranges else "closed_hours"
    return OpenStatus(False, reason, holiday, _next_open(hours, now))


def _next_open(hours: Hours, after: datetime) -> datetime | None:
    tz = ZoneInfo(hours.timezone)
    after = after.astimezone(tz)
    for offset in range(0, 15):
        d = after.date() + timedelta(days=offset)
        ranges, _ = _ranges_for(hours, d)
        for r in sorted(ranges):
            a, _b = _parse_range(r)
            candidate = datetime.combine(d, a, tzinfo=tz)
            if candidate > after and not any(
                c.start.replace(tzinfo=c.start.tzinfo or tz) <= candidate < c.end.replace(tzinfo=c.end.tzinfo or tz)
                for c in hours.closures
            ):
                return candidate
    return None


def describe_next_open(status: OpenStatus, now: datetime | None = None) -> str:
    """'tomorrow at 9 AM' / 'Monday at 9 AM' for the model to read out. Computed here, in code."""
    if status.next_open is None:
        return ""
    nxt = status.next_open
    now = now.astimezone(nxt.tzinfo) if now and now.tzinfo else (now or datetime.now(nxt.tzinfo))
    days = (nxt.date() - now.date()).days
    clock = nxt.strftime("%-I:%M %p").replace(":00 ", " ")
    if days == 0:
        return f"today at {clock}"
    if days == 1:
        return f"tomorrow at {clock}"
    if days < 7:
        return f"{nxt.strftime('%A')} at {clock}"
    return f"{nxt.strftime('%A %B %-d')} at {clock}"


# ---------- the rest of the profile ----------
class Voice(_Model):
    persona: str = "a calm, friendly phone assistant"
    assistant_name: str = ""
    pace: Literal["normal", "slow"] = "normal"  # slow = accessibility mode (12.13)
    openai_voice: str = ""
    gpt_live_voice: str = ""
    gemini_voice: str = ""
    nova_voice: str = ""


class Disclosure(_Model):
    ai_line: str = ""  # said before the greeting, e.g. "This is an automated assistant."
    recording_line: str = ""  # recording consent, said before the greeting where required
    recording_objection: Literal["continue_unrecorded", "handoff"] = "continue_unrecorded"
    ai_objection: Literal["handoff", "continue"] = "handoff"


class Greeting(_Model):
    verified: str
    unverified: str = ""
    after_hours: str = ""  # may use {next_open} and {banner}
    holiday: str = ""  # may use {holiday}
    closure: str = ""  # may use {banner}


class Verification(_Model):
    required: bool = True  # False: this business does not gate transfers on caller verification
    registry_file: str = ""  # per-tenant registry; empty = the shared REGISTERED_NUMBERS_FILE
    ask_line: str = ""


class Target(_Model):
    label: str
    number: str = ""
    number_env: str = ""  # env var(s), comma separated, holding the real number
    direct: str = ""  # read to the caller if the transfer drops
    direct_env: str = ""
    announce: str = ""  # the line said before the transfer; {direct} is filled in
    spoken: str = ""  # how the assistant names this team to the caller; default is the label
    hours: Hours | None = None  # None = always reachable
    location: str = ""

    def resolved_number(self) -> str:
        for name in filter(None, (n.strip() for n in self.number_env.split(","))):
            if os.getenv(name):
                return os.getenv(name, "")
        return self.number

    def resolved_direct(self) -> str:
        if self.direct_env and os.getenv(self.direct_env):
            return os.getenv(self.direct_env, "")
        return self.direct


class Rule(_Model):
    when: str
    say: str = ""
    ask: str = ""
    goto: str = ""
    transfer: str = ""  # a key of transfer_targets
    note: str = ""

    @model_validator(mode="after")
    def _one_action(self):
        if not (self.say or self.ask or self.goto or self.transfer or self.note):
            raise ValueError(f"rule {self.when!r} does nothing")
        return self


class Row(_Model):
    id: str
    title: str = ""
    ask: str = ""
    say: str = ""
    already_said: bool = False
    note: str = ""
    rules: list[Rule] = Field(default_factory=list)


class Location(_Model):
    id: str
    name: str
    address: str = ""
    hours: Hours | None = None
    numbers: list[str] = Field(default_factory=list)


class Service(_Model):
    id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    duration_min: int = 0
    price: str = ""
    prerequisites: str = ""
    locations: list[str] = Field(default_factory=list)


class Faq(_Model):
    """One answer the business wrote. The assistant may only read these back, never improvise."""

    id: str
    question: str
    answer: str
    keywords: list[str] = Field(default_factory=list)  # other words callers use for the same thing
    source: str = ""  # where the business keeps this (a page, a policy), for the record


class Safety(_Model):
    """Danger to life or safety, decided in code from what the caller says (feature 20.17).

    The line is spoken at once and is never improvised. Numbers are for the business's country (defaults: US)."""

    enabled: bool = True
    emergency_number: str = "911"
    crisis_line: str = "988"  # suicide and crisis line; set "" where there is none
    line: str = ""  # replaces the built-in line
    route: str = ""  # optionally also connect the caller to a person (a transfer target)

    def spoken_line(self) -> str:
        if self.line:
            return self.line
        text = f"If someone is in danger or this is a medical emergency, please hang up and call {self.emergency_number} right now."
        if self.crisis_line:
            text += f" If you are thinking about hurting yourself, you can call or text {self.crisis_line} at any hour."
        return text


class GlossaryEntry(_Model):
    term: str
    say_as: str = ""
    note: str = ""


class AfterHours(_Model):
    mode: Literal["inform", "route", "message"] = "inform"  # message: offer to take a message (needs messages.enabled)
    route: str = ""  # transfer target used when mode is "route"
    line: str = ""  # extra sentence the model says after announcing the hours


class SubMenu(_Model):
    """A keypad sub-menu: what the assistant says, and which key does what."""

    line: str = ""  # what the assistant says when the caller opens it ("For sales press 1, for support press 2")
    keys: dict[str, str] = Field(default_factory=dict)  # "1" -> "billing" (a transfer target) or "menu:<id>" (another sub-menu)


_MENU_PREFIX = "menu:"
_KEY_CHARS = set("0123456789*#")


class Keypad(_Model):
    """Phone keypad (DTMF). `menu` maps a digit to a transfer target, or to a sub-menu with "menu:<id>".
    The same checks as a spoken request apply to every transfer."""

    menu: dict[str, str] = Field(default_factory=dict)  # "1" -> "billing" or "menu:sales"
    menu_line: str = ""  # what the assistant says to repeat the top menu
    submenus: dict[str, SubMenu] = Field(default_factory=dict)
    back_key: str = "*"  # inside a sub-menu: go up one level (at the top menu: repeat it)
    repeat_key: str = "#"  # in a menu: say the current menu again
    number_entry: bool = False  # while the caller is being verified, digits are their phone number (end with #)
    debounce_s: float = Field(default=0.1, ge=0)  # a key repeated inside this time is a duplicate event, counted once
    entry_timeout_s: float = Field(default=4.0, gt=0)  # a number entry ends after this much quiet
    max_digits: int = Field(default=15, ge=1, le=20)

    @staticmethod
    def submenu_ref(value: str) -> str:
        """The sub-menu id a menu value points to, or "" when it is a transfer target."""
        return value[len(_MENU_PREFIX):] if value.startswith(_MENU_PREFIX) else ""

    def _check_keys(self, keys, where: str) -> None:
        for key in keys:
            if key not in _KEY_CHARS or len(key) != 1:
                raise ValueError(f"keypad {where} key {key!r} must be one of 0-9, * or #")
            if self.submenus and key in (self.back_key, self.repeat_key):
                raise ValueError(f"keypad {where} key {key!r} is the back or repeat key")

    @model_validator(mode="after")
    def _digits(self):
        for key in (self.back_key, self.repeat_key):
            if key not in _KEY_CHARS or len(key) != 1:
                raise ValueError(f"keypad back/repeat key {key!r} must be one of 0-9, * or #")
        if self.back_key == self.repeat_key:
            raise ValueError("keypad back_key and repeat_key must differ")
        self._check_keys(self.menu, "menu")
        for sid, sub in self.submenus.items():
            self._check_keys(sub.keys, f"sub-menu {sid!r}")
        for where, values in [("menu", self.menu.values())] + [(f"sub-menu {i!r}", s.keys.values()) for i, s in self.submenus.items()]:
            for value in values:
                ref = self.submenu_ref(value)
                if ref and ref not in self.submenus:
                    raise ValueError(f"keypad {where}: unknown sub-menu {ref!r}")
        # a sub-menu must be reachable in at most 3 levels, and may not loop back into itself
        def depth(sid: str, seen: tuple[str, ...]) -> int:
            if sid in seen:
                raise ValueError(f"keypad sub-menu {sid!r} loops back to itself")
            kids = [self.submenu_ref(v) for v in self.submenus[sid].keys.values() if self.submenu_ref(v)]
            return 1 + max((depth(k, seen + (sid,)) for k in kids), default=0)
        for top in [self.submenu_ref(v) for v in self.menu.values() if self.submenu_ref(v)]:
            if depth(top, ()) > 3:
                raise ValueError("keypad menus nest more than 3 levels deep")
        return self


class Messages(_Model):
    """Taking a message when no one can help right now."""

    enabled: bool = False
    ask_line: str = ""  # optional: the line the assistant uses to offer a message


class Escalation(_Model):
    """When the assistant stops trying and gets a person: decided in code from what the caller says."""

    route: str = ""  # transfer target; default is fallback_route
    on_human_request: bool = True  # "let me talk to a person"
    on_anger: bool = True
    confused_limit: int = Field(default=2, ge=0)  # this many confused turns in a row; 0 turns it off
    sensitive_terms: list[str] = Field(default_factory=list)  # phrases that always go to a person
    line: str = "Let me connect you with someone who can help."


class Limits(_Model):
    max_call_seconds: float = 600
    silence_timeout_s: float = 10
    silence_reprompts: int = 1
    hold_seconds: float = 60  # how long "hold on" pauses the silence timers
    max_phone_attempts: int = 2
    filler_delay_s: float = Field(default=2.5, ge=0)  # a slow lookup runs this long before a short filler line


class Turns(_Model):
    protect_opening: bool = True  # the greeting cannot be cut off, and caller speech during it is kept
    interruption_min_duration_s: float = 0.5
    interruption_min_words: int = 0
    # How quickly each speech model decides the caller has finished. Empty keeps the provider's default.
    openai_eagerness: Literal["", "auto", "low", "medium", "high"] = ""  # OpenAI Realtime semantic voice detection
    gemini_start_sensitivity: Literal["", "low", "high"] = ""  # Gemini Live: how readily speech starts a turn
    gemini_end_sensitivity: Literal["", "low", "high"] = ""  # Gemini Live: how readily a pause ends a turn
    gemini_silence_ms: int = Field(default=0, ge=0, le=5000)  # Gemini Live: pause that ends a turn; 0 = default
    nova_turn_detection: Literal["", "low", "medium", "high"] = ""  # Nova Sonic; empty uses NOVA_TURN_DETECTION


class BusinessProfile(_Model):
    id: str
    tenant_id: str = ""
    name: str
    industry: str = "general"
    default: bool = False  # used when the dialed number matches no profile (at most one profile)
    numbers: list[str] = Field(default_factory=list)  # numbers dialed to reach this business (E.164)
    languages: list[str] = Field(default_factory=lambda: ["en"])
    voice: Voice = Field(default_factory=Voice)
    disclosure: Disclosure = Field(default_factory=Disclosure)
    greeting: Greeting
    verification: Verification = Field(default_factory=Verification)
    hours: Hours | None = None
    after_hours: AfterHours = Field(default_factory=AfterHours)
    locations: list[Location] = Field(default_factory=list)
    services: list[Service] = Field(default_factory=list)
    transfer_targets: dict[str, Target] = Field(default_factory=dict)
    fallback_route: str = ""  # where a call goes when the model fails or the call runs long
    flow: list[Row] = Field(default_factory=list)
    entry_verified: str = ""  # first row for a verified caller (default: the first row)
    entry_unverified: str = ""  # first row when the caller still has to be verified
    glossary: list[GlossaryEntry] = Field(default_factory=list)
    faqs: list[Faq] = Field(default_factory=list)
    safety: Safety = Field(default_factory=Safety)
    limits: Limits = Field(default_factory=Limits)
    keypad: Keypad = Field(default_factory=Keypad)
    messages: Messages = Field(default_factory=Messages)
    escalation: Escalation = Field(default_factory=Escalation)
    turns: Turns = Field(default_factory=Turns)
    extra_rules: list[str] = Field(default_factory=list)  # business-specific prompt lines

    @model_validator(mode="after")
    def _consistent(self):
        self.tenant_id = self.tenant_id or self.id
        routes, rows = set(self.transfer_targets), {r.id for r in self.flow}
        if self.fallback_route and self.fallback_route not in routes:
            raise ValueError(f"fallback_route {self.fallback_route!r} is not a transfer target")
        if self.after_hours.mode == "route" and self.after_hours.route not in routes:
            raise ValueError("after_hours.route must be a transfer target")
        if self.after_hours.mode == "message" and not self.messages.enabled:
            raise ValueError("after_hours.mode 'message' needs messages.enabled")
        all_keys = list(self.keypad.menu.items()) + [kv for sub in self.keypad.submenus.values() for kv in sub.keys.items()]
        for digit, route in all_keys:
            if not Keypad.submenu_ref(route) and route not in routes:
                raise ValueError(f"keypad key {digit!r}: unknown transfer target {route!r}")
        ids = [f.id for f in self.faqs]
        if len(ids) != len(set(ids)):
            raise ValueError("faqs: duplicate id")
        if self.safety.route and self.safety.route not in routes:
            raise ValueError("safety.route must be a transfer target")
        if self.escalation.route and self.escalation.route not in routes:
            raise ValueError("escalation.route must be a transfer target")
        for row in self.flow:
            for rule in row.rules:
                if rule.transfer and rule.transfer not in routes:
                    raise ValueError(f"row {row.id}: unknown transfer target {rule.transfer!r}")
                if rule.goto and rule.goto not in rows:
                    raise ValueError(f"row {row.id}: unknown goto {rule.goto!r}")
        for entry in (self.entry_verified, self.entry_unverified):
            if entry and entry not in rows:
                raise ValueError(f"entry row {entry!r} is not in the flow")
        if self.verification.required and self.flow and not self.entry_unverified:
            raise ValueError("a profile that verifies callers needs entry_unverified")
        loc_ids = {loc.id for loc in self.locations}
        for t in self.transfer_targets.values():
            if t.location and t.location not in loc_ids:
                raise ValueError(f"transfer target {t.label!r}: unknown location {t.location!r}")
        for s in self.services:
            for loc in s.locations:
                if loc not in loc_ids:
                    raise ValueError(f"service {s.id!r}: unknown location {loc!r}")
        return self

    # ----- code-side answers, so the model never decides these -----
    def status(self, now: datetime | None = None) -> OpenStatus:
        return open_status(self.hours, now)

    def target_open(self, route: str, now: datetime | None = None) -> bool:
        target = self.transfer_targets.get(route)
        return target is not None and open_status(target.hours, now).open

    def direct_numbers(self) -> dict[str, str]:
        return {k: t.resolved_direct() for k, t in self.transfer_targets.items()}

    def find_service(self, query: str) -> Service | None:
        q = _norm(query)
        if not q:
            return None
        for s in self.services:
            names = [_norm(s.name), _norm(s.id), *(_norm(a) for a in s.aliases)]
            if q in names:
                return s
        for s in self.services:
            names = [_norm(s.name), *(_norm(a) for a in s.aliases)]
            if any(q in n or n in q for n in names if n):
                return s
        return None

    def find_location(self, query: str) -> Location | None:
        q = _norm(query)
        for loc in self.locations:
            if q and (q == _norm(loc.id) or q in _norm(loc.name)):
                return loc
        return None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", str(text or "").lower()).strip()


# ---------- loading ----------
class ProfileError(Exception):
    pass


def profiles_dir() -> Path:
    p = Path(os.getenv("PROFILES_DIR", "profiles"))
    return p if p.is_absolute() else ROOT / p


def load_profile_file(path: Path) -> BusinessProfile:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return BusinessProfile.model_validate(data)
    except Exception as exc:
        raise ProfileError(f"{path.name}: {exc}") from exc


def _canon(number: str) -> str:
    from tools import normalize_phone_number  # same E.164 rule as caller numbers

    return normalize_phone_number(number)


class ProfileRegistry:
    """All profiles in the profiles directory, found by id or by dialed number."""

    def __init__(self, directory: Path | None = None) -> None:
        self.by_id: dict[str, BusinessProfile] = {}
        self.by_number: dict[str, BusinessProfile] = {}
        directory = directory or profiles_dir()
        for path in sorted(directory.glob("*.yaml")):
            if path.name.startswith("_"):
                continue  # templates and examples
            profile = load_profile_file(path)
            if profile.id in self.by_id:
                raise ProfileError(f"{path.name}: duplicate profile id {profile.id!r}")
            self.by_id[profile.id] = profile
            for raw in profile.numbers:
                number = _canon(raw)
                if not number:
                    raise ProfileError(f"{path.name}: {raw!r} is not a valid phone number")
                if number in self.by_number:
                    raise ProfileError(
                        f"{path.name}: number already used by profile {self.by_number[number].id!r}"
                    )
                self.by_number[number] = profile

    def for_dialed_number(self, dialed: str) -> BusinessProfile | None:
        number = _canon(dialed or "")
        return self.by_number.get(number) if number else None

    def default(self) -> BusinessProfile:
        wanted = os.getenv("DEFAULT_PROFILE", "").strip()
        if wanted:
            if wanted not in self.by_id:
                raise ProfileError(f"DEFAULT_PROFILE={wanted!r} is not a profile id ({sorted(self.by_id)})")
            return self.by_id[wanted]
        marked = [p for p in self.by_id.values() if p.default]
        if len(marked) > 1:
            raise ProfileError(f"more than one profile is marked default: {[p.id for p in marked]}")
        if marked:
            return marked[0]
        if len(self.by_id) == 1:
            return next(iter(self.by_id.values()))
        raise ProfileError("no default profile: set `default: true` in one profile or DEFAULT_PROFILE")

    def resolve(self, dialed: str) -> tuple[BusinessProfile, bool]:
        """(profile, matched_by_number). An unknown number falls back to DEFAULT_PROFILE."""
        found = self.for_dialed_number(dialed)
        if found:
            return found, True
        return self.default(), False


_registry: ProfileRegistry | None = None


def registry() -> ProfileRegistry:
    global _registry
    if _registry is None:
        _registry = ProfileRegistry()
    return _registry


def reset_registry() -> None:
    global _registry
    _registry = None
