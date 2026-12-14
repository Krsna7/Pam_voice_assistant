"""The portal's logic (Phases U0 to U5, 10): users and roles, tenant isolation, config drafts with versions, inbox, calls,
bookings, analytics, billing, data controls, agency views. No web framework here: `backend/portal_api.py` is a thin shell.

Rules this file enforces (portal/CLAUDE.md):
* every function that touches tenant data takes the tenant from the signed-in `Principal`, never from the request;
* an agency admin sees a client only through `view_as`, which writes an audit line;
* full phone numbers show only to roles that may see them;
* every change and every export or erasure is written to the audit log;
* every figure is returned with its definition.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

import booking
import business_profile as bp
import callers
import ingest
import messages
import observability as ob
import retention
import security

ROOT = Path(__file__).resolve().parent.parent

ROLES = ("read_only", "staff", "manager", "owner", "agency_admin")
PERMS = {
    "read_only": {"calls.read", "analytics.read"},
    "staff": {"calls.read", "analytics.read", "messages.read", "messages.write", "bookings.read", "bookings.write", "numbers.see"},
    "manager": {"calls.read", "analytics.read", "messages.read", "messages.write", "bookings.read", "bookings.write", "numbers.see",
                "calls.flag", "calls.export", "config.edit", "config.read", "alerts.manage", "knowledge.edit", "integrations.read", "audit.read", "billing.read"},
    "owner": {"calls.read", "analytics.read", "messages.read", "messages.write", "bookings.read", "bookings.write", "numbers.see",
              "calls.flag", "calls.export", "config.edit", "config.read", "alerts.manage", "knowledge.edit", "integrations.read", "audit.read",
              "billing.read", "data.export", "data.erase", "config.publish", "users.manage", "retention.edit"},
}
PERMS["agency_admin"] = set().union(*PERMS.values()) | {"agency.read", "agency.manage", "templates.clone", "config.agency", "impersonate"}
# top-level profile keys a customer may edit in the portal; everything else (numbers, connectors, money tier...) is the agency's
CUSTOMER_EDITABLE = {"voice", "disclosure", "greeting", "hours", "after_hours", "locations", "services", "faqs", "glossary", "guardrails",
                     "messages", "escalation", "keypad", "extra_rules", "consent", "survey", "booking", "accessibility", "links", "limits", "vip",
                     "transfer_targets"}
TARGET_EDITABLE = {"label", "direct", "announce", "spoken", "hours", "overflow", "location"}  # not number / number_env


class PortalError(Exception):
    def __init__(self, code: int, text: str) -> None:
        super().__init__(text)
        self.code, self.text = code, text


def _dir() -> Path:
    return Path(os.getenv("PORTAL_DIR") or ROOT / "data" / "portal")


def _safe(name: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "_", str(name).lower())


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, default=str), "utf-8")
    os.replace(tmp, path)


# ------------------------------------------------------------------ users and sign-in
@dataclass
class Principal:
    user: str
    email: str
    role: str
    tenant: str  # the tenant this request is about
    home_tenant: str  # where the user belongs ("*" for agency staff)
    via: str = "key"
    impersonating: bool = False

    def can(self, perm: str) -> bool:
        return perm in PERMS.get(self.role, set())

    def need(self, perm: str) -> None:
        if not self.can(perm):
            raise PortalError(403, "your role cannot do this")


class Users:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or _dir() / "users.json"

    def _all(self) -> dict:
        return _read_json(self.path, {})

    @staticmethod
    def _h(key: str, salt: str) -> str:
        return hashlib.sha256((salt + key).encode()).hexdigest()

    def create(self, email: str, role: str, tenant: str, name: str = "") -> tuple[str, str]:
        """(user id, API key). The key is shown once and only a salted hash is kept."""
        if role not in ROLES:
            raise PortalError(400, f"role must be one of {ROLES}")
        if role == "agency_admin" and tenant != "*":
            raise PortalError(400, "agency admins belong to '*'")
        if role != "agency_admin" and (not tenant or tenant == "*"):
            raise PortalError(400, "this role needs a tenant")
        data = self._all()
        if any(u["email"] == email.lower() for u in data.values()):
            raise PortalError(409, "that email already has a user")
        uid, key, salt = "u_" + secrets.token_hex(5), "pk_" + secrets.token_urlsafe(24), secrets.token_hex(8)
        data[uid] = {"email": email.lower(), "name": name, "role": role, "tenant": tenant, "salt": salt, "key_hash": self._h(key, salt),
                     "created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "prefs": {}}
        _write_json(self.path, data)
        return uid, key

    def authenticate(self, key: str) -> Principal | None:
        key = str(key or "")
        for uid, u in self._all().items():
            if hmac.compare_digest(self._h(key, u["salt"]), u["key_hash"]):
                return Principal(uid, u["email"], u["role"], u["tenant"], u["tenant"])
        return None

    def get(self, uid: str) -> dict | None:
        return self._all().get(uid)

    def update(self, uid: str, **fields) -> None:
        data = self._all()
        if uid in data:
            data[uid].update(fields)
            _write_json(self.path, data)

    def for_tenant(self, tenant: str) -> list[dict]:
        return [{"id": k, **{x: v for x, v in u.items() if x not in ("salt", "key_hash")}} for k, u in self._all().items() if u["tenant"] == tenant]

    def revoke(self, uid: str) -> bool:
        data = self._all()
        found = data.pop(uid, None) is not None
        _write_json(self.path, data)
        return found

    def issue_session(self, uid: str) -> str:
        """A fresh API key for a user (SSO sign-in). Replaces the old one, so only the newest session works."""
        data = self._all()
        u = data[uid]
        key, u["salt"] = "pk_" + secrets.token_urlsafe(24), secrets.token_hex(8)
        u["key_hash"] = self._h(key, u["salt"])
        _write_json(self.path, data)
        return key

    def sso_login(self, email: str, role: str, tenant: str) -> Principal:
        """A user signed in by an identity provider. Created on first sight, with the mapped role, and no API key."""
        data = self._all()
        for uid, u in data.items():
            if u["email"] == email.lower():
                return Principal(uid, u["email"], u["role"], u["tenant"], u["tenant"], via="sso")
        if not tenant or role == "agency_admin":
            raise PortalError(403, "no tenant is mapped to this account")
        uid = "u_" + secrets.token_hex(5)
        data[uid] = {"email": email.lower(), "name": "", "role": role, "tenant": tenant, "salt": "", "key_hash": "!", "prefs": {},
                     "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        _write_json(self.path, data)
        return Principal(uid, email.lower(), role, tenant, tenant, via="sso")


def audit(p: Principal, action: str, detail: str = "") -> None:
    security.audit_access(f"{p.email}{' (agency)' if p.impersonating else ''}", action, p.tenant, detail=detail)


def view_as(p: Principal, tenant: str) -> Principal:
    """An agency admin opens a client's portal. Only agency admins can; every use is audited (feature 19.4)."""
    p.need("impersonate")
    if tenant not in {x.tenant_id for x in bp.registry().by_id.values()}:
        raise PortalError(404, "no such client")
    q = Principal(p.user, p.email, p.role, tenant, p.home_tenant, p.via, True)
    audit(q, "view_as", f"agency admin opened {tenant}")
    return q


