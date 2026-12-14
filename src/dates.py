"""Relative dates and times resolved in code (feature 20.11). The model never does calendar arithmetic.

`resolve("next friday", now)` returns the date, how sure we are, and the phrase to read back. Anything we cannot
resolve returns None and the assistant asks for the date instead of guessing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import spoken

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "ten": 10, "eleven": 11, "twelve": 12}
_PARTS = {"morning": (time(9), time(12)), "afternoon": (time(13), time(17)), "evening": (time(17), time(20)),
          "noon": (time(12), time(13)), "lunchtime": (time(12), time(13))}


@dataclass
class Resolved:
    day: date
    part: str = ""  # morning | afternoon | evening | ""
    at: time | None = None
    ambiguous: bool = False  # the phrase can mean two days: read it back and let the caller correct it
    said: str = ""

    def window(self) -> tuple[time, time] | None:
        if self.at:
            return self.at, self.at
        return _PARTS.get(self.part)


def _weekday(name: str) -> int | None:
    for i, w in enumerate(_WEEKDAYS):
        if name == w or (len(name) >= 3 and w.startswith(name) and name in ("mon", "tue", "tues", "wed", "thu", "thur", "thurs", "fri", "sat", "sun")):
            return i
    return None


def _num(word: str) -> int | None:
    return int(word) if word.isdigit() else _NUM.get(word)


def _clock(text: str) -> time | None:
    m = re.search(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)\b", text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        pm = m.group(3).startswith("p")
        if not 1 <= h <= 12 or mi > 59:
            return None
        return time((h % 12) + (12 if pm else 0), mi)
    m = re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\b", text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if 1 <= h <= 7:  # "at 3" in office hours means the afternoon: say so back so the caller can correct it
            return time(h + 12, mi)
        if 8 <= h <= 11 or h == 12:
            return time(h, mi)
    return None


def resolve(text: str, now: datetime | None = None, past: bool = False) -> Resolved | None:
    """`past=True` is for things that already happened (a claim, a fall): yesterday, last Tuesday, 3 days ago."""
    now = now or datetime.now()
    if past:
        return _resolve_past(text, now)
    today = now.date()
    t = re.sub(r"[^a-z0-9: ./]", " ", str(text or "").lower())
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return None
    part = next((p for p in _PARTS if re.search(rf"\b{p}\b", t)), "")
    part = "" if part in ("noon", "lunchtime") else part
    at = _clock(t) or (time(12) if re.search(r"\b(noon|lunchtime)\b", t) else None)
    day: date | None = None
    ambiguous = False

    if re.search(r"\bday after tomorrow\b", t):
        day = today + timedelta(days=2)
    elif re.search(r"\btomorrow\b", t):
        day = today + timedelta(days=1)
    elif re.search(r"\b(today|tonight|this evening|this afternoon|this morning)\b", t):
        day = today
        part = part or ("evening" if re.search(r"tonight|this evening", t) else "")
    else:
        m = re.search(r"\bin (a|an|\w+) (day|days|week|weeks)\b", t)
        w = re.search(r"\b(a|one|two|three|four|1|2|3|4) weeks? (?:from|after) (?:(next|this) )?([a-z]+)\b", t)
        n = re.search(r"\b(?:the )?(\d{1,2})(?:st|nd|rd|th)\b", t)
        md = re.search(rf"\b({'|'.join(_MONTHS)}|{'|'.join(m_[:3] for m_ in _MONTHS)}) (\d{{1,2}})(?:st|nd|rd|th)?\b", t)
        num = re.search(r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?\b", t)
        wd = re.search(r"\b(?:(next|this|coming) )?(monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tues?|wed|thurs?|fri|sat|sun)\b", t)
        if w:
            k = _num(w.group(1))
            base = _weekday(w.group(3))
            if k and base is not None:
                first = today + timedelta(days=(base - today.weekday()) % 7 or 7)
                day = first + timedelta(weeks=k)
        elif m:
            k = _num(m.group(1))
            if k:
                day = today + timedelta(days=k * (7 if m.group(2).startswith("week") else 1))
        elif md:
            mon = next(i for i, name in enumerate(_MONTHS, 1) if name.startswith(md.group(1)))
            day = _safe(today.year, mon, int(md.group(2)))
            if day and day < today:
                day = _safe(today.year + 1, mon, int(md.group(2)))
        elif num:
            a, b = int(num.group(1)), int(num.group(2))
            if a > 12 and b <= 12:
                return None  # day first: not the US habit, so ask
            year = int(num.group(3)) + (2000 if num.group(3) and len(num.group(3)) == 2 else 0) if num.group(3) else today.year
            day = _safe(year, a, b)
            if day and not num.group(3) and day < today:
                day = _safe(year + 1, a, b)
            ambiguous = bool(day) and a <= 12 and b <= 12 and a != b and b <= 12
        elif wd:
            target = _weekday(wd.group(2))
            word = wd.group(1) or ""
            if target is None:
                return None
            delta = (target - today.weekday()) % 7
            if word == "next":
                this_week = today + timedelta(days=delta)
                monday_next = today + timedelta(days=7 - today.weekday())
                day = this_week if this_week >= monday_next else monday_next + timedelta(days=target)
                ambiguous = this_week < monday_next and this_week != today  # "next Friday" on a Monday
            else:
                day = today + timedelta(days=delta or (0 if word == "this" else 7))
        elif n:
            k = int(n.group(1))
            day = _safe(today.year, today.month, k)
            if day is None or day < today:
                nm = today.month % 12 + 1
                day = _safe(today.year + (1 if today.month == 12 else 0), nm, k)
        elif re.search(r"\bnext week\b", t):
            return None  # which day? ask
    if day is None:
        return None
    if day < today:
        return None
    if at and not part:
        part = "morning" if at < time(12) else "afternoon" if at < time(17) else "evening"
    said = spoken.say_date(day, today=today)
    if at:
        said += f" at {spoken.say_time(at)}"
    elif part:
        said += f" in the {part}"
    return Resolved(day, part, at, ambiguous, said)


def _safe(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _resolve_past(text: str, now: datetime) -> Resolved | None:
    today = now.date()
    t = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9/. ]", " ", str(text or "").lower())).strip()
    day: date | None = None
    if re.search(r"\bday before yesterday\b", t):
        day = today - timedelta(days=2)
    elif re.search(r"\b(?:yesterday|last night)\b", t):
        day = today - timedelta(days=1)
    elif re.search(r"\b(?:today|this morning|this afternoon|tonight|just now)\b", t):
        day = today
    else:
        m = re.search(r"\b(a|an|one|two|three|four|five|six|seven|\d+) (day|days|week|weeks) ago\b", t)
        wd = re.search(r"\b(?:last )?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", t)
        md = re.search(rf"\b({'|'.join(_MONTHS)}) (\d{{1,2}})(?:st|nd|rd|th)?(?:,? (\d{{4}}))?\b", t)
        num = re.search(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{2,4})\b", t)
        if m and _num(m.group(1)):
            day = today - timedelta(days=_num(m.group(1)) * (7 if m.group(2).startswith("week") else 1))
        elif md:
            mon = _MONTHS.index(md.group(1)) + 1
            year = int(md.group(3)) if md.group(3) else today.year
            day = _safe(year, mon, int(md.group(2)))
            if day and day > today and not md.group(3):
                day = _safe(year - 1, mon, int(md.group(2)))
        elif num:
            y = int(num.group(3)) + (2000 if len(num.group(3)) == 2 else 0)
            day = _safe(y, int(num.group(1)), int(num.group(2)))
        elif wd:
            target = _weekday(wd.group(1))
            delta = (today.weekday() - target) % 7 or 7
            day = today - timedelta(days=delta)
    if day is None or day > today:
        return None
    return Resolved(day, "", None, False, spoken.say_date(day, today=today))
