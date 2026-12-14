"""One small JSON-over-HTTP helper for every connector: a timeout, the SSRF guard, no secrets in errors."""
from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.parse
import urllib.request

import security


class ConnectorError(Exception):
    """A connector call failed. The text is safe to log: it never carries a token or caller data."""


def request_json(method: str, url: str, *, headers: dict | None = None, body: dict | bytes | None = None,
                 timeout: float = 6.0, allow_hosts: tuple[str, ...] = (), allow_http: bool = False,
                 resolver=None, form: bool = False) -> tuple[int, dict]:
    try:
        security.check_url(url, allow_hosts=allow_hosts, allow_http=allow_http, resolver=resolver)
    except security.UnsafeUrl as exc:
        raise ConnectorError(f"blocked address: {exc}") from exc
    data = None
    hdrs = {"Accept": "application/json", **(headers or {})}
    if isinstance(body, bytes):
        data = body
    elif body is not None and form:
        data = urllib.parse.urlencode(body).encode()
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (url checked above)
            raw = resp.read(1_000_000)
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read(100_000)
        try:
            return exc.code, json.loads(raw) if raw else {}
        except ValueError:
            return exc.code, {}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise ConnectorError(type(exc).__name__) from exc


async def arequest_json(*args, transport=None, **kwargs) -> tuple[int, dict]:
    """Run the blocking call off the event loop. `transport` replaces it in tests."""
    return await asyncio.to_thread(transport or request_json, *args, **kwargs)
