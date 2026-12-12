"""Shared function tools (caller verification + SIP transfers) for every model.

Rules the caller's experience depends on live here in code, not in the prompt:
  * caller-ID verification runs before the model speaks (verify_caller_id, called by agent.entrypoint)
  * at most MAX_PHONE_ATTEMPTS spoken phone numbers are checked
  * no transfer until the caller is verified or has used up their attempts (the Row 2A path)
"""
import asyncio
import json
import logging
import os
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from livekit import api, rtc
from livekit.agents import RunContext, function_tool, get_job_context
from livekit.protocol.sip import TransferSIPParticipantRequest

logger = logging.getLogger("phone-assistant")

ROOT = Path(__file__).resolve().parent.parent
MAX_PHONE_ATTEMPTS = 2


@dataclass
class CallState:
    """Per-call state, stored as the AgentSession's userdata."""

    provider: str = ""
    room: str = ""
    started: float = field(default_factory=time.monotonic)
    caller_id_present: bool = False
    verified: bool = False
    verified_by: str = ""  # "caller_id" | "spoken_number"
    attempts: int = 0  # spoken phone numbers checked
    route: str = ""  # pts | tso | billing
    transfer_result: str = ""
    transferring: bool = False
    silence_prompts: int = 0
    end_reason: str = ""
    first_audio_s: float | None = None

    def may_route(self) -> bool:
        return self.verified or self.attempts >= MAX_PHONE_ATTEMPTS


def _state(ctx) -> CallState:
    """The call's state. A context without one is treated as a fresh, unverified call (fail closed)."""
    try:
        data = ctx.userdata
    except Exception:
        data = None
    if isinstance(data, CallState):
        return data
    logger.warning("no CallState on this call; treating the caller as unverified")
    state = CallState()
    try:
        ctx.userdata = state
    except Exception:
        pass
    return state


def normalize_transfer_target(raw: str) -> str:
    """Return a tel:/sip: URI, or '' if nothing is configured."""
    target = (raw or "").strip()
    if not target:
        return ""
    if target.startswith("tel::"):
        target = target.replace("tel::", "tel:", 1)
    if target.startswith(("sip:", "tel:")):
        return target
    cleaned = re.sub(r"[\s\-()]", "", target)
    if cleaned.startswith("+") or cleaned.isdigit():
        if cleaned.isdigit() and len(cleaned) == 10:
            cleaned = "+1" + cleaned
        elif cleaned.isdigit():
            cleaned = "+" + cleaned
        return f"tel:{cleaned}"
    return target


def _transfer_target(*env_names: str) -> str:
    for name in env_names:
        value = os.getenv(name)
        if value:
            return normalize_transfer_target(value)
    return ""


TRANSFER_TARGET_ENV = {
    "pts": ("TRANSFER_TO_PTS", "TRANSFER_PTS_NUMBER"),
    "tso": ("TRANSFER_TO_TSO", "TRANSFER_TSO_NUMBER"),
    "billing": ("TRANSFER_TO_BILLING", "TRANSFER_ACCOUNT_SERVICES_NUMBER"),
}


def transfer_target(route: str) -> str:
    return _transfer_target(*TRANSFER_TARGET_ENV[route])


def normalize_phone_number(raw: str) -> str:
    """10-digit US/Canada (NANP) number, or '' if it is not one.

    Accepts 10 digits, or 11 starting with 1. The area code and exchange cannot start with 0 or 1.
    backend/main.py has the same rule; tests check the two agree.
    """
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    if len(digits) == 11 and digits[0] == "1":
        digits = digits[1:]
    if len(digits) != 10 or digits[0] in "01" or digits[3] in "01":
        return ""
    return digits


def _registry_path() -> Path:
    p = Path(os.getenv("REGISTERED_NUMBERS_FILE", "data/registered_numbers.csv"))
    return p if p.is_absolute() else ROOT / p


