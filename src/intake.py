"""Structured intake by voice (features 12.3, 12.4, 4.6, 18.9, 18.7, 18.10, 18.11, 18.21, 18.23, 18.27 and the packs).

The profile lists the fields. Code picks the next question, validates and normalises each answer (phone, email, date,
time, number, choice), applies conditional questions, scores leads, finds urgency and builds the read-back. The model
only speaks and relays the caller's words: it cannot skip a required field, and a bad value is returned as an error to
ask again, never stored.
"""
from __future__ import annotations

import re
import time as _time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

import dates
import messages
import spoken

_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")
_YES = re.compile(r"\b(?:yes|yeah|yep|yup|sure|correct|right|ok|okay|please|absolutely|that'?s right|affirmative)\b")
_NO = re.compile(r"\b(?:no|nope|nah|not|don'?t|never|negative)\b")
_SPOKEN_AT = re.compile(r"\s+(?:at|\(at\))\s+")
_SPOKEN_DOT = re.compile(r"\s+dot\s+", re.I)


@dataclass
class IntakeRun:
    spec: object
    answers: dict = field(default_factory=dict)
    current: str = ""
    skipped: set = field(default_factory=set)
    confirmed: bool = False
    saved_id: str = ""
    started: float = field(default_factory=_time.monotonic)
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])


def start(spec) -> IntakeRun:
    run = IntakeRun(spec)
    first = next_field(run)
    run.current = first.id if first else ""
    return run


def _applies(f, answers: dict) -> bool:
    if not f.when:
        return True
    return str(answers.get(f.when["field"], "")).lower() == f.when.get("equals", "").lower()


def fields_in_play(run: IntakeRun) -> list:
    return [f for f in run.spec.fields if _applies(f, run.answers)]


def next_field(run: IntakeRun):
    for f in fields_in_play(run):
        if f.id not in run.answers and f.id not in run.skipped:
            return f
    return None


def get_field(run: IntakeRun, field_id: str):
    return next((f for f in run.spec.fields if f.id == field_id), None)


def progress(run: IntakeRun) -> tuple[int, int]:
    inplay = fields_in_play(run)
    return sum(1 for f in inplay if f.id in run.answers or f.id in run.skipped), len(inplay)


# ------------------------------------------------------------------ validation
def validate(f, raw: str, *, phone=None, now: datetime | None = None) -> tuple[bool, str, str]:
    """(ok, normalised value, why not). The error text is a hint for how to ask again."""
    text = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not text:
        return False, "", "no answer heard"
    kind = f.kind
    if kind == "name":
        name = re.sub(r"[^A-Za-z'’.\- ]", "", text).strip()
        if len(name) < 2:
            return False, "", "ask for the name again and offer to spell it"
        return True, name[:80], ""
    if kind == "phone":
        if phone is None:
            import tools

            phone = tools.normalize_phone_number
        norm = phone(text)
        return (True, norm, "") if norm else (False, "", "that is not a full phone number; ask for all the digits, or the keypad")
    if kind == "email":
        e = _SPOKEN_DOT.sub(".", _SPOKEN_AT.sub("@", text.lower())).replace(" ", "")
        return (True, e, "") if _EMAIL.match(e) else (False, "", "that does not look like an email; ask them to spell it")
    if kind == "date":
        r = dates.resolve(text, now, past=getattr(f, "past", False))
        if r is None:
            try:
                d = datetime.fromisoformat(text[:10]).date()
            except ValueError:
                return False, "", "ask for the day and month, for example March fourth"
            return True, d.isoformat(), ""
        return True, r.day.isoformat(), ""
    if kind == "time":
        t = dates._clock(text.lower()) or dates._clock("at " + text.lower())
        m = re.match(r"^(\d{1,2}):(\d{2})$", text)
        if t is None and m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            return True, f"{int(m.group(1)):02d}:{m.group(2)}", ""
        return (True, t.strftime("%H:%M"), "") if t else (False, "", "ask for a time such as two thirty in the afternoon")
    if kind == "number":
        m = re.search(r"-?\d+(?:\.\d+)?", text.replace(",", ""))
        if m:
            return True, m.group(), ""
        words = {w: i for i, w in enumerate(spoken._ONES)}
        for w in text.lower().split():
            if w in words:
                return True, str(words[w]), ""
        return False, "", "ask for a number"
    if kind == "yesno":
        low = text.lower()
        if _YES.search(low) and not _NO.search(low):
            return True, "yes", ""
        if _NO.search(low):
            return True, "no", ""
        return False, "", "ask for a yes or a no"
    if kind == "choice":
        low = text.lower()
        exact = [c for c in f.choices if c.lower() == low]
        hits = exact or [c for c in f.choices if c.lower() in low or low in c.lower()]
        if len(hits) == 1:
            return True, hits[0], ""
        return False, "", "offer the choices: " + ", ".join(f.choices)
    if kind == "address":
        if re.search(r"\d", text) and len(text.split()) >= 3:
            return True, text[:160], ""
        return False, "", "ask for the street number and street name"
    return True, text[:400], ""


