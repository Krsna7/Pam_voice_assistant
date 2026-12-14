"""Shared function tools (caller verification + SIP transfers) for every model.

Rules the caller's experience depends on live here in code, not in the prompt:
  * caller-ID verification runs before the model speaks (verify_caller_id, called by agent.entrypoint)
  * at most MAX_PHONE_ATTEMPTS spoken phone numbers are checked
  * no transfer until the caller is verified or has used up their attempts (the Row 2A path)
"""
import asyncio
import contextlib
import json
import logging
import os
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import knowledge
import messages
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
    # why a transfer did not happen: no_target | no_sip_participant | carrier_rejected |
    # unsupported_phone_number_type | timeout | server_error | already_in_progress | error
    transfer_detail: str = ""
    transferring: bool = False
    silence_prompts: int = 0
    model_recoveries: int = 0  # filler + retry after a recoverable model error
    end_reason: str = ""
    first_audio_s: float | None = None
    # business profile for this call (src/business_profile.py); None = legacy env-only behaviour
    profile: object = None
    tenant_id: str = ""
    verification_required: bool = True  # a profile may opt out; the telecom profile does not
    max_attempts: int = MAX_PHONE_ATTEMPTS
    open_reason: str = ""  # "" when open, else closed_hours | holiday | closure
    hold_until: float = 0.0  # monotonic time until which "hold on" pauses the silence timers
    caller_goodbye: bool = False
    holds: int = 0  # times the caller asked to hold
    keypad_presses: int = 0  # accepted key presses (never the digits)
    messages_taken: int = 0
    faq_hits: int = 0  # answer_question found an entry
    faq_misses: int = 0  # it found none (the caller was offered a person or a message)
    safety_events: int = 0  # times the safety line was spoken
    end_requests: int = 0  # times the assistant asked to end the call
    vip: bool = False  # recognised from the caller ID against the profile's priority list
    overflow_from: str = ""  # the target that was closed or refused, when the call went to its overflow
    end_call_cb: object = None  # set by CallController: ends the call after the assistant's goodbye
    transcript_fn: object = None  # set by CallController: the last turns, for the handoff record
    escalation_reason: str = ""  # why code sent the caller to a person: requested | frustrated | failed_twice | sensitive
    escalation_pending: str = ""  # an escalation waiting for verification to finish
    confused_streak: int = 0  # caller turns in a row that said the assistant did not understand
    handoff_reason: str = ""
    handoff_source: str = ""  # speech | keypad | escalation
    # --- Phases 3 to 9 (everything below is private to the call; summaries carry counts and names only) ---
    caller_key: str = ""  # salted hash of the caller's number: memory, limits, ownership of bookings
    caller_e164: str = ""  # the caller-ID number, held in memory only (never logged); where a text or code is sent
    step_up_ok: bool = False  # a PIN, date of birth or one-time code passed (feature 3.7)
    privacy_ok: bool = False  # the caller said it is fine to talk about sensitive details now (20.21)
    payable: float | None = None  # the one amount a payment link may be for, set by a bill lookup
    intake_run: object = None
    script_run: object = None
    layer: object = None  # the ActionLayer
    stepup: object = None
    memory_entry: dict | None = None
    topics_said: set = field(default_factory=set)  # sensitive-topic disclaimers already spoken
    guardrail_flags: list = field(default_factory=list)  # names only
    injection_attempts: int = 0
    tone: set = field(default_factory=set)  # tags seen: rushed, anxious, angry, ...
    accessibility: bool = False
    sensitive_capture: bool = False  # card or private details being given: nothing is kept (feature 18.41)
    intents: list = field(default_factory=list)  # what the call was about, for containment (11.15)
    resolved: list = field(default_factory=list)  # intents finished without a person
    outcome: str = ""  # one code per call (feature 7.3)
    consents: dict = field(default_factory=dict)
    shadow: bool = False  # the assistant is only listening; a person has the call (17.15)
    long_story: bool = False
    open_case: str = ""  # a ticket opened on this call
    intake_urgent: str = ""  # emergency | urgent, set when an intake answer matched a rule
    parked_intake: object = None  # an earlier form set aside by a digression

    def may_route(self) -> bool:
        return (not self.verification_required) or self.verified or self.attempts >= self.max_attempts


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


def transfer_target(route: str, state: "CallState | None" = None) -> str:
    """Destination for a route. The call's business profile wins; the old env names still work."""
    profile = getattr(state, "profile", None)
    if profile is not None:
        target = profile.transfer_targets.get(route)
        return normalize_transfer_target(target.resolved_number()) if target else ""
    return _transfer_target(*TRANSFER_TARGET_ENV.get(route, ()))


