"""Outbound and proactive calls (Phase 7): campaigns, retries, windows, limits, do-not-call, answering machines.

Pure engine: no network. A `Dialer` places the call (LiveKit SIP in production, a fake in tests); a `Notifier` sends the
text version. Code decides who may be called and when:

* never outside 08:00 to 21:00 in the callee's own time zone (a hard cap no profile can widen),
* never a number on the do-not-call list or one that opted out, and every opt-out is saved the moment it is heard,
* at most `max_attempts` tries, `retry_minutes` apart, at most `concurrency` calls at once and `per_minute` starts,
* a circuit breaker stops dialling after repeated provider errors.

State is JSON lines under `data/outbound/` (git-ignored; it holds phone numbers). Numbers are never logged.
This engine has been tested only against fakes: the carrier, the consent rules for your region (TCPA, GDPR, PECR) and
the legal basis for each list must be checked before any real call.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

import business_profile as bp
import messages
import security

ROOT = Path(__file__).resolve().parent.parent
LEGAL_START, LEGAL_END = dtime(8, 0), dtime(21, 0)  # callee-local, a hard cap

OPT_OUT_RE = re.compile(
    r"\b(?:stop calling|do not call|don'?t call|never call|take me off|remove me|remove my number|unsubscribe|opt me out|"
    r"quit calling|no more calls|put me on (?:your|the) (?:do not call|dnc) list|delete my number)\b")
_MACHINE_RE = re.compile(
    r"\b(?:leave (?:a |your )?message|after the (?:tone|beep)|voice ?mail|mailbox|is not available|can'?t (?:come|take your call)|"
    r"unable to (?:take|answer)|at the tone|record your message|please leave)\b")
_SCREENER_RE = re.compile(
    r"\b(?:record your name|state your name|say your name|who'?s calling|stay on the line|reason for (?:your )?call|"
    r"call screening|google (?:voice|assistant)|screen(?:ing)? this call)\b")


def is_opt_out(text: str) -> bool:
    return bool(OPT_OUT_RE.search(re.sub(r"[^a-z' ]", " ", str(text or "").lower())))


def classify_answer(first_words: str, seconds_to_first_word: float = 0.0, words_spoken: int = 0) -> str:
    """'human' | 'machine' | 'screener' from the first thing heard (feature 5.2). Errs toward human: a person is never hung up on."""
    t = re.sub(r"[^a-z' ]", " ", str(first_words or "").lower())
    if _SCREENER_RE.search(t):
        return "screener"
    if _MACHINE_RE.search(t) or (words_spoken >= 25 and seconds_to_first_word < 0.3):
        return "machine"
    return "human"


# ------------------------------------------------------------------ do not call
def _dir() -> Path:
    return Path(os.getenv("OUTBOUND_DIR") or ROOT / "data" / "outbound")


def _digits(n: str) -> str:
    return re.sub(r"\D", "", str(n or ""))


class Dnc:
    """One file of numbers never to call (feature 5.7, 18.42). Stored as salted hashes, so the file leaks no numbers."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else _dir() / "dnc.txt"
        self._hashes: set[str] | None = None

    def _h(self, number: str) -> str:
        return security.caller_key(number)

    def _load(self) -> set[str]:
        if self._hashes is None:
            try:
                self._hashes = {l.strip() for l in self.path.read_text("utf-8").splitlines() if l.strip()}
            except FileNotFoundError:
                self._hashes = set()
        return self._hashes

    def contains(self, number: str) -> bool:
        return self._h(number) in self._load()

    def add(self, number: str) -> bool:
        h = self._h(number)
        if h in self._load():
            return True
        self._load().add(h)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(h + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            return True
        except OSError:
            return False


# ------------------------------------------------------------------ campaigns
@dataclass
class Contact:
    id: str
    phone: str
    name: str = ""
    tz: str = ""
    vars: dict = field(default_factory=dict)
    priority: int = 0  # higher first (speed to lead)
    attempts: int = 0
    last_attempt: float = 0.0  # epoch seconds
    status: str = "pending"  # pending | done | opted_out | dnc | failed | voicemail_left | no_answer_final
    outcome: str = ""
    due_at: float = 0.0  # earliest time for the first try (0 = now)


@dataclass
class Campaign:
    id: str
    profile: object  # BusinessProfile
    purpose: str  # reminder | outage | payment_due | lead | survey | reactivation | callback | arrival
    opening: str  # what the call is about, in one line ("a reminder about your appointment on {when}")
    channel: str = "voice"  # voice | sms
    contacts: list[Contact] = field(default_factory=list)
    paused: bool = False
    pause_reason: str = ""

    @property
    def cfg(self):
        return self.profile.outbound


def load_contacts(path: Path | str, *, default_tz: str = "") -> list[Contact]:
    """A CSV with columns: phone, name, tz (optional), and any other columns become variables. Duplicates are dropped."""
    out, seen = [], set()
    with open(path, newline="", encoding="utf-8") as fh:
        for i, row in enumerate(csv.DictReader(fh)):
            phone = _digits(row.get("phone", ""))
            if len(phone) < 10 or phone in seen:
                continue
            seen.add(phone)
            extra = {k: v for k, v in row.items() if k not in ("phone", "name", "tz") and v}
            out.append(Contact(id=hashlib.sha1(f"{phone}".encode()).hexdigest()[:10], phone="+" + (phone if len(phone) > 10 else "1" + phone),
                               name=row.get("name", ""), tz=row.get("tz", "") or default_tz, vars=extra))
    return out


def in_window(cfg, contact: Contact, now: datetime) -> bool:
    """Inside the campaign's window AND inside the legal hours where the callee is."""
    tz = ZoneInfo(contact.tz or (cfg.window.timezone if cfg.window else "America/New_York"))
    local = now.astimezone(tz)
    if not (LEGAL_START <= local.time() < LEGAL_END):
        return False
    if cfg.window is not None:
        return bp.open_status(cfg.window, local).open
    return True


class Dialer(Protocol):
    async def place(self, campaign_id: str, contact: Contact, *, from_number: str) -> str: ...


class Notifier(Protocol):
    async def send(self, to: str, body: str, key: str) -> str: ...


@dataclass
class Tick:
    placed: list = field(default_factory=list)
    skipped: dict = field(default_factory=dict)


class Scheduler:
    def __init__(self, campaign: Campaign, dialer, *, dnc: Dnc | None = None, notifier=None, clock=time.time,
                 breaker_threshold: int = 5) -> None:
        self.c, self.dialer, self.notifier, self.clock = campaign, dialer, notifier, clock
        self.dnc = dnc or Dnc()
        self.active = 0
        self._starts: list[float] = []
        self._errors = 0
        self.breaker_threshold = breaker_threshold

    def eligible(self, contact: Contact, now: datetime) -> str:
        """'' when the contact may be called now, else why not."""
        c, cfg = self.c, self.c.cfg
        if contact.status != "pending":
            return contact.status
        if self.dnc.contains(contact.phone):
            contact.status = "dnc"
            return "dnc"
        if contact.attempts >= cfg.max_attempts:
            contact.status = "no_answer_final"
            return "max_attempts"
        if contact.due_at and self.clock() < contact.due_at:
            return "not_due"
        if contact.attempts and self.clock() - contact.last_attempt < cfg.retry_minutes * 60:
            return "retry_wait"
        if not in_window(cfg, contact, now):
            return "outside_window"
        return ""

    async def tick(self, now: datetime | None = None) -> Tick:
        now = now or datetime.now(timezone.utc)
        out = Tick()
        if self.c.paused:
            out.skipped["paused"] = len(self.c.contacts)
            return out
        cfg = self.c.cfg
        self._starts = [t for t in self._starts if self.clock() - t < 60]
        for contact in sorted(self.c.contacts, key=lambda x: -x.priority):
            why = self.eligible(contact, now)
            if why:
                out.skipped[why] = out.skipped.get(why, 0) + 1
                continue
            if self.c.channel == "voice" and (self.active >= cfg.concurrency or len(self._starts) >= cfg.per_minute):
                out.skipped["rate_limited"] = out.skipped.get("rate_limited", 0) + 1
                continue
            await self._start(contact, out)
            if self.c.paused:
                break
        return out

    async def _start(self, contact: Contact, out: Tick) -> None:
        contact.attempts += 1
        contact.last_attempt = self.clock()
        cfg = self.c.cfg
        try:
            if self.c.channel == "sms":
                if self.notifier is None:
                    raise RuntimeError("no sms connector")
                await self.notifier.send(contact.phone, text_for(self.c, contact), f"{self.c.id}-{contact.id}")
                contact.status, contact.outcome = "done", "text_sent"
            else:
                await self.dialer.place(self.c.id, contact, from_number=os.getenv(cfg.caller_id_env, "") if cfg.caller_id_env else "")
                self.active += 1
                self._starts.append(self.clock())
            self._errors = 0
            out.placed.append(contact.id)
        except Exception:
            self._errors += 1
            out.skipped["error"] = out.skipped.get("error", 0) + 1
            if self._errors >= self.breaker_threshold:  # 5.6: stop dialling when the provider keeps failing
                self.c.paused, self.c.pause_reason = True, "provider_errors"

    def finished(self, contact_id: str, outcome: str) -> None:
        """A call ended. `outcome`: answered | no_answer | busy | voicemail | opted_out | failed."""
        contact = next((x for x in self.c.contacts if x.id == contact_id), None)
        self.active = max(0, self.active - 1)
        if contact is None:
            return
        contact.outcome = outcome
        if outcome == "opted_out":
            contact.status = "opted_out"
            self.dnc.add(contact.phone)
        elif outcome in ("answered", "voicemail"):
            contact.status = "voicemail_left" if outcome == "voicemail" else "done"
        elif contact.attempts >= self.c.cfg.max_attempts:
            contact.status = "no_answer_final"

    def summary(self) -> dict:
        s: dict = {}
        for x in self.c.contacts:
            s[x.status] = s.get(x.status, 0) + 1
        return {"campaign": self.c.id, "paused": self.c.paused, "pause_reason": self.c.pause_reason, "contacts": s}


def text_for(campaign: Campaign, contact: Contact) -> str:
    """The text for an SMS campaign. Always names the business and says how to stop."""
    body = campaign.opening.format_map(_Safe({"name": contact.name.split(" ")[0] if contact.name else "", **contact.vars}))
    return f"{campaign.profile.name}: {body} Reply STOP to opt out."


class _Safe(dict):
    def __missing__(self, key):
        return ""


# ------------------------------------------------------------------ generators (17.21, 17.22, 16.1, 16.2, 18.37)
def reminders_from_bookings(profile, tenant: str, now: datetime, *, hours_ahead: int = 24) -> list[Contact]:
    """Contacts for appointment reminders: booked, starting within `hours_ahead`, with a phone on file in the waitlist or booking."""
    import booking

    out = []
    for rec in booking.bookings(tenant).values():
        if rec.get("status") != "booked" or not rec.get("phone"):
            continue
        start = datetime.fromisoformat(rec["start"])
        if now < start <= now + timedelta(hours=hours_ahead):
            out.append(Contact(id=f"rem-{rec['id']}", phone=rec["phone"], name=rec.get("name", ""),
                               vars={"when": start.strftime("%A at %-I:%M %p")}))
    return out


def no_show_followups(profile, tenant: str, now: datetime, *, grace_minutes: int = 30) -> list[Contact]:
    """Booked visits that started more than `grace_minutes` ago and were not marked done (feature 17.22)."""
    import booking

    out = []
    for rec in booking.bookings(tenant).values():
        if rec.get("status") == "booked" and rec.get("phone") and rec.get("attended") is not True:
            start = datetime.fromisoformat(rec["start"])
            if start + timedelta(minutes=grace_minutes) < now < start + timedelta(days=2):
                out.append(Contact(id=f"nos-{rec['id']}", phone=rec["phone"], name=rec.get("name", ""), vars={"when": start.strftime("%A")}))
    return out


def new_lead(campaign: Campaign, phone: str, name: str = "", *, now: float | None = None) -> Contact:
    """Speed to lead (feature 17.21): top priority, due now, called inside the window within about a minute."""
    c = Contact(id=hashlib.sha1(_digits(phone).encode()).hexdigest()[:10], phone=phone, name=name, priority=100, due_at=0.0)
    existing = next((x for x in campaign.contacts if x.id == c.id), None)
    if existing is not None:
        return existing
    campaign.contacts.append(c)
    return c


# ------------------------------------------------------------------ the prompt for an outbound call
def outbound_instructions(campaign: Campaign, contact: Contact) -> str:
    p = campaign.profile
    first = contact.name.split(" ")[0] if contact.name else ""
    what = campaign.opening.format_map(_Safe({"name": first, **contact.vars}))
    lines = [
        f"You are {p.voice.assistant_name or 'an assistant'}, the automated assistant for {p.name}, making an outbound call. {p.voice.persona}.",
        "Say first, in this order: who you are and that you are an automated assistant, who you are calling for, and ask if now is a good moment. "
        + (f"Ask: \"Am I speaking with {first}?\" and share nothing about the reason for the call until they say yes." if first else ""),
        f"The reason for the call: {what}. Keep it short.",
        "If they say it is a bad time, offer to call back and ask when. If they ask not to be called again, say it will not happen, call opt_out, and end politely.",
        "If you reach an answering machine, do not have a conversation: leave the configured message once, then end the call.",
        "If they want a person, offer to take a message or a callback; do not argue. Never ask for card numbers.",
        f"The business only calls between 8am and 9pm. Never claim to be human. {p.voice.persona}.",
    ]
    if campaign.purpose == "survey" or p.survey.enabled:
        lines.append("Survey questions, one at a time, only if they agree: " + " | ".join(q["ask"] for q in p.survey.questions))
    return "\n".join(l for l in lines if l)


def voicemail_text(campaign: Campaign, contact: Contact) -> str:
    """The message left on a machine (feature 5.3): short, names the business, gives no private details."""
    p = campaign.profile
    if not campaign.cfg.voicemail:
        return ""
    msg = campaign.cfg.voicemail.format_map(_Safe({"name": "", **{k: "" for k in contact.vars}}))  # no personal details on a machine
    return msg.strip()


# ------------------------------------------------------------------ saving a campaign between runs
def save_campaign(c: Campaign) -> bool:
    rec = {"id": c.id, "profile": c.profile.id, "purpose": c.purpose, "opening": c.opening, "channel": c.channel,
           "paused": c.paused, "pause_reason": c.pause_reason,
           "contacts": [x.__dict__ for x in c.contacts]}
    path = _dir() / f"campaign-{re.sub(r'[^a-z0-9_-]', '_', c.id.lower())}.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rec), "utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def load_campaign(campaign_id: str, profiles=None) -> Campaign | None:
    path = _dir() / f"campaign-{re.sub(r'[^a-z0-9_-]', '_', campaign_id.lower())}.json"
    try:
        rec = json.loads(path.read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        return None
    reg = profiles or bp.registry()
    profile = reg.by_id.get(rec["profile"])
    if profile is None:
        return None
    return Campaign(rec["id"], profile, rec["purpose"], rec["opening"], rec.get("channel", "voice"),
                    [Contact(**c) for c in rec["contacts"]], rec.get("paused", False), rec.get("pause_reason", ""))