@dataclass
class Outcome:
    status: str  # asked | invalid | collected | urgent | unknown_field
    next: object = None  # the next IntakeField when status == asked
    error: str = ""
    urgent: object = None  # the matching rule
    say: str = ""


def answer(run: IntakeRun, raw: str, field_id: str = "", *, phone=None, now=None) -> Outcome:
    """Record the answer to the current question (or to `field_id`, for a correction) and move on."""
    f = get_field(run, field_id) if field_id else (get_field(run, run.current) if run.current else None)
    if f is None:
        return Outcome("unknown_field", error="no such question")
    ok, value, why = validate(f, raw, phone=phone, now=now)
    if not ok:
        return Outcome("invalid", f, error=why)
    run.answers[f.id] = value
    run.confirmed = False
    for other in run.spec.fields:  # an answer that switches a conditional question off removes its stale answer
        if other.id in run.answers and not _applies(other, run.answers):
            del run.answers[other.id]
    rule = urgency(run.spec, run.answers)
    if rule is not None:
        return Outcome("urgent", urgent=rule, say=rule.line)
    nxt = next_field(run)
    run.current = nxt.id if nxt else ""
    return Outcome("asked", nxt) if nxt else Outcome("collected")


def skip(run: IntakeRun) -> bool:
    """The caller will not answer an optional question. Required questions cannot be skipped."""
    f = get_field(run, run.current)
    if f is None or f.required:
        return False
    run.skipped.add(f.id)
    nxt = next_field(run)
    run.current = nxt.id if nxt else ""
    return True


def urgency(spec, answers: dict):
    """The most serious matching rule (emergency over urgent), or None."""
    best = None
    for r in spec.rules:
        if not r.level or not _matches(r, answers):
            continue
        if best is None or (r.level == "emergency" and best.level != "emergency"):
            best = r
    return best


def _matches(r, answers: dict) -> bool:
    v = str(answers.get(r.field, ""))
    if not v:
        return False
    if r.equals and v.lower() == r.equals.lower():
        return True
    if r.contains and r.contains.lower() in v.lower():
        return True
    if r.gte is not None:
        try:
            return float(v) >= r.gte
        except ValueError:
            return False
    return False


def score(spec, answers: dict) -> int:
    return sum(r.points for r in spec.rules if r.points and _matches(r, answers))


def readback(run: IntakeRun) -> str:
    """What the caller is asked to confirm: only the fields collected, said the way people say them (feature 12.4)."""
    parts = []
    for f in fields_in_play(run):
        if f.id not in run.answers or f.sensitive:
            continue
        v = run.answers[f.id]
        say = spoken.read_back("name" if f.spell and f.kind != "email" else f.kind if f.kind in ("phone", "email", "date", "time") else "text", v)
        label = f.ask.rstrip("?").strip()
        parts.append(f"{f.id.replace('_', ' ')}: {say}")
    return "; ".join(parts)


def missing_required(run: IntakeRun) -> list[str]:
    return [f.id for f in fields_in_play(run) if f.required and f.id not in run.answers]


def record(run: IntakeRun, state) -> dict:
    """The stored form. Sensitive fields are kept for the business but never returned to the model."""
    return {"id": run.run_id, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tenant": state.tenant_id,
            "room": state.room, "intake": run.spec.id, "verified": state.verified, "answers": dict(run.answers),
            "score": score(run.spec, run.answers), "urgency": (urgency(run.spec, run.answers).level
                                                                if urgency(run.spec, run.answers) else ""),
            "status": "new"}


def save(run: IntakeRun, state) -> str | None:
    """Write the form to disk (synced) before 'saved' is said. Returns its id or None."""
    import os

    rec = record(run, state)
    path = messages._tenant_file(messages._dir("INTAKES_DIR", "data/intakes"), state.tenant_id)
    return rec["id"] if messages._append(path, rec) else None
