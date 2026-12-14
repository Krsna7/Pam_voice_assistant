"""Security helpers that code enforces, never the prompt (Phase 4 and 9).

* 3.11  `check_url`: a webhook may only call a public http(s) address (no loopback, private, link-local, metadata).
* 3.12  `sign` / `verify_signature`: HMAC-SHA256 over timestamp + body, with a replay window. Used for our outbound
        webhooks and for inbound carrier or portal callbacks.
* 3.8   `mask_pii`: card numbers (Luhn checked), long digit runs, emails. Applied before anything is logged or stored.
* 3.9, 17.14  `RateLimiter`, `SpamFilter`: per-caller limits and a blocklist; robocall phrases in the first turns.
* 3.15  `TokenVault`: Fernet-encrypted client tokens at rest, plus a signed, expiring OAuth `state`.
* 6.5   `audit_access`: who read what, as JSON lines (never the data itself).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import time
import urllib.parse
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------- 3.11 SSRF guard
class UnsafeUrl(ValueError):
    pass


def _blocked_ip(ip: ipaddress._BaseAddress) -> bool:
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved
            or ip.is_unspecified or getattr(ip, "is_site_local", False))


def check_url(url: str, *, resolver=None, allow_hosts: tuple[str, ...] = (), allow_http: bool = False) -> str:
    """Return the url if it is safe to call, else raise UnsafeUrl.

    `allow_hosts` are exact host names a deployment trusts (for example an internal CRM). `resolver(host)` returns IP
    strings; the default is DNS. Every resolved address must be public, which also stops a name that points inward."""
    parts = urllib.parse.urlsplit(str(url or ""))
    if parts.scheme not in ("https", "http") or (parts.scheme == "http" and not allow_http):
        raise UnsafeUrl("only https addresses are allowed")
    if parts.username or parts.password:
        raise UnsafeUrl("credentials in the address are not allowed")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise UnsafeUrl("no host")
    if host in {h.lower() for h in allow_hosts}:
        return url
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")):
        raise UnsafeUrl("internal host name")
    try:
        ips = [host] if _is_ip(host) else list((resolver or _dns)(host))
    except OSError as exc:
        raise UnsafeUrl("host does not resolve") from exc
    if not ips:
        raise UnsafeUrl("host does not resolve")
    for ip in ips:
        if _blocked_ip(ipaddress.ip_address(ip.split("%")[0])):
            raise UnsafeUrl("address is not public")
    return url


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


def _dns(host: str) -> list[str]:
    return sorted({info[4][0] for info in socket.getaddrinfo(host, None)})


# ---------------------------------------------------------------- 3.12 signatures
SIGNATURE_WINDOW_S = 300


def sign(secret: str, body: bytes | str, timestamp: int | None = None) -> tuple[str, str]:
    """(timestamp, signature) for a request body. Header values: X-Timestamp and X-Signature (`v1=<hex>`)."""
    ts = str(int(time.time()) if timestamp is None else int(timestamp))
    raw = body.encode() if isinstance(body, str) else body
    digest = hmac.new(secret.encode(), ts.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return ts, f"v1={digest}"


def verify_signature(secret: str, body: bytes | str, timestamp: str, signature: str, *, now: float | None = None,
                     window_s: int = SIGNATURE_WINDOW_S) -> bool:
    """True only for a correct signature on a fresh timestamp. Constant-time compare; an empty secret never passes."""
    if not secret or not timestamp or not signature:
        return False
    try:
        age = abs((time.time() if now is None else now) - int(timestamp))
    except ValueError:
        return False
    if age > window_s:
        return False
    expected = sign(secret, body, int(timestamp))[1]
    return hmac.compare_digest(expected, signature)


# ---------------------------------------------------------------- 3.8 masking
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_LONG = re.compile(r"(?<!\d)(?:\d[\s\-.]?){5,}(?!\d)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")


def luhn_ok(digits: str) -> bool:
    nums = [int(c) for c in digits if c.isdigit()]
    if not 13 <= len(nums) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(nums)):
        if i % 2:
            d *= 2
            d -= 9 if d > 9 else 0
        total += d
    return total % 10 == 0


def has_card_number(text: str) -> bool:
    return any(luhn_ok(m.group()) for m in _CARD.finditer(str(text or "")))


def mask_pii(text: str) -> str:
    """Mask card numbers, SSNs, other long digit runs and emails. Safe to apply twice."""
    out = str(text or "")
    out = _CARD.sub(lambda m: "[card]" if luhn_ok(m.group()) else m.group(), out)
    out = _SSN.sub("[id]", out)
    out = _EMAIL.sub("[email]", out)
    return _LONG.sub("[number]", out)


def caller_key(number: str, salt: str = "") -> str:
    """A stable, non-reversible key for a phone number (used for memory, limits and rate limits)."""
    salt = salt or os.getenv("CALLER_KEY_SALT", "voice-agent")
    return hashlib.sha256(f"{salt}:{re.sub(r'[^0-9+]', '', str(number or ''))}".encode()).hexdigest()[:20]


# ---------------------------------------------------------------- 3.9, 17.14 rate limit and spam
class RateLimiter:
    """At most `limit` events per `window_s` for a key. In memory: one worker; a shared store comes with scale (9.5)."""

    def __init__(self, limit: int, window_s: float, clock=time.monotonic) -> None:
        self.limit, self.window_s, self.clock = limit, window_s, clock
        self._hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        if self.limit <= 0:
            return True
        now, hits = self.clock(), self._hits[key]
        while hits and now - hits[0] > self.window_s:
            hits.popleft()
        if len(hits) >= self.limit:
            return False
        hits.append(now)
        return True


_ROBO = re.compile(
    r"\b(?:this is not a sales call|extended (?:car )?warranty|press (?:one|1|two|2) to|your (?:social security|ssn) (?:number )?(?:has been|is) "
    r"(?:suspended|compromised)|final notice|you have been selected|this call is being recorded for quality and you (?:have|may) won|"
    r"to be removed from (?:our|this) list)\b"
)


class SpamFilter:
    """Blocklist plus robocall phrases. `blocked` numbers and prefixes come from the profile and the environment."""

    def __init__(self, numbers=(), prefixes=(), max_calls: int = 0, window_s: float = 3600, clock=time.monotonic) -> None:
        self.numbers = {_digits(n) for n in numbers if n}
        self.prefixes = tuple(_digits(p) for p in prefixes if p)
        self.limiter = RateLimiter(max_calls, window_s, clock)

    def blocked(self, number: str) -> str:
        """'' if fine, else why: blocklist | prefix | too_many_calls."""
        d = _digits(number)
        if not d:
            return ""
        if d in self.numbers:
            return "blocklist"
        if any(d.startswith(p) for p in self.prefixes):
            return "prefix"
        if not self.limiter.allow(caller_key(d)):
            return "too_many_calls"
        return ""

    @staticmethod
    def robocall_phrase(text: str) -> bool:
        return bool(_ROBO.search(re.sub(r"[^a-z0-9' ]", " ", str(text or "").lower())))


def _digits(number: str) -> str:
    return re.sub(r"\D", "", str(number or ""))


# ---------------------------------------------------------------- 3.15 token vault, signed state
class VaultError(Exception):
    pass


class TokenVault:
    """Client OAuth tokens, encrypted at rest with Fernet (AES-128-CBC with an HMAC). The key is `TOKEN_VAULT_KEY`
    (urlsafe base64, 32 bytes) and never lives in the repo. Rotation: `rotate(new_key)` re-encrypts every entry."""

    def __init__(self, path: Path | str | None = None, key: str | None = None) -> None:
        from cryptography.fernet import Fernet

        raw = key if key is not None else os.getenv("TOKEN_VAULT_KEY", "")
        if not raw:
            raise VaultError("TOKEN_VAULT_KEY is not set")
        self._fernet_cls = Fernet
        try:
            self._f = Fernet(raw.encode() if isinstance(raw, str) else raw)
        except ValueError as exc:
            raise VaultError("TOKEN_VAULT_KEY is not a valid key") from exc
        self.path = Path(path or os.getenv("TOKEN_VAULT_FILE") or ROOT / "data" / "vault.json")

    @staticmethod
    def new_key() -> str:
        from cryptography.fernet import Fernet

        return Fernet.generate_key().decode()

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text("utf-8"))
        except FileNotFoundError:
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), "utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def put(self, tenant: str, name: str, value: dict) -> None:
        data = self._read()
        data[f"{tenant}/{name}"] = self._f.encrypt(json.dumps(value).encode()).decode()
        self._write(data)

    def get(self, tenant: str, name: str) -> dict | None:
        token = self._read().get(f"{tenant}/{name}")
        if token is None:
            return None
        try:
            return json.loads(self._f.decrypt(token.encode()))
        except Exception as exc:  # wrong key or tampered file
            raise VaultError("could not decrypt this entry") from exc

    def delete(self, tenant: str, name: str) -> bool:
        data = self._read()
        found = data.pop(f"{tenant}/{name}", None) is not None
        self._write(data)
        return found

    def rotate(self, new_key: str) -> int:
        """Re-encrypt every entry under `new_key`; returns how many. The caller then swaps TOKEN_VAULT_KEY."""
        new = self._fernet_cls(new_key.encode())
        data = self._read()
        out = {k: new.encrypt(self._f.decrypt(v.encode())).decode() for k, v in data.items()}
        self._write(out)
        self._f = new
        return len(out)


def oauth_state(secret: str, tenant: str, *, ttl_s: int = 600, now: float | None = None) -> str:
    """A signed, expiring `state` value for an OAuth redirect, so a callback cannot be forged or replayed late."""
    payload = base64.urlsafe_b64encode(json.dumps({"t": tenant, "e": int((now or time.time()) + ttl_s),
                                                   "n": os.urandom(6).hex()}).encode()).decode().rstrip("=")
    mac = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{payload}.{mac}"


def check_oauth_state(secret: str, state: str, *, now: float | None = None) -> str:
    """The tenant id inside a valid state, or '' if it is forged or expired."""
    try:
        payload, mac = state.rsplit(".", 1)
        good = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()[:32]
        if not secret or not hmac.compare_digest(mac, good):
            return ""
        body = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return body["t"] if body["e"] >= (now or time.time()) else ""
    except Exception:
        return ""


# ---------------------------------------------------------------- 6.5 access audit
def audit_access(actor: str, resource: str, tenant: str, *, detail: str = "", directory: Path | str | None = None) -> bool:
    """Log that `actor` read or changed `resource` (a name, never the data). Best effort, returns False on failure."""
    from datetime import datetime, timezone

    base = Path(directory or os.getenv("AUDIT_DIR") or ROOT / "data" / "audit")
    safe = re.sub(r"[^a-z0-9_-]", "_", (tenant or "default").lower())
    record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "actor": actor, "resource": resource,
              "tenant": tenant, "detail": detail[:200]}
    try:
        base.mkdir(parents=True, exist_ok=True)
        with open(base / f"access-{safe}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
        return True
    except OSError:
        return False