def _load_registered_numbers() -> set[str]:
    path = _registry_path()
    allowed: set[str] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            first = line.split(",")[0].strip()
            if not first or first.lower() in {"phone_number", "number", "phone"}:
                continue
            number = normalize_phone_number(first)
            if number:
                allowed.add(number)
    elif not os.getenv("API_BASE_URL", "").strip():
        logger.error("registry file missing and no backend configured: %s", path)
    extra = os.getenv("REGISTERED_PHONE_NUMBERS", "")
    for item in extra.split(","):
        number = normalize_phone_number(item)
        if number:
            allowed.add(number)
    return allowed


def check_registry_source() -> None:
    """Warn at startup if no caller can ever be verified (no backend and no CSV)."""
    if os.getenv("API_BASE_URL", "").strip():
        return
    if not _registry_path().exists() and not os.getenv("REGISTERED_PHONE_NUMBERS", "").strip():
        logger.warning(
            "No API_BASE_URL and no %s: every caller will be treated as unregistered", _registry_path()
        )


def _lookup_backend(phone10: str) -> bool | None:
    """Ask backend/main.py. Returns None if the backend is not configured or fails."""
    base = os.getenv("API_BASE_URL", "").strip().rstrip("/")
    if not base:
        return None
    url = f"{base}/customers/lookup?{urllib.parse.urlencode({'phone': phone10})}"
    req = urllib.request.Request(url)
    # same variable the backend checks; API_KEY is the old name, still accepted
    key = (os.getenv("BACKEND_API_KEY") or os.getenv("API_KEY") or "").strip()
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(req, timeout=float(os.getenv("API_TIMEOUT_SECONDS", "3"))) as resp:
            return bool(json.loads(resp.read().decode("utf-8")).get("registered"))
    except Exception as exc:
        logger.warning("backend lookup failed, falling back to CSV: %s", exc)
        return None


async def is_registered(phone: str) -> bool:
    number = normalize_phone_number(phone)
    if not number:
        return False
    remote = await asyncio.to_thread(_lookup_backend, number)
    if remote is not None:
        return remote
    return number in _load_registered_numbers()


def _find_sip_participant(job_ctx):
    for p in (getattr(job_ctx.room, "remote_participants", {}) or {}).values():
        identity = getattr(p, "identity", "") or ""
        if getattr(p, "kind", None) == rtc.ParticipantKind.PARTICIPANT_KIND_SIP:
            return p
        if identity.startswith(("sip:", "sip_")):
            return p
    return None


def caller_numbers(participant) -> list[str]:
    """The caller's number. LiveKit sets the participant attribute `sip.phoneNumber` to the caller
    (`sip.trunkPhoneNumber` is the number that was DIALED, so it is deliberately not used).
    Falls back to the SIP identity. Unavailable if the dispatch rule sets hide_phone_number."""
    if participant is None:
        return []
    pattern = r"\+?\d{10,15}"
    attrs = getattr(participant, "attributes", {}) or {}
    found = re.findall(pattern, attrs.get("sip.phoneNumber", "") or "")
    identity = getattr(participant, "identity", "") or ""
    if identity.startswith(("sip_", "sip:")):
        found += re.findall(pattern, identity)
    return found


async def verify_caller_id(participant) -> tuple[bool, bool]:
    """(caller_id_present, verified). Runs in code before the model says anything."""
    candidates = caller_numbers(participant)
    for candidate in candidates:
        if await is_registered(candidate):
            return True, True
    return bool(candidates), False


@function_tool
async def get_registered_phone_numbers(ctx: RunContext, phone_number: str) -> str:
    """Check the phone number the caller said. Returns 'valid', 'invalid' (ask once more),
    or 'invalid_final' / 'no_attempts_left' (stop asking, go to Row 2A)."""
    state = _state(ctx)
    if state.verified:
        return "valid"
    if state.attempts >= MAX_PHONE_ATTEMPTS:
        return "no_attempts_left"
    state.attempts += 1
    ok = await is_registered(phone_number)
    logger.info("[get_registered_phone_numbers] attempt=%d valid=%s", state.attempts, ok)
    if ok:
        state.verified, state.verified_by = True, "spoken_number"
        return "valid"
    return "invalid" if state.attempts < MAX_PHONE_ATTEMPTS else "invalid_final"