def normalize_phone_number(raw: str) -> str:
    """Canonical E.164 number ('+12125550101'), or '' if it is not a valid number.

    A leading '+' or '00' means the caller gave the country code. Otherwise DEFAULT_COUNTRY_CODE
    (env, default 1) is assumed. +1 numbers follow the North American plan (10 digits, area code
    and exchange cannot start with 0 or 1). Other countries get a length check (8-15 digits).
    backend/main.py has the same rule; tests check the two agree.
    """
    text = str(raw or "").strip()
    digits = "".join(ch for ch in text if ch.isdigit())
    if text.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    else:
        cc = "".join(ch for ch in os.getenv("DEFAULT_COUNTRY_CODE", "1") if ch.isdigit()) or "1"
        if cc == "1":
            if len(digits) == 10:
                digits = "1" + digits
            elif not (len(digits) == 11 and digits[0] == "1"):
                return ""  # without a '+', a +1 default accepts only North American shapes
        elif not digits.startswith(cc) or len(digits) <= 10:
            digits = cc + digits.lstrip("0")
    if not 8 <= len(digits) <= 15 or digits[0] == "0":
        return ""
    if digits[0] == "1" and (len(digits) != 11 or digits[1] in "01" or digits[4] in "01"):
        return ""
    return "+" + digits


def _registry_path(override: str = "") -> Path:
    p = Path(override or os.getenv("REGISTERED_NUMBERS_FILE", "data/registered_numbers.csv"))
    return p if p.is_absolute() else ROOT / p


def _load_registered_numbers(registry_file: str = "") -> set[str]:
    path = _registry_path(registry_file)
    allowed: set[str] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            first = line.split(",")[0].strip()
            if not first or first.lower() in {"phone_number", "number", "phone"}:
                continue
            number = normalize_phone_number(first)
            if number:
                allowed.add(number)
    elif not os.getenv("API_BASE_URL", "").strip() or registry_file:
        logger.error("registry file missing and no backend configured: %s", path)
    extra = "" if registry_file else os.getenv("REGISTERED_PHONE_NUMBERS", "")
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


async def is_registered(phone: str, registry_file: str = "") -> bool:
    """`registry_file` is a tenant's own registry (profile verification.registry_file); the shared
    backend answers only for the shared registry, so a tenant with its own file never reaches it."""
    number = normalize_phone_number(phone)
    if not number:
        return False
    if not registry_file:
        remote = await asyncio.to_thread(_lookup_backend, number)
        if remote is not None:
            return remote
    return number in _load_registered_numbers(registry_file)


def _registry_file(state) -> str:
    profile = getattr(state, "profile", None)
    return profile.verification.registry_file if profile is not None else ""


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
    # the whole attribute is one number: searching it for any 10 digits would turn
    # "+44 2125550101" into the US number 212-555-0101
    attr = str(attrs.get("sip.phoneNumber", "") or "").strip()
    found = [attr] if attr and re.search(r"\d", attr) else []
    identity = getattr(participant, "identity", "") or ""
    if identity.startswith(("sip_", "sip:")):
        found += re.findall(pattern, identity)
    return found


def dialed_number(participant) -> str:
    """The number the caller dialed (the SIP trunk number), used only to pick the business profile."""
    attrs = getattr(participant, "attributes", {}) or {}
    return str(attrs.get("sip.trunkPhoneNumber", "") or "").strip()


async def verify_caller_id(participant, registry_file: str = "") -> tuple[bool, bool]:
    """(caller_id_present, verified). Runs in code before the model says anything."""
    candidates = caller_numbers(participant)
    for candidate in candidates:
        if await is_registered(candidate, registry_file):
            return True, True
    return bool(candidates), False


def is_vip(profile, participant) -> bool:
    """Is the caller on the profile's priority list? Decided from the caller ID, never from what is said (18.31)."""
    if profile is None or not (profile.vip.numbers or profile.vip.numbers_env):
        return False
    wanted = {normalize_phone_number(n) for n in profile.vip.all_numbers()}
    wanted.discard("")
    return any(c in wanted for c in (normalize_phone_number(n) for n in caller_numbers(participant)))


