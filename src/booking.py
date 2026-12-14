"""Booking and scheduling (Phase 5): availability computed in code, every write through the action layer.

Availability = the business's (or resource's) hours, minus holidays and closures, minus the calendar's busy blocks,
minus a buffer, after the minimum notice and inside the booking window. The model never invents a slot: it offers
the two or three the engine returns, and a booking re-checks the slot at write time so two callers cannot take it.

Records are JSON lines under `data/bookings/` (git-ignored): one line per change, the latest line per id wins.
The caller can only read, move or cancel bookings that belong to their own caller ID (hashed).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import actions
from actions import Declined
import business_profile as bp
import messages
import security
import spoken
from connectors.base import ConnectorError, Event


@dataclass(frozen=True)
class Slot:
    start: datetime
    end: datetime
    resource: str
    resource_name: str

    def said(self, today: date | None = None) -> str:
        return f"{spoken.say_date(self.start, today=today)} at {spoken.say_time(self.start)}" + (
            f" with {self.resource_name}" if self.resource_name else "")

    def as_dict(self, today=None) -> dict:
        return {"start": self.start.isoformat(timespec="minutes"), "resource": self.resource, "said": self.said(today)}


# ------------------------------------------------------------------ the store
def _dir() -> Path:
    return Path(os.getenv("BOOKINGS_DIR") or messages.ROOT / "data" / "bookings")


def _file(tenant: str, kind: str) -> Path:
    return _dir() / f"{re.sub(r'[^a-z0-9_-]', '_', (tenant or 'default').lower())}-{kind}.jsonl"


def _replay(path: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    try:
        for line in path.read_text("utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                out[rec["id"]] = {**out.get(rec["id"], {}), **rec}
    except (FileNotFoundError, ValueError):
        pass
    return out


def bookings(tenant: str) -> dict[str, dict]:
    return _replay(_file(tenant, "bookings"))


def waitlist(tenant: str) -> dict[str, dict]:
    return _replay(_file(tenant, "waitlist"))


def registrations(tenant: str) -> dict[str, dict]:
    return _replay(_file(tenant, "registrations"))


def _write(tenant: str, kind: str, rec: dict) -> None:
    if not messages._append(_file(tenant, kind), rec):
        raise ConnectorError("could not write the booking record")


def _ck(state) -> str:
    return getattr(state, "caller_key", "") or ""


def _owns(state, rec: dict, phone: str = "") -> bool:
    if _ck(state) and rec.get("caller") == _ck(state):
        return True
    return bool(phone and state.verified and rec.get("caller") == security.caller_key(phone))


# ------------------------------------------------------------------ availability
def _tz(profile) -> ZoneInfo:
    return ZoneInfo(profile.hours.timezone if profile.hours else "America/New_York")


def _hours_for(profile, resource) -> bp.Hours:
    base = profile.hours or bp.Hours(always_open=False, weekly={d: ["09:00-17:00"] for d in bp.DAYS[:5]})
    return base.model_copy(update={"weekly": resource.weekly}) if resource is not None and resource.weekly else base


def resources_for(profile, service_id: str = "", query: str = "") -> list:
    rs = [r for r in profile.booking.resources if not r.services or not service_id or service_id in r.services]
    q = bp._norm(query)
    if q:
        named = [r for r in rs if q in (bp._norm(r.name), bp._norm(r.id)) or any(q == bp._norm(a) for a in r.aliases)
                 or q in bp._norm(r.name)]
        return named
    return rs


def duration_for(profile, service) -> int:
    return (service.duration_min if service and service.duration_min else profile.booking.default_duration_min)


async def find_slots(profile, calendar, *, service, resource_query: str = "", window: "object | None" = None,
                     now: datetime | None = None, limit: int = 6, party_size: int = 0) -> list[Slot]:
    """Open slots, earliest first. `window` is a dates.Resolved: a day, and maybe a part of the day or a time."""
    cfg = profile.booking
    tz = _tz(profile)
    now = (now or datetime.now(tz)).astimezone(tz)
    minutes = duration_for(profile, service)
    earliest = now + timedelta(minutes=cfg.min_notice_min)
    last_day = now.date() + timedelta(days=cfg.max_days_ahead)
    days = [window.day] if window is not None else [now.date() + timedelta(days=i) for i in range(0, 14)]
    part = window.window() if window is not None else None
    out: list[Slot] = []
    for res in resources_for(profile, service.id if service else "", resource_query) or ([] if cfg.resources else [None]):
        if res is not None and party_size and res.capacity and party_size > res.capacity:
            continue
        hours = _hours_for(profile, res)
        key = (res.calendar or res.id) if res is not None else ""
        for d in days:
            if d > last_day or d < now.date():
                continue
            ranges, _holiday = bp._ranges_for(hours, d)
            if hours.always_open:
                ranges = ["00:00-23:59"]
            if not ranges:
                continue
            day_start = datetime.combine(d, time(0), tzinfo=tz)
            busy = await calendar.busy(key, day_start, day_start + timedelta(days=1)) if calendar else []
            for rg in sorted(ranges):
                a, b = bp._parse_range(rg)
                t = datetime.combine(d, a, tzinfo=tz)
                close = datetime.combine(d, b, tzinfo=tz)
                while t + timedelta(minutes=minutes) <= close:
                    end = t + timedelta(minutes=minutes)
                    ok = t >= earliest
                    if ok and part is not None:
                        lo, hi = part
                        ok = (t.time() == lo) if lo == hi else lo <= t.time() < hi
                    if ok:
                        ok = bp.open_status(hours, t).open and bp.open_status(hours, end - timedelta(minutes=1)).open
                    if ok:
                        pad = timedelta(minutes=cfg.buffer_min)
                        ok = not any(bs < end + pad and be + pad > t for bs, be in busy)
                    if ok:
                        out.append(Slot(t, end, res.id if res else "", res.name if res else ""))
                    t += timedelta(minutes=cfg.slot_step_min)
    out.sort(key=lambda s: (s.start, s.resource))
    return _spread(out, limit)


def _spread(slots: list[Slot], limit: int) -> list[Slot]:
    """Offer a spread (morning, midday, afternoon) rather than three slots in a row."""
    if len(slots) <= limit:
        return slots
    step = len(slots) / limit
    return [slots[int(i * step)] for i in range(limit)]


async def slot_is_free(profile, calendar, service, resource_id: str, start: datetime, now=None, party_size: int = 0) -> Slot | None:
    """Re-check one slot at write time. Returns the slot if it is still open."""
    day = type("W", (), {"day": start.date(), "window": lambda self: (start.time(), start.time())})()
    res = [r for r in profile.booking.resources if r.id == resource_id]
    found = await find_slots(profile, calendar, service=service, resource_query=res[0].id if res else "", window=day,
                             now=now, limit=500, party_size=party_size)
    return next((s for s in found if s.start == start and (not resource_id or s.resource == (res[0].id if res else ""))), None)


# ------------------------------------------------------------------ actions
def _parse_start(text: str, profile) -> datetime:
    dt = datetime.fromisoformat(str(text))
    return dt.replace(tzinfo=_tz(profile)) if dt.tzinfo is None else dt.astimezone(_tz(profile))


def _key(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:24]


def build_actions(profile, *, clock=None) -> list[actions.ActionSpec]:
    """The booking actions this business gets. `clock()` returns the current time (a fixed one in tests)."""
    now = clock or (lambda: datetime.now(_tz(profile)))
    cfg = profile.booking

    def svc(args):
        s = profile.find_service(str(args.get("service", "")))
        if s is None and str(args.get("service", "")).strip():
            raise Declined("unknown_service", "ask which service they mean; offer the ones you have")
        return s

    async def check(args, env):
        service = svc(args)
        from dates import resolve

        window = resolve(str(args.get("when", "")), now()) if args.get("when") else None
        slots = await find_slots(profile, env.connectors.calendar, service=service, resource_query=str(args.get("resource", "")),
                                 window=window, now=now(), limit=3 if not args.get("more") else 6,
                                 party_size=int(args.get("party_size") or 0))
        if not slots:
            return {"slots": [], "say": "no_openings: offer another day, a different person, or the waitlist" if cfg.waitlist
                    else "no_openings: offer another day or a person"}
        today = now().date()
        return {"slots": [s.as_dict(today) for s in slots],
                "say": spoken.options([s.said(today) for s in slots], ask="Which works best?")}

    def read_back_book(args):
        try:
            start = _parse_start(args["start"], profile)
            return (f"{args.get('service', 'an appointment')} on {spoken.say_date(start, today=now().date())} at "
                    f"{spoken.say_time(start)}" + (f" with {args['resource']}" if args.get("resource") else "")
                    + (f" for {args['party_size']}" if args.get("party_size") else "")
                    + f", under the name {args.get('name', '')}. Is that right?")
        except (KeyError, ValueError):
            return "the booking details. Is that right?"

    async def book(args, env):
        service = svc(args)
        start = _parse_start(args["start"], profile)
        party = int(args.get("party_size") or 0)
        slot = await slot_is_free(profile, env.connectors.calendar, service, str(args.get("resource", "")), start, now(), party)
        if slot is None:
            raise Declined("slot_taken", "that time is no longer open; offer other times from check_availability")
        name = str(args.get("name", "")).strip()[:80]
        notes = "; ".join(x for x in (f"party of {party}" if party else "", str(args.get("notes", ""))[:300],
                                      f"ref {str(args.get('reference', ''))[:40]}" if args.get("reference") else "") if x)
        bid = _key(env.state.tenant_id, env.state.room, slot.start.isoformat(), slot.resource, name)[:12]
        event = Event(title=f"{service.name if service else 'Appointment'} - {name}", start=slot.start, end=slot.end,
                      resource=(next((r.calendar or r.id for r in cfg.resources if r.id == slot.resource), "")),
                      attendee=name, notes=notes)
        event_id = await env.connectors.calendar.create(event, bid)
        _write(env.state.tenant_id, "bookings", {"id": bid, "event": event_id, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                                 "tenant": env.state.tenant_id, "caller": _ck(env.state), "name": name,
                                                 "service": service.id if service else "", "resource": slot.resource,
                                                 "start": slot.start.isoformat(), "end": slot.end.isoformat(),
                                                 "party": party, "notes": notes, "series": str(args.get("_series", "")),
                                                 "status": "booked", "source": "assistant"})
        out = {"booking_id": bid, "when": slot.said(now().date()), "prep": service.prerequisites if service and service.prerequisites else ""}
        if cfg.confirm_sms and env.connectors.sms is not None and args.get("phone"):
            try:
                await env.connectors.sms.send(str(args["phone"]), f"{profile.name}: confirmed {slot.said(now().date())}.", f"sms-{bid}")
                out["text_sent"] = True
            except ConnectorError:
                out["text_sent"] = False
        return out

    async def series(args, env):
        count = max(1, min(int(args.get("count") or 1), cfg.max_series))
        gap = {"weekly": 7, "biweekly": 14, "monthly": 28}.get(str(args.get("repeat", "weekly")), 7)
        first = _parse_start(args["start"], profile)
        service = svc(args)
        sid = _key(env.state.room, args["start"], args.get("repeat"), count)[:10]
        made, clashes = [], []
        for i in range(count):
            when = first + timedelta(days=gap * i)
            if await slot_is_free(profile, env.connectors.calendar, service, str(args.get("resource", "")), when, now()) is None:
                clashes.append(spoken.say_date(when, today=now().date()))
        if clashes:
            raise Declined("series_conflict", "these dates are not open: " + ", ".join(clashes) + "; offer another start day or a shorter series")
        for i in range(count):
            r = await book({**args, "start": (first + timedelta(days=gap * i)).isoformat(), "_series": sid}, env)
            made.append(r["when"])
        return {"series": sid, "count": len(made), "first": made[0], "last": made[-1]}

    async def mine(args, env):
        today = now()
        rows = [r for r in bookings(env.state.tenant_id).values() if r.get("status") == "booked" and _owns(env.state, r, str(args.get("phone", "")))
                and datetime.fromisoformat(r["start"]) >= today]
        rows.sort(key=lambda r: r["start"])
        return {"bookings": [{"booking_id": r["id"], "service": r["service"], "when": f"{spoken.say_date(datetime.fromisoformat(r['start']), today=today.date())} at {spoken.say_time(datetime.fromisoformat(r['start']))}"}
                             for r in rows[:5]]}

    def _own(args, env):
        rec = bookings(env.state.tenant_id).get(str(args.get("booking_id", "")))
        if not rec or rec.get("status") != "booked" or not _owns(env.state, rec, str(args.get("phone", ""))):
            raise Declined("not_found", "I cannot find that booking for this caller; offer to check with a person")
        return rec

    async def reschedule(args, env):
        rec = _own(args, env)
        service = profile.find_service(rec["service"]) if rec["service"] else None
        start = _parse_start(args["start"], profile)
        slot = await slot_is_free(profile, env.connectors.calendar, service, rec["resource"], start, now())
        if slot is None:
            raise Declined("slot_taken", "that time is no longer open; offer other times from check_availability")
        await env.connectors.calendar.move(rec["event"], slot.start, slot.end)
        _write(env.state.tenant_id, "bookings", {"id": rec["id"], "start": slot.start.isoformat(), "end": slot.end.isoformat(),
                                                 "status": "booked", "moved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        await _backfill(profile, env, rec)
        return {"booking_id": rec["id"], "when": slot.said(now().date())}

    async def cancel(args, env):
        rec = _own(args, env)
        await env.connectors.calendar.cancel(rec["event"])
        _write(env.state.tenant_id, "bookings", {"id": rec["id"], "status": "cancelled",
                                                 "cancelled_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        filled = await _backfill(profile, env, rec)
        return {"booking_id": rec["id"], "cancelled": True, "waitlist_notified": filled}

    async def join_waitlist(args, env):
        wid = _key(env.state.tenant_id, _ck(env.state) or args.get("phone"), args.get("service"), args.get("when"))[:12]
        _write(env.state.tenant_id, "waitlist", {"id": wid, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                                 "caller": _ck(env.state), "name": str(args.get("name", ""))[:80],
                                                 "phone": str(args.get("phone", "")), "service": str(args.get("service", "")),
                                                 "resource": str(args.get("resource", "")), "when": str(args.get("when", ""))[:80],
                                                 "status": "waiting"})
        return {"waitlist_id": wid}

    async def register(args, env):
        ev = next((c for c in cfg.classes if c.id == str(args.get("class_id", ""))), None)
        if ev is None:
            raise Declined("unknown_class", "offer the classes you have")
        seats = max(1, int(args.get("seats") or 1))
        taken = sum(r.get("seats", 1) for r in registrations(env.state.tenant_id).values()
                    if r.get("class") == ev.id and r.get("status") == "registered")
        if taken + seats > ev.capacity:
            raise Declined("full", f"{max(0, ev.capacity - taken)} seats left; offer fewer seats or another class")
        rid = _key(env.state.room, ev.id, args.get("name"), seats)[:12]
        _write(env.state.tenant_id, "registrations", {"id": rid, "class": ev.id, "name": str(args.get("name", ""))[:80], "seats": seats,
                                                      "caller": _ck(env.state), "status": "registered",
                                                      "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        return {"registration_id": rid, "class": ev.name, "when": f"{spoken.say_date(ev.start, today=now().date())} at {spoken.say_time(ev.start)}",
                "prep": ev.prep, "seats_left": ev.capacity - taken - seats}

    base = dict(connector="calendar")
    return [
        actions.ActionSpec("check_availability", "read", check, verify="none", retries=1, **base),
        actions.ActionSpec("book_appointment", "write", book, read_back=read_back_book, retries=0,
                           visible=("booking_id", "when", "prep", "text_sent"), undo=lambda a, r: ("cancel_booking", {"booking_id": r["booking_id"]}),
                           daily_limit=3, **base),
        actions.ActionSpec("book_series", "write", series, read_back=lambda a: f"{a.get('count')} visits, {a.get('repeat', 'weekly')}, starting {a.get('start')}. Is that right?", **base),
        actions.ActionSpec("my_bookings", "read", mine, verify="caller_id", **base),
        actions.ActionSpec("reschedule_booking", "write", reschedule, read_back=lambda a: f"move it to {a.get('start')}. Is that right?", **base),
        actions.ActionSpec("cancel_booking", "write", cancel, read_back=lambda a: "cancel that booking. Is that right?", **base),
        actions.ActionSpec("join_waitlist", "write", join_waitlist, verify="none", connector="waitlist"),
        actions.ActionSpec("register_class", "write", register, read_back=lambda a: f"{a.get('seats', 1)} seat(s) for {a.get('name', '')}. Is that right?", connector="registrations"),
    ]


async def _backfill(profile, env, freed: dict) -> int:
    """A slot opened up: tell the first matching waitlist entry by text (feature 18.5). Returns how many were told."""
    if not profile.booking.waitlist or env.connectors.sms is None:
        return 0
    for w in waitlist(env.state.tenant_id).values():
        if w.get("status") != "waiting" or w.get("service") not in ("", freed.get("service")) or not w.get("phone"):
            continue
        try:
            when = datetime.fromisoformat(freed["start"])
            await env.connectors.sms.send(
                w["phone"], f"{profile.name}: an opening came up on {spoken.say_date(when)} at {spoken.say_time(when)}. Call us to take it.",
                f"wl-{w['id']}-{freed['id']}")
            _write(env.state.tenant_id, "waitlist", {"id": w["id"], "status": "notified"})
            return 1
        except ConnectorError:
            continue
    return 0
