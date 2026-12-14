"""Local stores for messages the assistant takes and for handoff records (features 1.18, 1.16, 14.1).

Both are JSON-lines files under `data/` (git-ignored). A message is written, flushed and synced to disk
BEFORE the assistant tells the caller it is saved; a failed write returns None and the caller hears the
failure line instead. Caller words and numbers are stored here, never logged.
"""
from __future__ import annotations

import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger("phone-assistant")

ROOT = Path(__file__).resolve().parent.parent
MAX_NAME, MAX_MESSAGE, MAX_SUMMARY = 80, 1000, 240

# why a call was handed to a person; the model picks one, anything else is stored as "other"
HANDOFF_REASONS = ("requested", "not_verified", "failed_twice", "frustrated", "sensitive", "no_answer", "other")


def _dir(env: str, default: str) -> Path:
    return Path(os.getenv(env) or ROOT / default)


def _tenant_file(directory: Path, tenant: str) -> Path:
    safe = re.sub(r"[^a-z0-9_-]", "_", (tenant or "default").lower())
    return directory / f"{safe}.jsonl"


def _append(path: Path, record: dict) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
        return True
    except OSError as exc:
        logger.error("[store] could not write %s: %s", path.name, type(exc).__name__)  # never the content
        return False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_message(state, *, name: str, callback_number: str, text: str) -> str | None:
    """Store a message; returns its id, or None if it could not be written."""
    record = {
        "id": uuid.uuid4().hex[:12],
        "ts": _now(),
        "tenant": state.tenant_id,
        "room": state.room,
        "caller_verified": state.verified,
        "name": name.strip()[:MAX_NAME],
        "callback_number": callback_number,
        "message": text.strip()[:MAX_MESSAGE],
        "status": "new",
    }
    path = _tenant_file(_dir("MESSAGES_DIR", "data/messages"), state.tenant_id)
    return record["id"] if _append(path, record) else None


_LONG_DIGITS = re.compile(r"(?:\d[\s\-.]?){5,}")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def redact(text: str) -> str:
    """Mask what must never be stored in a transcript: long digit runs (cards, PINs, phone numbers) and emails."""
    return _EMAIL.sub("[email]", _LONG_DIGITS.sub("[number]", str(text or "")))


def save_handoff(state, *, route: str, reason: str, summary: str, source: str) -> bool:
    """Record what the person receiving the call should know. Best effort: a failure never blocks the transfer."""
    record = {
        "ts": _now(),
        "tenant": state.tenant_id,
        "room": state.room,
        "route": route,
        "reason": reason,
        "summary": summary.strip()[:MAX_SUMMARY],
        "source": source,
        "verified": state.verified,
        "verified_by": state.verified_by,
        "phone_attempts": state.attempts,
        "messages_taken": state.messages_taken,
        "escalation": state.escalation_reason,
        # screen pop (14.2): what was already tried, so the person does not start from zero
        "vip": state.vip,
        "overflow_from": state.overflow_from,
        "faq_hits": state.faq_hits,
        "faq_misses": state.faq_misses,
        "safety_events": state.safety_events,
    }
    profile = getattr(state, "profile", None)
    fn = getattr(state, "transcript_fn", None)
    if profile is not None and profile.handoff.include_transcript and callable(fn):  # 14.3
        try:
            record["transcript"] = fn(profile.handoff.transcript_turns)
        except Exception:
            logger.warning("[handoff] transcript not attached")
    return _append(_tenant_file(_dir("HANDOFFS_DIR", "data/handoffs"), state.tenant_id), record)
