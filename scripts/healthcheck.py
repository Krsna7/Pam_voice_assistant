#!/usr/bin/env python3
"""Is this deployment ready to take calls? Exit 0 when yes, 1 when something blocks calls, 2 when only warnings.

Checks (names only; never prints a key or a number): every profile loads, the model provider's key is set, the LiveKit settings
exist, the data folders can be written, each team a profile transfers to has a number, the vault key is valid when connectors
need one, and (with --live) that the LiveKit server answers. Use it as the container health check and before each deploy.

    python scripts/healthcheck.py [--json] [--live]
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

PROVIDER_KEYS = {"openai": ["OPENAI_API_KEY"], "gemini": ["GOOGLE_API_KEY"], "nova_sonic": ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"],
                 "grok": ["XAI_API_KEY"]}


def checks(live: bool = False) -> list[dict]:
    out: list[dict] = []

    def add(name: str, ok: bool, level: str, detail: str = "") -> None:
        out.append({"check": name, "ok": ok, "level": level, "detail": detail})

    import business_profile as bp

    bp.reset_registry()
    try:
        reg = bp.registry()
        add("profiles_load", True, "block", f"{len(reg.by_id)} profile(s)")
    except Exception as exc:
        add("profiles_load", False, "block", str(exc)[:200])
        return out
    try:
        reg.default()
        add("default_profile", True, "block")
    except Exception as exc:
        add("default_profile", False, "block", str(exc)[:160])
    for pid, prof in sorted(reg.by_id.items()):
        missing = [k for k, t in prof.transfer_targets.items() if not t.resolved_number()]
        add(f"transfer_numbers:{pid}", not missing, "block" if prof.numbers else "warn", ("no number set for: " + ", ".join(missing)) if missing else "")
        env_names = [v for spec in prof.connectors.values() for k, v in spec.items() if k.endswith("_env")]
        gone = [e for e in env_names if not os.getenv(e)]
        add(f"connector_settings:{pid}", not gone, "warn", ("not set: " + ", ".join(sorted(set(gone)))) if gone else "")
    provider = os.getenv("MODEL_PROVIDER", "openai")
    keys = PROVIDER_KEYS.get(provider)
    if keys is None:
        add("model_provider", False, "block", f"MODEL_PROVIDER={provider!r} is not one of {sorted(PROVIDER_KEYS)}")
    else:
        miss = [k for k in keys if not os.getenv(k)]
        add("model_provider_key", not miss, "block", ("not set: " + ", ".join(miss)) if miss else provider)
    fb = os.getenv("FALLBACK_PROVIDER", "")
    if fb and fb in PROVIDER_KEYS:
        miss = [k for k in PROVIDER_KEYS[fb] if not os.getenv(k)]
        add("fallback_provider_key", not miss, "warn", ("not set: " + ", ".join(miss)) if miss else fb)
    miss = [k for k in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET") if not os.getenv(k)]
    add("livekit_settings", not miss, "block", ("not set: " + ", ".join(miss)) if miss else "")
    for env, default in (("MESSAGES_DIR", "data/messages"), ("CALLS_DIR", "data/calls"), ("AUDIT_DIR", "data/audit"), ("BOOKINGS_DIR", "data/bookings"),
                         ("PORTAL_DIR", "data/portal")):
        d = Path(os.getenv(env) or ROOT / default)
        try:
            d.mkdir(parents=True, exist_ok=True)
            probe = d / ".healthcheck"
            probe.write_text("ok")
            probe.unlink()
            add(f"writable:{env}", True, "block")
        except OSError as exc:
            add(f"writable:{env}", False, "block", type(exc).__name__)
    if any(prof.connectors for prof in reg.by_id.values()) and os.getenv("TOKEN_VAULT_KEY"):
        try:
            import security

            security.TokenVault()
            add("vault_key", True, "warn")
        except Exception as exc:
            add("vault_key", False, "warn", type(exc).__name__)
    if not os.getenv("CALLER_KEY_SALT"):
        add("caller_key_salt", False, "warn", "set once per deployment so caller memory and limits use your own salt")
    if live and os.getenv("LIVEKIT_URL"):
        from urllib.parse import urlparse

        u = urlparse(os.environ["LIVEKIT_URL"])
        try:
            with socket.create_connection((u.hostname, u.port or (443 if u.scheme in ("wss", "https") else 80)), timeout=3):
                add("livekit_reachable", True, "block")
        except OSError as exc:
            add("livekit_reachable", False, "block", type(exc).__name__)
    return out


def verdict(results: list[dict]) -> int:
    if any(not r["ok"] and r["level"] == "block" for r in results):
        return 1
    return 2 if any(not r["ok"] for r in results) else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--live", action="store_true", help="also open a connection to LIVEKIT_URL")
    a = ap.parse_args()
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT / ".env")
    except ImportError:
        pass
    res = checks(a.live)
    code = verdict(res)
    if a.json:
        print(json.dumps({"status": ["ready", "blocked", "warnings"][code], "checks": res}, indent=1))
    else:
        for r in res:
            print(("ok    " if r["ok"] else "FAIL  " if r["level"] == "block" else "warn  ") + r["check"] + (f"  {r['detail']}" if r["detail"] else ""))
        print({0: "READY", 1: "BLOCKED: do not send calls here", 2: "READY with warnings"}[code])
    return code


if __name__ == "__main__":
    sys.exit(main())