def audit_log(p: Principal, limit: int = 200) -> list[dict]:
    p.need("audit.read")
    path = Path(os.getenv("AUDIT_DIR") or ROOT / "data" / "audit") / f"access-{_safe(p.tenant)}.jsonl"
    rows = []
    try:
        rows = [json.loads(l) for l in path.read_text("utf-8").splitlines() if l.strip()]
    except FileNotFoundError:
        pass
    return rows[-limit:][::-1]


# ------------------------------------------------------------------ the profile and its drafts (19.16 to 19.22)
def _profile_file(tenant: str) -> Path:
    for path in sorted(bp.profiles_dir().glob("*.yaml")):
        if path.name.startswith("_"):
            continue
        try:
            d = yaml.safe_load(path.read_text("utf-8")) or {}
        except yaml.YAMLError:
            continue
        if (d.get("tenant_id") or d.get("id")) == tenant:
            return path
    raise PortalError(404, "no profile for this tenant")


def _cfg_dir(tenant: str) -> Path:
    return _dir() / "config" / _safe(tenant)


def live_config(p: Principal) -> dict:
    p.need("config.read")
    return yaml.safe_load(_profile_file(p.tenant).read_text("utf-8"))


def draft(p: Principal) -> dict:
    p.need("config.read")
    return _read_json(_cfg_dir(p.tenant) / "draft.json", None) or copy.deepcopy(live_config(p))


def _check_edit(p: Principal, key: str, value) -> None:
    if key not in CUSTOMER_EDITABLE and not p.can("config.agency"):
        raise PortalError(403, f"'{key}' is set by your agency")
    if key == "transfer_targets" and not p.can("config.agency"):
        live = live_config(p).get("transfer_targets", {})
        if set(value) != set(live):
            raise PortalError(403, "teams are added or removed by your agency")
        for name, t in value.items():
            for field_ in set(t) - TARGET_EDITABLE:
                if t.get(field_) != live[name].get(field_):
                    raise PortalError(403, f"'{field_}' of a team is set by your agency")


def set_section(p: Principal, key: str, value) -> dict:
    """Change one top-level section of the draft. Validates the whole draft; a bad edit is refused and nothing is saved."""
    p.need("config.edit")
    _check_edit(p, key, value)
    d = draft(p)
    d[key] = value
    try:
        bp.BusinessProfile.model_validate(d)
    except Exception as exc:
        raise PortalError(422, "that change is not valid: " + _first_error(exc)) from exc
    _save_draft(p, d)
    audit(p, "config.draft", key)
    return d


def _live_hash(p: Principal) -> str:
    return hashlib.sha256(_profile_file(p.tenant).read_bytes()).hexdigest()


def _save_draft(p: Principal, d: dict) -> None:
    path = _cfg_dir(p.tenant) / "draft.json"
    if not path.exists():  # remember which live file this draft started from
        _write_json(_cfg_dir(p.tenant) / "draft-base.json", {"live": _live_hash(p)})
    _write_json(path, d)


def _first_error(exc: Exception) -> str:
    errs = getattr(exc, "errors", None)
    if callable(errs):
        e = errs()[0]
        return f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}"
    return str(exc)[:200]


def discard_draft(p: Principal) -> None:
    p.need("config.edit")
    (_cfg_dir(p.tenant) / "draft.json").unlink(missing_ok=True)
    (_cfg_dir(p.tenant) / "draft-base.json").unlink(missing_ok=True)
    audit(p, "config.discard")


def _flat(d, prefix="") -> dict:
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(_flat(v, f"{prefix}{k}."))
    elif isinstance(d, list) and all(isinstance(x, dict) and "id" in x for x in d) and d:
        for x in d:
            out.update(_flat(x, f"{prefix}[{x['id']}]."))
    else:
        out[prefix.rstrip(".")] = d
    return out


def diff(p: Principal) -> list[dict]:
    """What publishing would change: [{path, was, now}], so a manager can read it before they publish."""
    live, new = _flat(live_config(p)), _flat(draft(p))
    out = []
    for k in sorted(set(live) | set(new)):
        if live.get(k, "<none>") != new.get(k, "<none>"):
            out.append({"path": k, "was": live.get(k), "now": new.get(k)})
    return out


def versions(p: Principal) -> list[dict]:
    p.need("config.read")
    meta = _read_json(_cfg_dir(p.tenant) / "versions.json", [])
    return meta[::-1]