async def _wait_for_announcement(ctx: RunContext | None, label: str) -> None:
    """Let the "please give me a moment..." line finish playing before the REFER.

    Realtime models usually emit the tool call while that line is still being spoken, and the
    transfer takes the caller off the call, which cut the line (and its fallback number) short.
    RunContext.wait_for_playout waits only for the speech produced before this tool call.
    Capped by TRANSFER_PLAYOUT_TIMEOUT so a stuck playout never blocks the transfer.
    """
    wait = getattr(ctx, "wait_for_playout", None)
    if wait is None:
        return
    timeout = float(os.getenv("TRANSFER_PLAYOUT_TIMEOUT", "15"))
    try:
        await asyncio.wait_for(wait(), timeout=timeout)
    except asyncio.TimeoutError:
        logger.warning("[%s] announcement still playing after %.0fs, transferring anyway", label, timeout)
    except Exception as exc:
        logger.warning("[%s] could not wait for announcement playout: %s", label, exc)


async def sip_transfer(destination: str, label: str, *, job_ctx=None, before=None) -> str:
    """Blind-transfer the SIP caller. `before` runs only once the transfer can actually happen.
    Used by the transfer tools and, with no model involved, by the call-control fallbacks."""
    started = time.monotonic()
    if not destination:
        logger.error("[%s] no transfer target configured", label)
        return "error"
    job_ctx = job_ctx or get_job_context()
    if job_ctx is None:
        return "error"
    sip = _find_sip_participant(job_ctx)
    if sip is None:
        logger.error("[%s] no SIP participant in room=%s", label, job_ctx.room.name)
        return "error"
    if before is not None:
        await before()
    request = TransferSIPParticipantRequest(
        participant_identity=sip.identity,
        room_name=job_ctx.room.name,
        transfer_to=destination,
    )
    try:
        await job_ctx.api.sip.transfer_sip_participant(request)
        logger.info("[%s] transferred in %.2fs", label, time.monotonic() - started)
        return "transferred"
    except api.SipCallError as exc:
        # Raised for a SIP rejection (carrier refused the REFER) or any other transfer failure.
        logger.error(
            "[%s] transfer failed reason=%s sip_status=%s msg=%s",
            label,
            getattr(exc, "sip_transfer_reason", None),
            getattr(exc, "sip_status_code", None),
            exc,
        )
        return "error"
    except api.ServerError as exc:
        logger.error("[%s] server error: %s", label, exc)
        if "don't yet support transfers for this phone number type" in str(exc).lower():
            return "unsupported_phone_number_type"
        return "error"
    except Exception as exc:
        logger.error("[%s] unexpected error: %s", label, exc, exc_info=True)
        return "error"


async def _transfer(ctx: RunContext | None, route: str) -> str:
    label = f"transfer_to_{route}"
    state = _state(ctx)
    if not state.may_route():
        logger.warning("[%s] refused: caller not verified (attempts=%d)", label, state.attempts)
        return "not_verified"
    state.route, state.transferring = route, True
    try:
        result = await sip_transfer(
            transfer_target(route), label, before=lambda: _wait_for_announcement(ctx, label)
        )
    finally:
        state.transferring = False
    state.transfer_result = result
    if result == "transferred":
        state.end_reason = "transferred"
    return result


@function_tool
async def transfer_to_pts(ctx: RunContext) -> str:
    """Transfer caller to Premium Tech Support."""
    return await _transfer(ctx, "pts")


@function_tool
async def transfer_to_tso(ctx: RunContext) -> str:
    """Transfer caller to Frontier Technical Support."""
    return await _transfer(ctx, "tso")


@function_tool
async def transfer_to_billing(ctx: RunContext) -> str:
    """Transfer caller to Billing and Account Services."""
    return await _transfer(ctx, "billing")


ALL_TOOLS = [
    get_registered_phone_numbers,
    transfer_to_pts,
    transfer_to_tso,
    transfer_to_billing,
]