def filler_delay(state: "CallState | None" = None) -> float:
    """Seconds a slow step runs before the filler line: environment variable, then profile, then 2.5."""
    if os.getenv("FILLER_DELAY_SECONDS", "").strip():
        return float(os.environ["FILLER_DELAY_SECONDS"])
    profile = getattr(state, "profile", None)
    return float(profile.limits.filler_delay_s) if profile is not None else 2.5


def slow_step(ctx, state: "CallState | None" = None):
    """Async context manager for a step that may take a while: after `filler_delay` of quiet it says one
    short line (once), using the framework's `RunContext.with_filler`. Without that support it does nothing."""
    with_filler = getattr(ctx, "with_filler", None)
    session = getattr(ctx, "session", None)
    if with_filler is None or session is None:
        return contextlib.nullcontext()
    import prompt  # imported here: prompt imports business_profile, which imports this module

    def say(_step: int):
        return session.generate_reply(instructions=prompt.say_exactly(prompt.TOOL_FILLER_LINE), tool_choice="none")

    return with_filler(say, delay=filler_delay(state), interval=None, max_steps=1)


@function_tool
async def get_registered_phone_numbers(ctx: RunContext, phone_number: str) -> str:
    """Check the phone number the caller said. Returns 'valid', 'invalid' (ask once more),
    or 'invalid_final' / 'no_attempts_left' (stop asking, go to Row 2A)."""
    state = _state(ctx)
    async with slow_step(ctx, state):
        return await check_spoken_number(state, phone_number)


async def check_spoken_number(state: CallState, phone_number: str) -> str:
    """Check a number the caller gave by voice or keypad. Uses one of the spoken-number attempts."""
    if state.verified:
        return "valid"
    if state.attempts >= state.max_attempts:
        return "no_attempts_left"
    state.attempts += 1
    ok = await is_registered(phone_number, _registry_file(state))
    logger.info("[get_registered_phone_numbers] attempt=%d valid=%s", state.attempts, ok)
    if ok:
        state.verified, state.verified_by = True, "spoken_number"
        return "valid"
    return "invalid" if state.attempts < state.max_attempts else "invalid_final"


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


def transfer_api_timeout() -> float:
    """Seconds to wait for LiveKit to accept a transfer before giving up."""
    return float(os.getenv("TRANSFER_API_TIMEOUT", "10"))


def transfer_allowed(destination: str, state: "CallState | None") -> bool:
    """Allow-list (3.10): only a number that belongs to one of the business profile's transfer targets may be dialed."""
    profile = getattr(state, "profile", None)
    if profile is None:
        return True
    allowed = {normalize_transfer_target(t.resolved_number()) for t in profile.transfer_targets.values()}
    return destination in allowed


async def sip_transfer(destination: str, label: str, *, job_ctx=None, before=None, state=None, headers=None) -> str:
    """Blind-transfer the SIP caller. `before` runs only once the transfer can actually happen.
    Used by the transfer tools and, with no model involved, by the call-control fallbacks.

    Returns what the model is told: "transferred", "unsupported_phone_number_type" or "error".
    The precise reason for a failure is stored in `state.transfer_detail` (when a state is given)
    and logged, so the call summary can tell a missing target from a carrier rejection or a timeout.
    """

    def fail(result: str, detail: str) -> str:
        if state is not None:
            state.transfer_detail = detail
        return result

    started = time.monotonic()
    if not destination:
        logger.error("[%s] no transfer target configured", label)
        return fail("error", "no_target")
    if not transfer_allowed(destination, state):
        logger.error("[%s] destination is not in the profile's transfer targets", label)
        return fail("error", "not_allowed")
    job_ctx = job_ctx or get_job_context()
    if job_ctx is None:
        return fail("error", "no_job_context")
    sip = _find_sip_participant(job_ctx)
    if sip is None:
        logger.error("[%s] no SIP participant in room=%s", label, job_ctx.room.name)
        return fail("error", "no_sip_participant")
    if before is not None:
        await before()
    request = TransferSIPParticipantRequest(
        participant_identity=sip.identity,
        room_name=job_ctx.room.name,
        transfer_to=destination,
        headers=headers or {},
    )
    try:
        # Without a timeout a slow LiveKit API would leave the caller in silence mid-transfer.
        await asyncio.wait_for(job_ctx.api.sip.transfer_sip_participant(request), timeout=transfer_api_timeout())
        logger.info("[%s] transferred in %.2fs", label, time.monotonic() - started)
        return "transferred"
    except asyncio.TimeoutError:
        logger.error("[%s] LiveKit did not answer the transfer within %.0fs", label, transfer_api_timeout())
        return fail("error", "timeout")
    except api.SipCallError as exc:
        # Raised for a SIP rejection (carrier refused the REFER) or any other transfer failure.
        logger.error(
            "[%s] transfer failed reason=%s sip_status=%s msg=%s",
            label,
            getattr(exc, "sip_transfer_reason", None),
            getattr(exc, "sip_status_code", None),
            exc,
        )
        return fail("error", "carrier_rejected")
    except api.ServerError as exc:
        logger.error("[%s] server error: %s", label, exc)
        if "don't yet support transfers for this phone number type" in str(exc).lower():
            return fail("unsupported_phone_number_type", "unsupported_phone_number_type")
        return fail("error", "server_error")
    except Exception as exc:
        logger.error("[%s] unexpected error: %s", label, exc, exc_info=True)
        return fail("error", "error")