def publish(p: Principal, note: str = "") -> dict:
    p.need("config.publish")
    d = draft(p)
    try:
        prof = bp.BusinessProfile.model_validate(d)
    except Exception as exc:
        raise PortalError(422, "the draft is not valid: " + _first_error(exc)) from exc
    changes = diff(p)
    if not changes:
        raise PortalError(409, "nothing to publish")
    base = _read_json(_cfg_dir(p.tenant) / "draft-base.json", {}).get("live")
    if base and base != _live_hash(p):
        raise PortalError(409, "the live settings changed since this draft was started (someone else published); discard the draft and redo the change")
    path = _profile_file(p.tenant)
    meta = _read_json(_cfg_dir(p.tenant) / "versions.json", [])
    n = (meta[-1]["version"] + 1) if meta else 1
    if not meta:  # keep what is live now as version 0, so the first publish can be rolled back
        _write_text(_cfg_dir(p.tenant) / "v0.yaml", path.read_text("utf-8"))
        meta.append({"version": 0, "by": "system", "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "note": "before the portal", "changes": 0})
        n = 1
    text = yaml.safe_dump(d, sort_keys=False, allow_unicode=True, width=120)
    _write_text(_cfg_dir(p.tenant) / f"v{n}.yaml", text)
    _write_text(path, text)  # atomic: the worker reloads on its next call
    bp.reset_registry()
    meta.append({"version": n, "by": p.email, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "note": note[:200], "changes": len(changes)})
    _write_json(_cfg_dir(p.tenant) / "versions.json", meta)
    (_cfg_dir(p.tenant) / "draft.json").unlink(missing_ok=True)
    (_cfg_dir(p.tenant) / "draft-base.json").unlink(missing_ok=True)
    audit(p, "config.publish", f"v{n}: {len(changes)} change(s)")
    return {"version": n, "changes": len(changes), "profile": prof.id}


def rollback(p: Principal, version: int) -> dict:
    p.need("config.publish")
    src = _cfg_dir(p.tenant) / f"v{int(version)}.yaml"
    if not src.exists():
        raise PortalError(404, "no such version")
    text = src.read_text("utf-8")
    bp.BusinessProfile.model_validate(yaml.safe_load(text))
    meta = _read_json(_cfg_dir(p.tenant) / "versions.json", [])
    n = meta[-1]["version"] + 1
    _write_text(_cfg_dir(p.tenant) / f"v{n}.yaml", text)
    _write_text(_profile_file(p.tenant), text)
    bp.reset_registry()
    meta.append({"version": n, "by": p.email, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "note": f"rollback to v{version}", "changes": 0})
    _write_json(_cfg_dir(p.tenant) / "versions.json", meta)
    (_cfg_dir(p.tenant) / "draft.json").unlink(missing_ok=True)
    (_cfg_dir(p.tenant) / "draft-base.json").unlink(missing_ok=True)
    audit(p, "config.rollback", f"to v{version}")
    return {"version": n, "restored": int(version)}


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, "utf-8")
    os.replace(tmp, path)


def preview_prompt(p: Principal) -> dict:
    """What the assistant will be told, built from the DRAFT: the manager's test sandbox (feature 10.3). No keys, no call."""
    try:
        import prompt
        import promptlint
        import tools
        import tools_ext
    except ImportError as exc:  # the portal image does not carry the worker's voice packages
        raise PortalError(503, "the preview needs the worker's packages (livekit-agents); run the portal where they are installed") from exc

    prof = bp.BusinessProfile.model_validate(draft(p))
    text = prompt.build_instructions(False, prof)
    names = {t.info.name for t in [*tools.tools_for(prof), *tools_ext.ext_tools_for(prof)]}
    return {"instructions": text, "tools": sorted(names), "opening": prompt.opening_line(prof, False, prof.status(), None),
            "lint": [f.__dict__ for f in promptlint.lint(text, names, prof)]}


# ------------------------------------------------------------------ knowledge (19.19, 18.44)
def ingest_text(p: Principal, text: str, source: str = "") -> int:
    p.need("knowledge.edit")
    existing = {f["id"] for f in draft(p).get("faqs", [])}
    n = ingest.add_candidates(p.tenant, ingest.extract(text, source), existing)
    audit(p, "knowledge.ingest", f"{n} candidate(s)")
    return n


def ingest_url(p: Principal, url: str, *, fetcher=None) -> int:
    p.need("knowledge.edit")
    try:
        text = (fetcher or ingest.fetch_page)(url)
    except security.UnsafeUrl as exc:
        raise PortalError(400, f"that address cannot be read: {exc}") from exc
    return ingest_text(p, text, url)


def candidates(p: Principal) -> list[dict]:
    p.need("knowledge.edit")
    return ingest.load(p.tenant)


def review_candidate(p: Principal, cid: str, decision: str, edited: dict | None = None) -> dict:
    p.need("knowledge.edit")
    entry = ingest.review(p.tenant, cid, decision, edited=edited)
    if entry is not None:
        d = draft(p)
        faqs = [f for f in d.get("faqs", []) if f["id"] != entry["id"]] + [entry]
        set_section(p, "faqs", faqs)  # validated like any edit; goes live only on publish
    audit(p, "knowledge.review", f"{cid}: {decision}")
    return {"approved": entry is not None}


# ------------------------------------------------------------------ calls (19.5, 19.6, 19.8, 19.9, 19.10, 19.13)
def mask_number(n: str) -> str:
    d = re.sub(r"\D", "", str(n or ""))
    return ("•••• " + d[-4:]) if len(d) >= 4 else ""


def list_calls(p: Principal, *, since: datetime | None = None, until: datetime | None = None, outcome: str = "", handoff: str = "",
               tag: str = "", q: str = "", limit: int = 100) -> list[dict]:
    p.need("calls.read")
    rows = ob.load_records(p.tenant, since=since, until=until)
    if outcome:
        rows = [r for r in rows if r.get("outcome") == outcome]
    if handoff == "yes":
        rows = [r for r in rows if r.get("outcome") == "transferred"]
    elif handoff == "no":
        rows = [r for r in rows if r.get("outcome") != "transferred"]
    if tag:
        rows = [r for r in rows if tag in r.get("tags", [])]
    if q:
        needle = q.lower()
        rows = [r for r in rows if needle in (r.get("summary", "") + " " + " ".join(r.get("intents", [])) + " " + " ".join(r.get("tags", []))).lower()]
    flags = flag_map(p)
    return [{**r, "flag": flags.get(r["room"], {}).get("verdict", "")} for r in rows[::-1][:limit]]


def get_call(p: Principal, room: str) -> dict:
    p.need("calls.read")
    for r in ob.load_records(p.tenant):
        if r["room"] == room:
            f = flag_map(p).get(room)
            return {**r, "flag": f or {}, "timeline": _timeline(r), "transcript": None,
                    "transcript_note": "Transcripts are not stored unless the business sets retention.transcripts_days."}
    raise PortalError(404, "no such call")


def _timeline(r: dict) -> list[dict]:
    out = [{"step": "answered", "detail": r.get("profile", "")}]
    if r.get("open_reason"):
        out.append({"step": "after_hours", "detail": r["open_reason"]})
    if r.get("verification_required"):
        out.append({"step": "verified" if r.get("verified") else "not_verified", "detail": ""})
    for name, n in sorted((r.get("actions") or {}).items()):
        if n:
            out.append({"step": f"actions_{name}", "detail": str(n)})
    out.append({"step": "outcome", "detail": r.get("outcome", "")})
    return out


def missed_calls(p: Principal, since: datetime | None = None) -> list[dict]:
    """Calls that did not end well, each with the reason (feature 19.13)."""
    p.need("calls.read")
    bad = []
    for r in ob.load_records(p.tenant, since=since):
        reason = ("fallback ran" if r.get("fallback") else "transfer failed" if "transfer_failed" in r.get("tags", []) else
                  "caller got no answer" if r.get("outcome") == "no_response" else "no outcome recorded" if r.get("outcome") == "no_outcome" else
                  "knowledge gap" if "knowledge_gap" in r.get("tags", []) else "")
        if reason:
            bad.append({"room": r["room"], "ts": r["ts"], "outcome": r["outcome"], "reason": reason, "summary": r.get("summary", "")})
    return bad[::-1]


def flag_map(p: Principal) -> dict:
    rows = {}
    path = _dir() / "flags" / f"{_safe(p.tenant)}.jsonl"
    try:
        for line in path.read_text("utf-8").splitlines():
            r = json.loads(line)
            rows[r["room"]] = r
    except (FileNotFoundError, ValueError):
        pass
    return rows


def flag_call(p: Principal, room: str, verdict: str, note: str = "") -> dict:
    p.need("calls.flag")
    if verdict not in ("good", "wrong"):
        raise PortalError(400, "verdict is good or wrong")
    get_call(p, room)
    rec = {"room": room, "verdict": verdict, "note": security.mask_pii(note)[:500], "by": p.email, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    path = _dir() / "flags" / f"{_safe(p.tenant)}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
    audit(p, "calls.flag", f"{verdict}")
    return rec


def flagged_to_scenarios(p: Principal) -> str:
    """A flagged-wrong call becomes the skeleton of an eval scenario (feature 19.9): a person fills in the expected end state."""
    p.need("calls.flag")
    docs = []
    by_room = {r["room"]: r for r in ob.load_records(p.tenant)}
    for room, f in flag_map(p).items():
        if f["verdict"] != "wrong" or room not in by_room:
            continue
        r = by_room[room]
        docs.append(yaml.safe_dump({"id": f"F-{hashlib.sha1(room.encode()).hexdigest()[:6]}", "title": f"Flagged: {f['note'][:80] or r.get('summary', '')}",
                                    "tags": ["flagged", r.get("outcome", "")], "profile": r.get("profile", ""), "steps": [],
                                    "expect": {"TODO": "write what should have happened"}}, sort_keys=False))
    return "---\n".join(docs)


class _SafeWriter:
    def __init__(self, w) -> None:
        self.w = w

    def writerow(self, row) -> None:
        self.w.writerow([_cell(v) for v in row])


def _cell(v):
    """A spreadsheet runs a cell that starts with = + - or @ as a formula; call summaries come from callers, so defuse them."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def export_csv(p: Principal, kind: str, since: datetime | None = None) -> str:
    p.need("calls.export")
    buf = io.StringIO()
    w = _SafeWriter(csv.writer(buf))
    if kind == "calls":
        w.writerow(["time", "outcome", "duration_s", "provider", "summary", "tags", "after_hours", "transferred"])
        for r in ob.load_records(p.tenant, since=since):
            w.writerow([r["ts"], r["outcome"], r.get("duration_s", 0), r.get("provider", ""), r.get("summary", ""), " ".join(r.get("tags", [])),
                        r.get("open_reason", ""), r["outcome"] == "transferred"])
    elif kind == "messages":
        w.writerow(["time", "name", "callback", "status", "assignee", "message"])
        for m in list_messages(p, status=""):
            w.writerow([m["ts"], m.get("name", ""), m["callback_number"], m.get("status", ""), m.get("assignee", ""), m.get("message", "")])
    elif kind == "bookings":
        w.writerow(["start", "service", "resource", "name", "status", "source"])
        for b in list_bookings(p, include_past=True):
            w.writerow([b["start"], b.get("service", ""), b.get("resource", ""), b.get("name", ""), b.get("status", ""), b.get("source", "")])
    else:
        raise PortalError(400, "kind is calls, messages or bookings")
    audit(p, "export", kind)
    return buf.getvalue()


# ------------------------------------------------------------------ inbox (19.11, 19.12)
def _msg_rows(tenant: str) -> dict[str, dict]:
    path = messages._tenant_file(messages._dir("MESSAGES_DIR", "data/messages"), tenant)
    rows: dict[str, dict] = {}
    try:
        for line in path.read_text("utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                rows[r["id"]] = {**rows.get(r["id"], {}), **r}
    except FileNotFoundError:
        pass
    return rows


def list_messages(p: Principal, status: str = "") -> list[dict]:
    p.need("messages.read")
    out = []
    for m in _msg_rows(p.tenant).values():
        if status and m.get("status") != status:
            continue
        m = dict(m)
        if not p.can("numbers.see"):
            m["callback_number"] = mask_number(m.get("callback_number", ""))
        else:
            m["callback_number"] = m.get("callback_number", "")
        out.append(m)
    return sorted(out, key=lambda m: m["ts"], reverse=True)


def update_message(p: Principal, mid: str, *, status: str = "", assignee: str = "") -> dict:
    p.need("messages.write")
    cur = _msg_rows(p.tenant).get(mid)
    if cur is None:
        raise PortalError(404, "no such message")
    if status and status not in ("new", "in_progress", "done"):
        raise PortalError(400, "status is new, in_progress or done")
    upd = {"id": mid, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "updated_by": p.email}
    if status:
        upd["status"] = status
    if assignee:
        upd["assignee"] = assignee[:80]
    path = messages._tenant_file(messages._dir("MESSAGES_DIR", "data/messages"), p.tenant)
    if not messages._append(path, upd):
        raise PortalError(500, "could not save the change")
    audit(p, "messages.update", f"{mid}: {status or assignee}")
    return {**cur, **upd}


async def reply_to_message(p: Principal, mid: str, text: str, connectors) -> dict:
    """Reply by text to the number on the message (feature 19.11). Needs the SMS connector."""
    p.need("messages.write")
    m = _msg_rows(p.tenant).get(mid)
    if m is None or not m.get("callback_number"):
        raise PortalError(404, "no such message, or it has no number to reply to")
    if connectors is None or connectors.sms is None:
        raise PortalError(503, "text messaging is not set up for this business")
    await connectors.sms.send(m["callback_number"], text[:320], f"reply-{mid}-{hashlib.sha1(text.encode()).hexdigest()[:6]}")
    update_message(p, mid, status="in_progress")
    audit(p, "messages.reply", mid)
    return {"sent": True}


def alert_prefs(p: Principal) -> dict:
    u = Users().get(p.user) or {}
    return {"channels": ["email", "sms"], "events": ["urgent_call", "new_message", "failed_transfer", "safety"], **(u.get("prefs") or {})}


def set_alert_prefs(p: Principal, prefs: dict) -> dict:
    allowed = {"email": str, "sms": str, "events": list, "quiet_hours": str}
    clean = {k: v for k, v in prefs.items() if k in allowed and isinstance(v, allowed[k])}
    if "events" in clean:
        clean["events"] = [e for e in clean["events"] if e in ("urgent_call", "new_message", "failed_transfer", "safety", "weekly_report")]
    Users().update(p.user, prefs=clean)
    audit(p, "alerts.prefs")
    return clean


def current_alerts(p: Principal, since: datetime | None = None) -> list[dict]:
    p.need("analytics.read")
    since = since or datetime.now(timezone.utc) - timedelta(days=1)
    alerts = ob.evaluate_alerts(ob.load_records(p.tenant, since=since))
    new = [m for m in _msg_rows(p.tenant).values() if m.get("status", "new") == "new"]
    if new:
        alerts.append({"id": "new_messages", "level": "low", "text": f"{len(new)} message(s) waiting.", "count": len(new)})
    return alerts


async def deliver_alerts(tenant: str, connectors, *, since: datetime | None = None, sent_path: Path | None = None) -> int:
    """Send current alerts to each user who asked for that kind, once per alert per day. Email or text, per their preferences."""
    users = Users()
    sent_path = sent_path or _dir() / "alerts-sent.json"
    done = _read_json(sent_path, {})
    today = datetime.now(timezone.utc).date().isoformat()
    admin = Principal("system", "system", "owner", tenant, tenant)
    n = 0
    kinds = {"transfer_failures": "failed_transfer", "safety": "safety", "new_messages": "new_message", "latency": "urgent_call"}
    for a in current_alerts(admin, since):
        event = kinds.get(a["id"], "urgent_call")
        for u in users.for_tenant(tenant):
            prefs = u.get("prefs") or {}
            if event not in prefs.get("events", ["urgent_call", "new_message", "failed_transfer", "safety"]):
                continue
            key = f"{u['id']}|{a['id']}|{today}"
            if key in done:
                continue
            try:
                if prefs.get("sms") and connectors.sms is not None:
                    await connectors.sms.send(prefs["sms"], f"Voice assistant alert: {a['text']}", key)
                    n += 1
                elif (prefs.get("email") or u.get("email")) and connectors.email is not None:
                    await connectors.email.send(prefs.get("email") or u["email"], "Voice assistant alert", a["text"], key)
                    n += 1
                else:
                    continue
                done[key] = 1
            except Exception:
                continue
    _write_json(sent_path, done)
    return n


# ------------------------------------------------------------------ bookings (19.14, 19.15)
def list_bookings(p: Principal, include_past: bool = False) -> list[dict]:
    p.need("bookings.read")
    now = datetime.now(timezone.utc)
    rows = []
    for b in booking.bookings(p.tenant).values():
        if b.get("status") not in ("booked", None) and not include_past:
            continue
        try:
            when = datetime.fromisoformat(b["start"])
        except (KeyError, ValueError):
            continue
        if include_past or (when if when.tzinfo else when.replace(tzinfo=timezone.utc)) >= now - timedelta(hours=2):
            rows.append({k: v for k, v in b.items() if k not in ("caller",)})
    return sorted(rows, key=lambda b: b["start"])


async def cancel_booking(p: Principal, bid: str, connectors) -> dict:
    p.need("bookings.write")
    rec = booking.bookings(p.tenant).get(bid)
    if rec is None or rec.get("status") != "booked":
        raise PortalError(404, "no such booking")
    if connectors is not None and connectors.calendar is not None and rec.get("event"):
        await connectors.calendar.cancel(rec["event"])
    booking._write(p.tenant, "bookings", {"id": bid, "status": "cancelled", "cancelled_by": p.email,
                                          "cancelled_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    audit(p, "bookings.cancel", bid)
    return {"cancelled": bid}


async def move_booking(p: Principal, bid: str, new_start: str, connectors) -> dict:
    p.need("bookings.write")
    rec = booking.bookings(p.tenant).get(bid)
    if rec is None or rec.get("status") != "booked":
        raise PortalError(404, "no such booking")
    start = datetime.fromisoformat(new_start)
    length = datetime.fromisoformat(rec["end"]) - datetime.fromisoformat(rec["start"])
    if connectors is not None and connectors.calendar is not None and rec.get("event"):
        await connectors.calendar.move(rec["event"], start, start + length)
    booking._write(p.tenant, "bookings", {"id": bid, "start": start.isoformat(), "end": (start + length).isoformat(), "status": "booked", "moved_by": p.email})
    audit(p, "bookings.move", bid)
    return {"moved": bid, "start": start.isoformat()}


def list_waitlist(p: Principal) -> list[dict]:
    p.need("bookings.read")
    rows = [w for w in booking.waitlist(p.tenant).values()]
    for w in rows:
        w["phone"] = w.get("phone", "") if p.can("numbers.see") else mask_number(w.get("phone", ""))
        w.pop("caller", None)
    return sorted(rows, key=lambda w: w.get("ts", ""))


async def notify_waitlist(p: Principal, wid: str, text: str, connectors) -> dict:
    p.need("bookings.write")
    w = booking.waitlist(p.tenant).get(wid)
    if w is None or not w.get("phone"):
        raise PortalError(404, "no such entry")
    if connectors is None or connectors.sms is None:
        raise PortalError(503, "text messaging is not set up")
    await connectors.sms.send(w["phone"], text[:320], f"wlm-{wid}-{hashlib.sha1(text.encode()).hexdigest()[:6]}")
    booking._write(p.tenant, "waitlist", {"id": wid, "status": "notified"})
    audit(p, "waitlist.notify", wid)
    return {"notified": wid}


# ------------------------------------------------------------------ analytics (19.23 to 19.26)
def _since(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def overview(p: Principal, days: int = 7) -> dict:
    p.need("analytics.read")
    recs = ob.load_records(p.tenant, since=_since(days))
    a = ob.aggregate(recs)
    a["period_days"] = days
    a["daily"] = _daily(recs)
    a["bookings"] = sum(1 for r in recs if r.get("outcome") == "booked")
    a["handoffs"] = sum(1 for r in recs if r.get("outcome") == "transferred")
    return a


def _daily(recs: list[dict]) -> list[dict]:
    by: dict[str, dict] = {}
    for r in recs:
        d = r["ts"][:10]
        by.setdefault(d, {"date": d, "calls": 0, "minutes": 0.0})
        by[d]["calls"] += 1
        by[d]["minutes"] = round(by[d]["minutes"] + r.get("duration_s", 0) / 60, 1)
    return [by[k] for k in sorted(by)]


def value_settings(p: Principal) -> dict:
    return _read_json(_dir() / "settings" / f"{_safe(p.tenant)}.json", {}).get("value", {"per_booking": 0, "per_lead": 0, "per_message": 0})


def set_value_settings(p: Principal, per_booking: float, per_lead: float, per_message: float) -> dict:
    p.need("config.edit")
    path = _dir() / "settings" / f"{_safe(p.tenant)}.json"
    s = _read_json(path, {})
    s["value"] = {"per_booking": max(0.0, float(per_booking)), "per_lead": max(0.0, float(per_lead)), "per_message": max(0.0, float(per_message))}
    _write_json(path, s)
    audit(p, "settings.value")
    return s["value"]


def value_view(p: Principal, days: int = 30) -> dict:
    p.need("analytics.read")
    recs = ob.load_records(p.tenant, since=_since(days))
    v = value_settings(p)
    bookings = sum(1 for r in recs if r.get("outcome") in ("booked",))
    leads = sum(1 for r in recs if r.get("outcome") == "form_submitted")
    msgs = sum(1 for r in recs if r.get("outcome") == "message_taken")
    revenue = round(bookings * v["per_booking"] + leads * v["per_lead"] + msgs * v["per_message"], 2)
    cost = round(sum(r.get("cost", 0) for r in recs), 2)
    return {"period_days": days, "bookings": bookings, "leads": leads, "messages": msgs, "estimated_value": revenue, "model_cost": cost,
            "cost_per_booking": round(cost / bookings, 2) if bookings else None, "cost_per_call": round(cost / len(recs), 4) if recs else None,
            "definition": "Estimated value = bookings, forms and messages the assistant completed, each times the value the business entered in settings. "
                          "It is an estimate, not revenue, and does not include telephony or platform fees."}


def quality_view(p: Principal, days: int = 14) -> dict:
    p.need("analytics.read")
    recs = ob.load_records(p.tenant, since=_since(days))
    flags = flag_map(p)
    queue = [{"room": r["room"], "ts": r["ts"], "summary": r.get("summary", ""), "tags": r.get("tags", []), "outcome": r["outcome"]}
             for r in ob.sample_for_review(recs) if r["room"] not in flags]
    return {"tags": ob.aggregate(recs).get("tags", {}) if recs else {}, "review_queue": queue[::-1][:50],
            "frustrated": sum(1 for r in recs if "frustrated_caller" in r.get("tags", [])), "flagged": len(flags),
            "definition": "Tags come from the call itself (silence, repeated confusion, anger words, guardrail hits). The review queue holds every tagged call plus a 5% sample."}


def weekly_report(p: Principal, days: int = 7) -> dict:
    p.need("analytics.read")
    o = overview(p, days)
    prof = _tenant_profile(p.tenant)
    text = [f"{prof.name}: the last {days} days", f"- {o.get('calls', 0)} calls, {o.get('minutes', 0)} minutes",
            f"- {o.get('bookings', 0)} bookings, {o.get('handoffs', 0)} handed to a person"]
    if o.get("calls"):
        text.append(f"- {o['containment']:.0%} finished without a person; average reply time {o['avg_latency_s']}s")
        if o.get("tags"):
            text.append("- most common tags: " + ", ".join(f"{k} ({v})" for k, v in list(o["tags"].items())[:3]))
    text.append("What the numbers mean: " + ob.DEFINITIONS["containment"])
    return {"subject": f"Your weekly voice assistant report", "body": "\n".join(text)}


async def send_weekly_reports(connectors, tenants: list[str]) -> int:
    n = 0
    for t in tenants:
        admin = Principal("system", "system", "owner", t, t)
        rep = weekly_report(admin)
        for u in Users().for_tenant(t):
            if "weekly_report" in (u.get("prefs") or {}).get("events", []) and connectors.email is not None:
                await connectors.email.send(u["email"], rep["subject"], rep["body"], f"weekly-{t}-{u['id']}-{datetime.now(timezone.utc).date()}")
                n += 1
    return n


# ------------------------------------------------------------------ integrations, numbers, onboarding (19.27, 19.28, 10.5)
def integrations(p: Principal) -> list[dict]:
    p.need("integrations.read")
    prof = _tenant_profile(p.tenant)
    out = []
    for kind, spec in prof.connectors.items():
        which = spec.get("kind", "fake")
        env_names = [v for k, v in spec.items() if k.endswith("_env")]
        missing = [e for e in env_names if not os.getenv(e)]
        status = "sandbox" if which == "fake" else "missing_settings" if missing else "configured"
        out.append({"kind": kind, "provider": which, "status": status, "missing": missing,
                    "note": "Test data only: nothing real is read or written." if which == "fake" else ""})
    return out


def _tenant_profile(tenant: str):
    for prof in bp.registry().by_id.values():
        if prof.tenant_id == tenant:
            return prof
    raise PortalError(404, "no profile for this tenant")


def numbers_status(p: Principal) -> dict:
    p.need("integrations.read")
    prof = _tenant_profile(p.tenant)
    rows = []
    for n in prof.numbers:
        matched = bp.registry().resolve(n)
        rows.append({"number": n if p.can("numbers.see") else mask_number(n), "routes_here": matched[0].id == prof.id and matched[1]})
    targets = [{"team": k, "label": t.label, "number_set": bool(t.resolved_number()), "open_now": prof.target_open(k)} for k, t in prof.transfer_targets.items()]
    return {"numbers": rows, "teams": targets,
            "test_call": "Call the number from a phone, or open the browser test page (test_client.html) with a token from src/generate_token.py. "
                         "Check each team in the list answers; a team with number_set false cannot be reached."}


def onboarding(p: Principal) -> dict:
    """The go-live checklist (feature 10.5), computed from the real state."""
    p.need("config.read")
    prof = _tenant_profile(p.tenant)
    ints = {i["kind"]: i for i in integrations(p)} if p.can("integrations.read") else {}
    steps = [
        ("profile_valid", "Profile loads and validates", True),
        ("number_assigned", "A phone number is assigned", bool(prof.numbers)),
        ("teams_reachable", "Every team has a real number set", all(t.resolved_number() for t in prof.transfer_targets.values()) if prof.transfer_targets else False),
        ("hours_set", "Opening hours are set", prof.hours is not None),
        ("knowledge_added", "At least three FAQ answers", len(prof.faqs) >= 3),
        ("connectors_live", "Calendar and other connectors are connected (not test data)", all(i["status"] == "configured" for i in ints.values()) if ints else True),
        ("disclosure", "AI and recording lines are written", bool(prof.disclosure.ai_line)),
        ("test_call", "A test call was made", bool(_read_json(_dir() / "settings" / f"{_safe(p.tenant)}.json", {}).get("test_call_done"))),
        ("rollout", "Rollout is at 100 percent", prof.shadow.percent == 100 and not prof.shadow.log_only),
    ]
    done = sum(1 for _, _, ok in steps if ok)
    return {"steps": [{"id": a, "text": b, "done": c} for a, b, c in steps], "ready": done == len(steps), "done": done, "total": len(steps)}


def mark_test_call(p: Principal) -> None:
    p.need("config.edit")
    path = _dir() / "settings" / f"{_safe(p.tenant)}.json"
    s = _read_json(path, {})
    s["test_call_done"] = True
    _write_json(path, s)
    audit(p, "onboarding.test_call")


def import_csv(p: Principal, kind: str, text: str) -> int:
    """Bring in services or FAQs from a spreadsheet (feature 10.5). Columns: services: id,name,duration_min,price; faqs: id,question,answer."""
    p.need("config.edit")
    rows = list(csv.DictReader(io.StringIO(text)))
    if kind == "services":
        items = [{"id": r["id"].strip(), "name": r["name"].strip(), "duration_min": int(r.get("duration_min") or 0), "price": r.get("price", "").strip()} for r in rows]
        set_section(p, "services", items)
    elif kind == "faqs":
        items = [{"id": r["id"].strip(), "question": r["question"].strip(), "answer": r["answer"].strip()} for r in rows]
        set_section(p, "faqs", items)
    else:
        raise PortalError(400, "kind is services or faqs")
    return len(items)


# ------------------------------------------------------------------ data controls (19.30)
def retention_settings(p: Principal) -> dict:
    p.need("config.read")
    return draft(p).get("retention", bp.Retention().model_dump())


def set_retention(p: Principal, values: dict) -> dict:
    p.need("retention.edit")
    cur = {**bp.Retention().model_dump(), **draft(p).get("retention", {})}
    cur.update({k: int(v) for k, v in values.items() if k in cur})
    _force_section(p, "retention", cur)
    return cur


def _force_section(p: Principal, key: str, value) -> None:
    d = draft(p)
    d[key] = value
    bp.BusinessProfile.model_validate(d)
    _save_draft(p, d)
    audit(p, "config.draft", key)


def export_caller_data(p: Principal, number: str) -> dict:
    p.need("data.export")
    return retention.export_caller(p.tenant, number, actor=p.email)


def erase_caller_data(p: Principal, number: str) -> dict:
    p.need("data.erase")
    return retention.erase_caller(p.tenant, number, actor=p.email)


# ------------------------------------------------------------------ billing and usage (19.29, 10.6)
PLANS = {"starter": {"base": 99.0, "included_minutes": 300, "per_extra_minute": 0.25},
         "growth": {"base": 299.0, "included_minutes": 1500, "per_extra_minute": 0.18},
         "scale": {"base": 899.0, "included_minutes": 6000, "per_extra_minute": 0.12}}  # example figures: set your own


def tenant_plan(tenant: str) -> str:
    return _read_json(_dir() / "settings" / f"{_safe(tenant)}.json", {}).get("plan", "starter")


def set_plan(p: Principal, tenant: str, plan: str) -> str:
    p.need("agency.manage")
    if plan not in PLANS:
        raise PortalError(400, f"plan is one of {sorted(PLANS)}")
    path = _dir() / "settings" / f"{_safe(tenant)}.json"
    s = _read_json(path, {})
    s["plan"] = plan
    _write_json(path, s)
    security.audit_access(p.email, "billing.set_plan", tenant, detail=plan)
    return plan


def usage(p: Principal, month: str = "") -> dict:
    """Minutes and calls for a month (YYYY-MM), metered from the call records (feature 10.6)."""
    p.need("billing.read")
    month = month or datetime.now(timezone.utc).strftime("%Y-%m")
    recs = [r for r in ob.load_records(p.tenant) if r["ts"].startswith(month)]
    minutes = round(sum(r.get("duration_s", 0) for r in recs) / 60, 1)
    return {"month": month, "calls": len(recs), "minutes": minutes, "model_cost_estimate": round(sum(r.get("cost", 0) for r in recs), 2),
            "definition": "Minutes are the call durations the assistant recorded, rounded to 0.1. Model cost is an estimate (see observability.PRICES)."}


def invoice(p: Principal, month: str = "") -> dict:
    p.need("billing.read")
    u = usage(p, month)
    plan = PLANS[tenant_plan(p.tenant)]
    extra = max(0.0, u["minutes"] - plan["included_minutes"])
    lines = [{"item": f"{tenant_plan(p.tenant)} plan", "amount": plan["base"]}]
    if extra:
        lines.append({"item": f"{extra:.1f} extra minutes at ${plan['per_extra_minute']}", "amount": round(extra * plan["per_extra_minute"], 2)})
    return {"month": u["month"], "lines": lines, "total": round(sum(l["amount"] for l in lines), 2),
            "note": "Computed from usage. No payment is collected here: connect a billing provider to charge it."}


# ------------------------------------------------------------------ agency (19.3, 19.32, 19.33, 19.34)
def agency_overview(p: Principal, days: int = 7) -> list[dict]:
    p.need("agency.read")
    out = []
    evals = _read_json(_dir() / "eval_status.json", {})
    for prof in sorted(bp.registry().by_id.values(), key=lambda x: x.tenant_id):
        recs = ob.load_records(prof.tenant_id, since=_since(days))
        alerts = ob.evaluate_alerts(recs)
        out.append({"tenant": prof.tenant_id, "name": prof.name, "calls": len(recs), "minutes": round(sum(r.get("duration_s", 0) for r in recs) / 60, 1),
                    "alerts": [a["id"] for a in alerts], "failures": len([r for r in recs if r.get("fallback") or "transfer_failed" in r.get("tags", [])]),
                    "plan": tenant_plan(prof.tenant_id), "eval": evals.get(prof.tenant_id, {"passed": None, "total": None}),
                    "health": "attention" if alerts else "ok"})
    return out


def record_eval_status(tenant: str, passed: int, total: int) -> None:
    path = _dir() / "eval_status.json"
    s = _read_json(path, {})
    s[tenant] = {"passed": passed, "total": total, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _write_json(path, s)


def templates(p: Principal) -> list[dict]:
    p.need("templates.clone")
    out = []
    for path in sorted((ROOT / "profiles" / "packs").glob("*.yaml")):
        d = yaml.safe_load(path.read_text("utf-8"))
        out.append({"pack": path.stem, "industry": d.get("industry"), "name": d.get("name"), "intakes": len(d.get("intakes", [])),
                    "booking": bool(d.get("booking", {}).get("enabled"))})
    return out


def clone_template(p: Principal, pack: str, new_id: str, name: str, number: str = "", tz: str = "") -> dict:
    p.need("templates.clone")
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import new_client

    try:
        dest, envs = new_client.make(pack, new_id, name, number, tz, out_dir=bp.profiles_dir())
    except SystemExit as exc:
        raise PortalError(400, str(exc)) from exc
    bp.reset_registry()
    security.audit_access(p.email, "templates.clone", new_id, detail=pack)
    return {"profile": dest.name, "set_env": envs}


def branding(tenant: str) -> dict:
    s = _read_json(_dir() / "settings" / f"{_safe(tenant)}.json", {})
    return {"product_name": "Voice Assistant", "primary_color": "#1f5eff", "logo_url": "", "domain": "", "support_email": "", **s.get("branding", {})}


def set_branding(p: Principal, tenant: str, values: dict) -> dict:
    p.need("agency.manage")
    clean = {}
    if "primary_color" in values:
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(values["primary_color"])):
            raise PortalError(400, "color must look like #1f5eff")
        clean["primary_color"] = values["primary_color"]
    if "logo_url" in values:
        if values["logo_url"] and not str(values["logo_url"]).startswith("https://"):
            raise PortalError(400, "the logo must be an https address")
        clean["logo_url"] = values["logo_url"]
    if "domain" in values:
        if values["domain"] and not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,60}\.[a-z]{2,}", str(values["domain"]).lower()):
            raise PortalError(400, "that is not a domain name")
        clean["domain"] = str(values["domain"]).lower()
    for k in ("product_name", "support_email"):
        if k in values:
            clean[k] = str(values[k])[:80]
    path = _dir() / "settings" / f"{_safe(tenant)}.json"
    s = _read_json(path, {})
    s["branding"] = {**s.get("branding", {}), **clean}
    _write_json(path, s)
    security.audit_access(p.email, "branding.set", tenant, detail=",".join(clean))
    return branding(tenant)


def branding_for_host(host: str) -> dict | None:
    """The white-label settings for a custom domain (feature 19.34), or None."""
    host = host.split(":")[0].lower()
    base = _dir() / "settings"
    for f in base.glob("*.json") if base.exists() else []:
        b = _read_json(f, {}).get("branding", {})
        if b.get("domain") == host:
            return {"tenant": f.stem, **branding(f.stem)}
    return None


# ------------------------------------------------------------------ live calls (19.7)
async def live_calls(p: Principal, lkapi) -> list[dict]:
    """Rooms in progress for this tenant. Listening in and taking over need a live LiveKit setup and are not built."""
    p.need("calls.read")
    res = await lkapi.room.list_rooms(None)
    prof = _tenant_profile(p.tenant)
    return [{"room": r.name, "participants": r.num_participants, "started": r.creation_time} for r in res.rooms
            if r.name.startswith(("call-", f"{prof.id}-", "out-"))]
