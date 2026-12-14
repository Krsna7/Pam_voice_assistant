"""How things are said aloud (features 20.10, 12.4, 20.12). Pure functions: the model gets the words, code chose them.

Numbers in groups, dates as people say them, times without 24-hour clocks, emails and names spelled on request, and
options offered two or three at a time.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time

_DIGIT = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
          "8": "eight", "9": "nine"}
_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def number_words(n: int) -> str:
    if n < 0:
        return "minus " + number_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")
    if n < 1000:
        return f"{_ONES[n // 100]} hundred" + (f" {number_words(n % 100)}" if n % 100 else "")
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand")):
        if n >= size:
            rest = n % size
            return f"{number_words(n // size)} {name}" + (f" {number_words(rest)}" if rest else "")
    return str(n)


def digits(text: str, groups: tuple[int, ...] | None = None) -> str:
    """'4155550134' -> 'four one five, five five five, zero one three four'. Groups default to phone style."""
    d = re.sub(r"\D", "", str(text or ""))
    if not d:
        return ""
    if groups is None:
        groups = (3, 3, 4) if len(d) == 10 else (3, 3, 3, 4) if len(d) == 11 and d[0] == "1" and False else None
    if groups is None:
        groups = (3,) * (len(d) // 3) + ((len(d) % 3,) if len(d) % 3 else ())
    out, i = [], 0
    for g in groups:
        chunk = d[i:i + g]
        i += g
        if chunk:
            out.append(" ".join(_DIGIT[c] for c in chunk))
    if i < len(d):
        out.append(" ".join(_DIGIT[c] for c in d[i:]))
    return ", ".join(out)


def phone(number: str) -> str:
    """Spoken form of a phone number; a leading country code 1 is dropped for a US number."""
    d = re.sub(r"\D", "", str(number or ""))
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return digits(d)


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def say_date(d: date | datetime, *, today: date | None = None) -> str:
    """'Tuesday, March 4th'. Adds the year only when it is not the current one; says today and tomorrow."""
    d = d.date() if isinstance(d, datetime) else d
    today = today or date.today()
    if d == today:
        return f"today, {d.strftime('%A')}, {d.strftime('%B')} {ordinal(d.day)}"
    if (d - today).days == 1:
        return f"tomorrow, {d.strftime('%A')}, {d.strftime('%B')} {ordinal(d.day)}"
    text = f"{d.strftime('%A')}, {d.strftime('%B')} {ordinal(d.day)}"
    return text + (f", {d.year}" if d.year != today.year else "")


def say_time(t: time | datetime) -> str:
    """'2 in the afternoon', '9:30 in the morning', 'noon'."""
    t = t.time() if isinstance(t, datetime) else t
    if t.hour == 12 and t.minute == 0:
        return "noon"
    if t.hour == 0 and t.minute == 0:
        return "midnight"
    h12 = t.hour % 12 or 12
    part = "in the morning" if t.hour < 12 else "in the afternoon" if t.hour < 17 else "in the evening"
    clock = f"{h12}" if t.minute == 0 else f"{h12}:{t.minute:02d}"
    return f"{clock} {part}"


def say_money(amount: str | float) -> str:
    """'$1,250.50' -> 'one thousand two hundred fifty dollars and fifty cents'."""
    text = re.sub(r"[^\d.]", "", str(amount))
    if not text:
        return str(amount)
    whole, _, cents = text.partition(".")
    dollars, c = int(whole or 0), int((cents + "00")[:2]) if cents else 0
    out = f"{number_words(dollars)} dollar{'s' if dollars != 1 else ''}"
    return out + (f" and {number_words(c)} cent{'s' if c != 1 else ''}" if c else "")


def say_email(email: str) -> str:
    """'a.b@x.com' -> 'a dot b at x dot com'."""
    return str(email or "").lower().replace("@", " at ").replace(".", " dot ").replace("_", " underscore ").replace("-", " dash ")


def spell(text: str) -> str:
    """'Nimmala' -> 'N, I, M, M, A, L, A' (letters and digits only, one pause each)."""
    return ", ".join(c.upper() if c.isalpha() else _DIGIT.get(c, c) for c in str(text or "") if not c.isspace())


def options(items: list[str], *, limit: int = 3, ask: str = "Which works best?") -> str:
    """Offer two or three choices, never a long list (feature 20.12). More are held back and offered on request."""
    items = [i for i in items if i]
    if not items:
        return ""
    head = items[:limit]
    listed = head[0] if len(head) == 1 else ", ".join(head[:-1]) + f", or {head[-1]}"
    more = len(items) - len(head)
    tail = f" I have {more} more if none of those suit." if more > 0 else ""
    return f"{listed}. {ask}{tail}"


def read_back(kind: str, value: str, *, today: date | None = None) -> str:
    """The spoken form of one captured value, for a read-back (feature 12.4)."""
    kind, v = kind.lower(), str(value or "").strip()
    if kind in ("phone", "number_digits"):
        return phone(v)
    if kind == "email":
        return say_email(v)
    if kind in ("name", "spell"):
        return spell(v)
    if kind == "money":
        return say_money(v)
    if kind == "date":
        try:
            return say_date(date.fromisoformat(v[:10]), today=today)
        except ValueError:
            return v
    if kind == "time":
        try:
            return say_time(time.fromisoformat(v[:5]))
        except ValueError:
            return v
    if kind == "digits":
        return digits(v)
    return v
