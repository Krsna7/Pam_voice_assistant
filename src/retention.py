"""Retention, export and erasure of stored records (Phase 9: 6.3, 19.30, 6.5).

Every store is a JSON-lines file per tenant under `data/`. `purge` removes records older than the profile's retention
days (0 = not kept at all); `export_caller` and `erase_caller` answer a person's request about their own data.
Kept on purpose: the do-not-call list (it must outlive a deletion request or the person is called again), consent
records (proof, holding only a one-way caller key), and the audit logs. Run `scripts/retention.py` from a scheduler.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import callers
import messages
import security

ROOT = Path(__file__).resolve().parent.parent


def _stores(tenant: str) -> dict[str, Path]:
    f = messages._tenant_file
    return {
        "messages": f(messages._dir("MESSAGES_DIR", "data/messages"), tenant),
        "handoffs": f(messages._dir("HANDOFFS_DIR", "data/handoffs"), tenant),
        "intakes": f(messages._dir("INTAKES_DIR", "data/intakes"), tenant),
        "calls": f(Path(os.getenv("CALLS_DIR") or ROOT / "data" / "calls"), tenant),
    }


def _booking_files(tenant: str) -> dict[str, Path]:
    import booking

    return {k: booking._file(tenant, k) for k in ("bookings", "waitlist", "registrations")}


def _read(path: Path) -> list[dict]:
    try:
        return [json.loads(l) for l in path.read_text("utf-8").splitlines() if l.strip()]
    except FileNotFoundError:
        return []
    except ValueError:
        return []


def _rewrite(path: Path, rows: list[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), "utf-8")
    os.replace(tmp, path)


def _old(row: dict, cutoff: datetime) -> bool:
    ts = row.get("ts") or row.get("moved_at") or ""
    try:
        t = datetime.fromisoformat(ts)
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)) < cutoff
    except ValueError:
        return False


def _drop_orphans(rows: list[dict]) -> list[dict]:
    """Update rows (status, assignee, cancel) carry only an id: once their full row is gone they go too."""
    full = {r["id"] for r in rows if r.get("id") and r.get("ts")}
    return [r for r in rows if not r.get("id") or r.get("ts") or r["id"] in full]


def purge(profile, *, now: datetime | None = None, dry_run: bool = True) -> dict[str, int]:
    """Records past retention, per store. `dry_run` counts without deleting."""
    now = now or datetime.now(timezone.utc)
    r = profile.retention
    days = {"messages": r.messages_days, "handoffs": r.handoffs_days, "intakes": r.intakes_days, "calls": r.calls_days}
    out: dict[str, int] = {}
    for name, path in _stores(profile.tenant_id).items():
        rows = _read(path)
        keep = _drop_orphans([x for x in rows if days[name] != 0 and not _old(x, now - timedelta(days=days[name]))])
        out[name] = len(rows) - len(keep)
        if out[name] and not dry_run:
            _rewrite(path, keep)
    # bookings are kept as long as intakes are: they are the business's own schedule
    for name, path in _booking_files(profile.tenant_id).items():
        rows = _read(path)
        keep = _drop_orphans([x for x in rows if not _old(x, now - timedelta(days=max(1, r.intakes_days)))])
        out[name] = len(rows) - len(keep)
        if out[name] and not dry_run:
            _rewrite(path, keep)
    if profile.memory.enabled:
        out["callers"] = callers.purge_expired(profile.tenant_id, profile.memory.retention_days, now) if not dry_run else 0
    return out


def _mine(row: dict, number: str, key: str) -> bool:
    if row.get("caller") == key:
        return True
    digits = re.sub(r"\D", "", number)[-10:]
    flat = json.dumps(row, ensure_ascii=False)
    for field in ("callback_number", "phone"):
        v = str(row.get(field, ""))
        if v and re.sub(r"\D", "", v)[-10:] == digits:
            return True
    ans = row.get("answers") or {}
    return any(re.sub(r"\D", "", str(v))[-10:] == digits for k, v in ans.items() if "phone" in k or k == "number") if ans else False


def _all_files(tenant: str) -> dict[str, Path]:
    return {**_stores(tenant), **_booking_files(tenant)}


def export_caller(tenant: str, number: str, *, actor: str = "system") -> dict:
    """Everything stored about one caller, as a dictionary the person can be given. Logged in the access audit."""
    key = security.caller_key(number)
    out: dict = {}
    for name, path in _all_files(tenant).items():
        rows = [x for x in _read(path) if _mine(x, number, key)]
        if rows:
            out[name] = rows
    mem = callers.recall(tenant, number, days=36500)
    if mem:
        out["memory"] = mem
    security.audit_access(actor, "export_caller", tenant, detail=f"{sum(len(v) if isinstance(v, list) else 1 for v in out.values())} records")
    return out


def erase_caller(tenant: str, number: str, *, actor: str = "system") -> dict[str, int]:
    """Delete one caller's records. Keeps the do-not-call entry and the consent proof (see the module note)."""
    key = security.caller_key(number)
    removed: dict[str, int] = {}
    for name, path in _all_files(tenant).items():
        rows = _read(path)
        gone = {x["id"] for x in rows if x.get("id") and _mine(x, number, key)}
        keep = [x for x in rows if not _mine(x, number, key) and x.get("id") not in gone]
        if len(keep) != len(rows):
            _rewrite(path, keep)
            removed[name] = len(rows) - len(keep)
    if callers.forget(tenant, number):
        removed["memory"] = 1
    security.audit_access(actor, "erase_caller", tenant, detail=f"{sum(removed.values())} records")
    return removed
