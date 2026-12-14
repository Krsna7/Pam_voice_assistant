"""What is remembered about a caller between calls (features 12.8, 18.29, 18.4, 4.5, 20.22). Off unless the profile asks.

Keyed by a salted hash of the number, never the number. Stores the first name the caller gave, the date and topic of
earlier calls and any open case id; never health details or anything the caller said word for word. Entries expire
after `memory.retention_days`, and `forget` deletes one caller (feature 19.30).
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import security

ROOT = Path(__file__).resolve().parent.parent
_LOCK = threading.Lock()
MAX_CALLS_KEPT = 5


def _dir() -> Path:
    return Path(os.getenv("CALLERS_DIR") or ROOT / "data" / "callers")


def _path(tenant: str) -> Path:
    return _dir() / (re.sub(r"[^a-z0-9_-]", "_", (tenant or "default").lower()) + ".json")


def _load(tenant: str) -> dict:
    try:
        return json.loads(_path(tenant).read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _save(tenant: str, data: dict) -> bool:
    try:
        p = _path(tenant)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), "utf-8")
        os.replace(tmp, p)
        return True
    except OSError:
        return False


def _fresh(entry: dict, days: int, now: datetime) -> bool:
    try:
        return now - datetime.fromisoformat(entry["last"]) <= timedelta(days=days)
    except (KeyError, ValueError):
        return False


def recall(tenant: str, number: str, days: int = 90, now: datetime | None = None) -> dict | None:
    """What we know about this caller, or None if new or expired."""
    if not number:
        return None
    now = now or datetime.now(timezone.utc)
    entry = _load(tenant).get(security.caller_key(number))
    return entry if entry and _fresh(entry, days, now) else None


def remember(tenant: str, number: str, *, topic: str = "", name: str = "", open_case: str = "", outcome: str = "",
             days: int = 90, now: datetime | None = None) -> bool:
    """Add this call. `topic` is a short label from the profile (an intake or service id), not caller words."""
    if not number:
        return False
    now = now or datetime.now(timezone.utc)
    key = security.caller_key(number)
    with _LOCK:
        data = {k: v for k, v in _load(tenant).items() if _fresh(v, days, now)}  # expired entries drop out here
        e = data.get(key, {"calls": [], "first": now.isoformat(timespec="seconds")})
        if name:
            e["name"] = re.sub(r"[^A-Za-z' -]", "", name)[:40]
        if open_case:
            e["open_case"] = open_case[:40]
        e["calls"] = (e.get("calls", []) + [{"at": now.isoformat(timespec="seconds"), "topic": topic[:40], "outcome": outcome[:30]}])[-MAX_CALLS_KEPT:]
        e["last"] = now.isoformat(timespec="seconds")
        data[key] = e
        return _save(tenant, data)


def forget(tenant: str, number: str) -> bool:
    key = security.caller_key(number)
    with _LOCK:
        data = _load(tenant)
        found = data.pop(key, None) is not None
        _save(tenant, data)
        return found


def purge_expired(tenant: str, days: int, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    with _LOCK:
        data = _load(tenant)
        keep = {k: v for k, v in data.items() if _fresh(v, days, now)}
        if len(keep) != len(data):
            _save(tenant, keep)
        return len(data) - len(keep)


def brief(entry: dict | None, *, greet_by_name: bool = False, now: datetime | None = None) -> str:
    """Lines for the prompt: a returning caller, the last topic, an open case (feature 18.29, 20.22)."""
    if not entry:
        return "New caller: no earlier calls on record. Treat them as a new customer (feature 18.4)."
    now = now or datetime.now(timezone.utc)
    last = (entry.get("calls") or [{}])[-1]
    when = ""
    try:
        days = (now - datetime.fromisoformat(last["at"])).days
        when = "earlier today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago"
    except (KeyError, ValueError):
        pass
    out = [f"Returning caller ({len(entry.get('calls', []))} earlier call(s) on record)."]
    if last.get("topic"):
        out.append(f"Last call{' ' + when if when else ''} was about: {last['topic']}"
                   + (f" (outcome: {last['outcome']})" if last.get("outcome") else "") + ".")
    if entry.get("open_case"):
        out.append(f"Open case: {entry['open_case']}. If they say they already called about this, check it before starting over.")
    if greet_by_name and entry.get("name"):
        out.append(f"Their first name is {entry['name']}; you may use it once, and confirm it is them.")
    out.append("Do not say you remember them unless it helps; never read earlier details aloud without checking it is the right person.")
    return " ".join(out)
