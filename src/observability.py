"""Outcomes, quality, cost, alerts and the numbers behind the dashboard (Phase 8).

All of it is computed in code from the call's own state and the saved call records. No phone numbers, caller words
or card details are stored: a record holds counts, codes and names. Every figure says what it counts (see DEFINITIONS).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

import messages

ROOT = Path(__file__).resolve().parent.parent

# What each dashboard number means (the portal shows these next to the figures).
DEFINITIONS = {
    "calls": "Calls answered by the assistant, from the call record saved when the call ended.",
    "transfer_rate": "Calls that ended in a transfer that the carrier accepted, divided by all calls.",
    "verification_rate": "Calls where caller ID matched a registered customer before the assistant spoke, divided by calls from a business that verifies.",
    "containment": "Calls where the caller's request was finished without a person (a booking, a form, a message, an answer), divided by all calls. A call is not contained if it ended in a transfer.",
    "fallbacks": "Calls where the call-control fallback ran (model failed to start, max duration, repeated errors).",
    "avg_latency_s": "Average end-to-end reply time the model reported, over calls that measured it.",
    "cost_per_call": "Estimated model cost from reported token usage and the price table in observability.PRICES. An estimate: telephony and LiveKit fees are not included.",
    "after_hours": "Calls that started when the business's hours said it was closed.",
}

# Dollars per 1M tokens. UNVERIFIED planning figures: check each provider's price page before quoting a customer.
PRICES = {
    "openai": {"input_audio": 32.0, "output_audio": 64.0, "input_text": 4.0, "output_text": 16.0},
    "openai-live": {"input_audio": 32.0, "output_audio": 64.0, "input_text": 4.0, "output_text": 16.0},
    "gemini": {"input_audio": 2.1, "output_audio": 8.5, "input_text": 0.5, "output_text": 2.0},
    "nova": {"input_audio": 3.0, "output_audio": 12.0, "input_text": 0.6, "output_text": 2.4},
}
LATENCY_BUDGET_S = 1.8  # feature 17.8


# ------------------------------------------------------------------ one call
def outcome_code(state, summary: dict | None = None) -> str:
    """One code per call, separate from the end reason (feature 7.3)."""
    s, end = state, (getattr(state, "end_reason", "") or "")
    names = set(getattr(getattr(state, "layer", None), "names_ok", []) or [])
    if end == "robocall":
        return "spam"
    if getattr(state, "shadow", False):
        return "routed_to_person_rollout"
    if getattr(state, "safety_events", 0):
        return "safety"
    if end == "transferred" or getattr(state, "transfer_result", "") == "transferred":
        return "transferred"
    if names & {"book_appointment", "book_series", "register_class"}:
        return "booked"
    if names & {"reschedule_booking", "cancel_booking"}:
        return "booking_changed"
    if getattr(state, "intake_run", None) is not None and getattr(state.intake_run, "saved_id", ""):
        return "form_submitted"
    if names & {"send_payment_link"}:
        return "payment_link_sent"
    if getattr(state, "messages_taken", 0):
        return "message_taken"
    if getattr(state, "resolved", None):
        return "self_served"
    if "lookup_record" in names or getattr(state, "faq_hits", 0):
        return "answered"
    if end in ("model_start_failed", "max_duration", "model_errors"):
        return "fallback"
    if end == "silence":
        return "no_response"
    return "no_outcome"


def contained(code: str) -> bool:
    return code in {"booked", "booking_changed", "form_submitted", "payment_link_sent", "message_taken", "self_served", "answered"}


def quality_tags(state, summary: dict) -> list[str]:
    """Post-call quality tags (feature 7.4): names a reviewer can filter on."""
    tags = []
    if getattr(state, "silence_prompts", 0):
        tags.append("dead_air")
    if getattr(state, "confused_streak", 0) >= 2 or "confusion" in (getattr(state, "escalation_reason", "") or ""):
        tags.append("repeated_question")
    if "angry" in getattr(state, "tone", set()) or getattr(state, "escalation_reason", "") == "frustrated":
        tags.append("frustrated_caller")
    if getattr(state, "guardrail_flags", None):
        tags.append("guardrail_flag")
    if getattr(state, "injection_attempts", 0):
        tags.append("injection_attempt")
    if getattr(state, "faq_misses", 0):
        tags.append("knowledge_gap")
    if (summary.get("e2e_latency_max_s") or 0) > LATENCY_BUDGET_S * 2:
        tags.append("slow_reply")
    if getattr(state, "model_recoveries", 0):
        tags.append("model_error")
    if getattr(getattr(state, "layer", None), "counts", {}).get("failed"):
        tags.append("action_failed")
    if getattr(state, "transfer_result", "") not in ("", "transferred"):
        tags.append("transfer_failed")
    return tags


def call_summary_line(state, code: str) -> str:
    """One plain sentence per call, written in code so it cannot invent anything (feature 7.5)."""
    what = {"booked": "Booked an appointment.", "booking_changed": "Changed or cancelled a booking.", "transferred": "Transferred to a person.",
            "form_submitted": "Took a form request.", "message_taken": "Took a message.", "self_served": "Resolved the request.",
            "answered": "Answered a question.", "safety": "A safety phrase was heard; the emergency line was spoken.", "spam": "Ended: robocall.",
            "payment_link_sent": "Sent a payment link.", "fallback": "A fallback ran.", "no_response": "Ended: no response.",
            "routed_to_person_rollout": "Sent to a person by rollout settings.", "no_outcome": "No result recorded."}[code]
    extras = []
    if getattr(state, "vip", False):
        extras.append("priority caller")
    if getattr(state, "overflow_from", ""):
        extras.append("went to overflow")
    if getattr(state, "intents", None):
        extras.append("topics: " + ", ".join(dict.fromkeys(state.intents)))
    return what + (" (" + "; ".join(extras) + ")" if extras else "")


# ------------------------------------------------------------------ conversation metrics (20.24)
_HEAR = re.compile(r"\b(?:can you hear me|are you there|hello\??|hear me)\b", re.I)


def conversation_metrics(items: list[dict]) -> dict:
    """items: [{role, text, interrupted?, t?}] in order. Talk ratio, interruptions, repeats, silence gaps, turn length."""
    words = {"user": 0, "assistant": 0}
    turns = {"user": 0, "assistant": 0}
    repeats, hear, interruptions, gaps = 0, 0, 0, []
    seen: dict[str, int] = {}
    last_t = None
    for m in items:
        role = m.get("role")
        if role not in words:
            continue
        text = str(m.get("text", ""))
        n = len(text.split())
        words[role] += n
        turns[role] += 1
        if m.get("interrupted"):
            interruptions += 1
        if role == "assistant":
            key = re.sub(r"[^a-z ]", "", text.lower()).strip()
            if key and "?" in text:
                seen[key] = seen.get(key, 0) + 1
                repeats += 1 if seen[key] > 1 else 0
        elif _HEAR.search(text):
            hear += 1
        t = m.get("t")
        if t is not None and last_t is not None and t - last_t > 8:
            gaps.append(round(t - last_t, 1))
        last_t = t if t is not None else last_t
    total = words["user"] + words["assistant"]
    return {"talk_ratio_assistant": round(words["assistant"] / total, 2) if total else 0.0,
            "interruptions": interruptions, "repeated_questions": repeats, "can_you_hear_me": hear,
            "silence_gaps": gaps[:10], "avg_assistant_turn_words": round(words["assistant"] / turns["assistant"], 1) if turns["assistant"] else 0.0,
            "avg_caller_turn_words": round(words["user"] / turns["user"], 1) if turns["user"] else 0.0}


# ------------------------------------------------------------------ cost (7.10, 17.18)
def cost_of(usage: list[dict], provider: str) -> float:
    """Estimated dollars for one call from per-model token usage. Unknown fields count as zero."""
    price = PRICES.get(provider, {})
    total = 0.0
    for u in usage or []:
        for field, key in (("input_audio_tokens", "input_audio"), ("output_audio_tokens", "output_audio"),
                           ("input_text_tokens", "input_text"), ("output_text_tokens", "output_text")):
            total += float(u.get(field, 0) or 0) * price.get(key, 0.0) / 1_000_000
    return round(total, 4)


def monthly_estimate(cost_per_minute: float, minutes=(1000, 5000, 10000)) -> dict[int, float]:
    return {m: round(cost_per_minute * m, 2) for m in minutes}


def cost_per_minute(records: list[dict]) -> float:
    mins = sum(r.get("duration_s", 0) for r in records) / 60
    return round(sum(r.get("cost", 0) for r in records) / mins, 4) if mins else 0.0


# ------------------------------------------------------------------ the call record store
def calls_dir() -> Path:
    return Path(os.getenv("CALLS_DIR") or ROOT / "data" / "calls")


def save_record(record: dict) -> bool:
    return messages._append(messages._tenant_file(calls_dir(), record.get("tenant", "")), record)


def load_records(tenant: str = "", since: datetime | None = None, until: datetime | None = None) -> list[dict]:
    paths = [messages._tenant_file(calls_dir(), tenant)] if tenant else sorted(calls_dir().glob("*.jsonl")) if calls_dir().exists() else []
    out = []
    for p in paths:
        try:
            for line in p.read_text("utf-8").splitlines():
                if not line.strip():
                    continue
                r = json.loads(line)
                ts = datetime.fromisoformat(r["ts"])
                if (since and ts < since) or (until and ts >= until):
                    continue
                out.append(r)
        except (FileNotFoundError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda r: r["ts"])


def build_record(state, summary: dict, items: list[dict] | None = None) -> dict:
    code = outcome_code(state, summary)
    rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "tenant": state.tenant_id, "room": state.room,
           "profile": summary.get("profile", ""), "provider": state.provider, "duration_s": summary.get("duration_s", 0),
           "outcome": code, "contained": contained(code), "end_reason": summary.get("end_reason", ""),
           "verified": state.verified, "caller_id_present": state.caller_id_present, "verification_required": state.verification_required,
           "open_reason": state.open_reason, "route": state.route, "transfer_result": state.transfer_result,
           "latency_avg_s": summary.get("e2e_latency_avg_s"), "latency_max_s": summary.get("e2e_latency_max_s"),
           "tags": quality_tags(state, summary), "summary": call_summary_line(state, code),
           "cost": cost_of(summary.get("usage", []), state.provider), "intents": list(dict.fromkeys(state.intents)),
           "fallback": state.end_reason in ("model_start_failed", "max_duration", "model_errors"),
           "actions": dict(getattr(getattr(state, "layer", None), "counts", {}) or {}), "vip": state.vip,
           "reviewed": None, "flag": ""}
    if items is not None:
        rec["metrics"] = conversation_metrics(items)
    return rec


# ------------------------------------------------------------------ dashboard (7.9, 17.20, 19.23)
def aggregate(records: list[dict]) -> dict:
    n = len(records)
    if not n:
        return {"calls": 0, "definitions": DEFINITIONS}
    by = lambda key: _count(r.get(key, "") for r in records)
    verifying = [r for r in records if r.get("verification_required")]
    lat = [r["latency_avg_s"] for r in records if r.get("latency_avg_s")]
    return {
        "calls": n,
        "minutes": round(sum(r.get("duration_s", 0) for r in records) / 60, 1),
        "outcomes": by("outcome"),
        "transfer_rate": round(sum(1 for r in records if r["outcome"] == "transferred") / n, 3),
        "verification_rate": round(sum(1 for r in verifying if r.get("verified")) / len(verifying), 3) if verifying else None,
        "containment": round(sum(1 for r in records if r.get("contained")) / n, 3),
        "fallbacks": sum(1 for r in records if r.get("fallback")),
        "after_hours": sum(1 for r in records if r.get("open_reason")),
        "avg_latency_s": round(statistics.mean(lat), 2) if lat else None,
        "cost_per_call": round(sum(r.get("cost", 0) for r in records) / n, 4),
        "cost_per_minute": cost_per_minute(records),
        "tags": _count(t for r in records for t in r.get("tags", [])),
        "providers": by("provider"),
        "definitions": DEFINITIONS,
    }


def _count(values) -> dict:
    out: dict = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def compare_providers(records: list[dict]) -> list[dict]:
    """One row per provider for the A/B test (feature 7.12)."""
    rows = []
    for prov in sorted({r.get("provider", "") for r in records}):
        rs = [r for r in records if r.get("provider") == prov]
        a = aggregate(rs)
        errs = sum(1 for r in rs if "model_error" in r.get("tags", []) or r.get("fallback"))
        rows.append({"provider": prov, "calls": a["calls"], "containment": a["containment"], "avg_latency_s": a["avg_latency_s"],
                     "cost_per_call": a["cost_per_call"], "error_rate": round(errs / a["calls"], 3),
                     "transfer_rate": a["transfer_rate"], "note": "compare only with at least 30 calls per provider"
                     if a["calls"] < 30 else ""})
    return rows


# ------------------------------------------------------------------ alerts (7.11, 17.8)
DEFAULT_THRESHOLDS = {"transfer_failures": 2, "fallback_rate": 0.1, "error_rate": 0.15, "latency_s": LATENCY_BUDGET_S, "min_calls": 5,
                      "spam_calls": 10, "safety_events": 1}


def evaluate_alerts(records: list[dict], thresholds: dict | None = None) -> list[dict]:
    th = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    out = []
    n = len(records)
    if not n:
        return out
    failed = sum(1 for r in records if r.get("transfer_result") not in ("", "transferred", None) or "transfer_failed" in r.get("tags", []))
    if failed >= th["transfer_failures"]:
        out.append({"id": "transfer_failures", "level": "high", "text": f"{failed} transfers failed in this period.", "count": failed})
    if n >= th["min_calls"]:
        fb = sum(1 for r in records if r.get("fallback")) / n
        if fb > th["fallback_rate"]:
            out.append({"id": "fallback_rate", "level": "high", "text": f"Fallbacks ran on {fb:.0%} of calls.", "rate": round(fb, 3)})
        err = sum(1 for r in records if "model_error" in r.get("tags", [])) / n
        if err > th["error_rate"]:
            out.append({"id": "error_rate", "level": "medium", "text": f"Model errors on {err:.0%} of calls.", "rate": round(err, 3)})
        lat = [r["latency_avg_s"] for r in records if r.get("latency_avg_s")]
        if lat and statistics.mean(lat) > th["latency_s"]:
            out.append({"id": "latency", "level": "medium", "text": f"Average reply time {statistics.mean(lat):.1f}s is over the {th['latency_s']}s budget.",
                        "value": round(statistics.mean(lat), 2)})
    spam = sum(1 for r in records if r.get("outcome") == "spam")
    if spam >= th["spam_calls"]:
        out.append({"id": "spam", "level": "low", "text": f"{spam} robocalls ended.", "count": spam})
    safety = sum(1 for r in records if r.get("outcome") == "safety")
    if safety >= th["safety_events"]:
        out.append({"id": "safety", "level": "urgent", "text": f"{safety} call(s) with a safety phrase. Review them today.", "count": safety})
    return out


# ------------------------------------------------------------------ review sampling (15.7), rollout (17.15)
def sample_for_review(records: list[dict], rate: float = 0.05, seed: str = "review") -> list[dict]:
    """Every flagged call plus a stable random share of the rest."""
    chosen = []
    for r in records:
        flagged = bool(r.get("tags")) or r.get("outcome") in ("safety", "fallback")
        h = int(hashlib.sha256(f"{seed}:{r.get('room')}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        if flagged or h < rate:
            chosen.append(r)
    return chosen


def rollout_decision(profile, room: str, now: datetime | None = None) -> str:
    """'assistant' or 'person' for this call (staged rollout, feature 17.15). Stable per room, so a retry gets the same answer."""
    sh = profile.shadow
    if sh.log_only:
        return "person"
    if sh.hours is not None:
        import business_profile as bp

        if not bp.open_status(sh.hours, now).open:
            return "person"  # the assistant only answers inside the rollout hours
    if sh.percent >= 100:
        return "assistant"
    h = int(hashlib.sha256(f"rollout:{room}".encode()).hexdigest()[:8], 16) % 100
    return "assistant" if h < sh.percent else "person"