OVERFLOW_ON = ("carrier_rejected", "timeout", "server_error", "error", "no_target")


async def _transfer(ctx: RunContext | None, route: str, *, state: CallState | None = None, source: str = "speech",
                    reason: str = "", summary: str = "") -> str:
    """The one router: spoken requests, keypad presses and escalations all pass through these checks."""
    label = f"transfer_to_{route}"
    state = state or _state(ctx)
    profile = state.profile
    known = profile.transfer_targets if profile is not None else TRANSFER_TARGET_ENV
    if route not in known:
        logger.warning("[transfer_call] unknown route %r", route)
        return "unknown_route"
    if not state.may_route():
        logger.warning("[%s] refused: caller not verified (attempts=%d)", label, state.attempts)
        return "not_verified"
    # Hours are checked here, in code: the model cannot send a caller to a team that is closed.
    if profile is not None:
        actual = profile.effective_route(route)
        if not actual:
            logger.info("[%s] refused: target closed", label)
            state.transfer_detail = "target_closed"
            return "target_closed"
        if actual != route:  # closed: its overflow target takes the call (17.3)
            logger.info("[%s] target closed, using overflow %s", label, actual)
            state.overflow_from, route, label = route, actual, f"transfer_to_{actual}"
    # One transfer per call. A realtime model can emit the tool call again while the REFER is
    # running (the caller says "hello?", a fresh turn repeats it), and a second REFER can drop the
    # call. Checked and set with no await in between, so two concurrent calls cannot both pass.
    if state.transferring or state.end_reason == "transferred":
        logger.warning("[%s] ignored: a transfer is already in progress or done", label)
        return "already_in_progress"
    state.route, state.transferring, state.transfer_detail = route, True, ""
    reason = reason if reason in messages.HANDOFF_REASONS else ("other" if reason else "requested")
    state.handoff_reason, state.handoff_source = reason, source
    # what the person who receives the call should know; never blocks the transfer
    await asyncio.to_thread(messages.save_handoff, state, route=route, reason=reason, summary=summary, source=source)
    try:
        result = await sip_transfer(
            transfer_target(route, state), label, before=lambda: _wait_for_announcement(ctx, label), state=state,
            headers={"X-Handoff-Reason": reason},
        )
        # refused by the carrier or timed out: try the target's overflow once (17.3)
        alt = profile.transfer_targets[route].overflow if profile is not None else ""
        if (result != "transferred" and alt and not state.overflow_from and profile.target_open(alt)
                and state.transfer_detail in OVERFLOW_ON):
            logger.info("[%s] transfer failed (%s), trying overflow %s", label, state.transfer_detail, alt)
            state.overflow_from, state.route = route, alt
            result = await sip_transfer(transfer_target(alt, state), f"transfer_to_{alt}", state=state,
                                        headers={"X-Handoff-Reason": reason})
    finally:
        state.transferring = False
    state.transfer_result = result
    if result == "transferred":
        state.end_reason = "transferred"
    return result


@function_tool
async def transfer_call(ctx: RunContext, route: str, reason: str = "requested", summary: str = "") -> str:
    """Transfer the caller to a team. `route` is one of the route names in the instructions.
    `reason` is one of: requested, not_verified, failed_twice, frustrated, sensitive, no_answer, other.
    `summary` is one short sentence for the person who takes the call (no numbers, card or health details)."""
    return await _transfer(ctx, str(route or "").strip().lower(), reason=str(reason or "").strip().lower(),
                           summary=str(summary or ""))


@function_tool
async def take_message(ctx: RunContext, caller_name: str, message: str, callback_number: str = "") -> str:
    """Save a message for the business. Returns 'saved', 'not_saved', 'need_message' or 'invalid_number'.
    Only tell the caller it is saved after this returns 'saved'."""
    state = _state(ctx)
    text = str(message or "").strip()
    if not text:
        return "need_message"
    number = ""
    if str(callback_number or "").strip():
        number = normalize_phone_number(callback_number)
        if not number:
            return "invalid_number"  # ask for the number again, or take the message without one
    message_id = await asyncio.to_thread(messages.save_message, state, name=str(caller_name or ""),
                                         callback_number=number, text=text)
    if message_id is None:
        logger.error("[take_message] not saved")
        return "not_saved"
    state.messages_taken += 1
    logger.info("[take_message] saved id=%s", message_id)
    return "saved"


@function_tool
async def business_hours(ctx: RunContext, location: str = "") -> str:
    """The business's real opening hours and whether it is open right now. Optionally for one location."""
    profile = _state(ctx).profile
    if profile is None:
        return "no_hours_configured"
    hours, name = profile.hours, profile.name
    if location:
        loc = profile.find_location(location)
        if loc is None:
            return "unknown_location"
        hours, name = loc.hours or profile.hours, loc.name
    if hours is None:
        return f"{name} has no fixed hours; it can be reached at any time."
    status = business_hours_status(hours)
    return status


def business_hours_status(hours) -> str:
    import business_profile as bp

    status = bp.open_status(hours)
    weekly = "; ".join(
        f"{day.capitalize()} {', '.join(r) if r else 'closed'}" for day, r in
        ((d, hours.weekly.get(d, [])) for d in bp.DAYS)
    )
    now = "open now" if status.open else f"closed now ({status.reason.replace('_', ' ')}{': ' + status.message if status.message else ''})"
    nxt = "" if status.open else f"; opens {bp.describe_next_open(status)}" if status.next_open else ""
    return f"{now}{nxt}. Regular hours: {weekly}."


@function_tool
async def service_info(ctx: RunContext, service: str) -> str:
    """Duration, price and preparation for a service the business offers."""
    profile = _state(ctx).profile
    found = profile.find_service(service) if profile is not None else None
    if found is None:
        return "unknown_service"
    parts = [found.name]
    if found.duration_min:
        parts.append(f"takes about {found.duration_min} minutes")
    if found.price:
        parts.append(f"costs {found.price}")
    if found.prerequisites:
        parts.append(f"preparation: {found.prerequisites}")
    return ", ".join(parts)


@function_tool
async def answer_question(ctx: RunContext, question: str) -> str:
    """Look up the business's own answer to a question about policies, insurance, parking, payment and similar."""
    state = _state(ctx)
    profile = state.profile
    faq, outcome = knowledge.search(profile.faqs if profile is not None else [], question)
    if outcome == "match":
        state.faq_hits += 1
        logger.info("[knowledge] match id=%s", faq.id)
        return f"answer: {faq.answer}"
    if outcome == "unclear":
        state.faq_hits += 1
        logger.info("[knowledge] unclear id=%s", faq.id)
        return f"unclear: ask the caller which they mean, or answer only this if it fits: {faq.question}"
    state.faq_misses += 1
    logger.info("[knowledge] no_answer")
    return "no_answer"


@function_tool
async def end_call(ctx: RunContext) -> str:
    """End the call once the caller has clearly said they are done (in any language). Say a short goodbye first."""
    state = _state(ctx)
    now = time.monotonic()
    if state.transferring or state.end_reason == "transferred":
        return "not_now: a transfer is in progress"
    if state.hold_until > now:
        return "not_now: the caller asked you to hold"
    if state.safety_events and not state.caller_goodbye:
        return "not_now: the caller may be in danger; stay on the line"
    callback = state.end_call_cb
    if not callable(callback):
        return "not_now"
    state.end_requests += 1
    callback()
    return "ok: say a short goodbye now; the call ends after you finish"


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


ALL_TOOLS = [get_registered_phone_numbers, transfer_call, business_hours, service_info]


def tools_for(profile) -> list:
    """The tools this business needs: no verification tool if it does not verify, no catalog tool if it has none."""
    out = []
    if profile.verification.required:
        out.append(get_registered_phone_numbers)
    if profile.transfer_targets:
        out.append(transfer_call)
    if profile.hours is not None or profile.locations:
        out.append(business_hours)
    if profile.services:
        out.append(service_info)
    if profile.faqs:
        out.append(answer_question)
    if profile.limits.model_may_end_call:
        out.append(end_call)
    if profile.messages.enabled:
        out.append(take_message)
    return out
