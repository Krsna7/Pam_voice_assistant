"""Call control that must not depend on the speech model behaving:

  * silence: when the caller goes quiet, reprompt (SILENCE_REPROMPTS times), then say goodbye and hang up
  * call length: after MAX_CALL_SECONDS, tell the caller and transfer to TSO (hang up if that fails)
  * model failure: if the speech session dies, transfer straight to TSO (hang up if that fails)
  * one JSON summary line per call, for comparing the model stacks

The silence timer itself is LiveKit's `user_away_timeout`: the session reports the user as "away"
after that many seconds with both sides quiet. LiveKit reports "away" only once until the caller
speaks again, so the follow-up checks after a reprompt are timed here.
"""
import asyncio
import json
import logging
import os
import re
import time
import unicodedata

import escalation
import messages
import observability
import prompt
import security
import tools
import watch
from keypad import Keypad
from tools import CallState

logger = logging.getLogger("phone-assistant")

SAY_TIMEOUT_SECONDS = 20.0
MAX_ESCALATIONS = 2  # attempts to get a person per call; after that the model carries on
MAX_SAFETY_LINES = 2  # times the emergency line is spoken per call
RECOVERY_SETTLE_SECONDS = 0.8


def _limit(env: str, from_profile: float | None, default: float) -> float:
    """An explicit environment variable wins, then the business profile, then the default."""
    if os.getenv(env, "").strip():
        return float(os.environ[env])
    return float(from_profile if from_profile is not None else default)


def _profile_limits(state):
    profile = getattr(state, "profile", None)
    return profile.limits if profile is not None else None


def silence_timeout(state: CallState | None = None) -> float:
    limits = _profile_limits(state)
    return _limit("SILENCE_TIMEOUT_SECONDS", limits.silence_timeout_s if limits else None, 10)


# "hold on", "one sec", "let me find it": the caller is still there, so do not treat quiet as absence
HOLD_RE = re.compile(
    r"\b(hold on|hang on|hold please|one (?:sec|second|moment|minute)|just a (?:sec|second|moment|minute)|"
    r"give me a (?:sec|second|moment|minute)|wait a (?:sec|second|minute)|bear with me|"
    r"let me (?:find|check|look|get|grab|see))\b"
)
GOODBYE_RE = re.compile(
    r"(?:(?:ok(?:ay)?|alright|yeah|yes|no|thanks?(?: you)?|thank you(?: so much)?|great|perfect|no problem)\s+)*"
    r"(?:good ?bye|bye(?: bye)?|have a (?:good|great|nice|wonderful) (?:day|one|night|evening)|that'?s all|"
    r"that is all|that'?s it|i'?m (?:all )?(?:good|done|set)|nothing else|talk to you later)"
    r"(?:\s+(?:thanks?|thank you|now))?"
)
# Spanish and French, as whole short phrases (need a native speaker's review: feature 17.27)
HOLD_OTHER_RE = re.compile(r"\b(?:un momento|espere|un segundito|espera un momento|un instante|un moment|attendez|une seconde|ne quittez pas)\b")
GOODBYE_OTHER_RE = re.compile(
    r"(?:(?:ok|vale|bueno|gracias|muchas gracias|merci|d'accord)\s+)*(?:adios|hasta luego|hasta pronto|eso es todo|nada mas|chao|au revoir|a bientot|c'est tout|ce sera tout|bonne journee)"
    r"(?:\s+(?:gracias|merci))?")
GOODBYE_GRACE_SECONDS = 1.5
GOODBYE_MAX_WAIT_SECONDS = 10.0


def _norm_speech(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z' ]", " ", str(text or "").lower())).strip()


def _fold(text: str) -> str:
    folded = "".join(c for c in unicodedata.normalize("NFKD", str(text or "").lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z' ]", " ", folded).strip()


def is_hold_request(text: str) -> bool:
    words = _norm_speech(text)
    return 0 < len(words.split()) <= 9 and bool(HOLD_RE.search(words) or HOLD_OTHER_RE.search(re.sub(r"\s+", " ", _fold(text))))


def is_goodbye(text: str) -> bool:
    words = _norm_speech(text)
    folded = re.sub(r"\s+", " ", _fold(text))
    return 0 < len(words.split()) <= 7 and bool(GOODBYE_RE.fullmatch(words) or GOODBYE_OTHER_RE.fullmatch(folded))


def hangup_api_timeout() -> float:
    return float(os.getenv("HANGUP_API_TIMEOUT", "5"))


class CallController:
    def __init__(self, session, job_ctx, state: CallState) -> None:
        self.session, self.job_ctx, self.state = session, job_ctx, state
        limits = _profile_limits(state)
        self.profile = getattr(state, "profile", None)
        self.silence_reprompts = int(_limit("SILENCE_REPROMPTS", limits.silence_reprompts if limits else None, 1))
        self.silence_timeout = silence_timeout(state)
        self.max_call_seconds = _limit("MAX_CALL_SECONDS", limits.max_call_seconds if limits else None, 600)
        self.hold_seconds = limits.hold_seconds if limits else 60.0
        self._goodbye_task: asyncio.Task | None = None
        self._silence_task: asyncio.Task | None = None
        self._safety_task: asyncio.Task | None = None
        state.end_call_cb = self.request_end  # the end_call tool asks the controller (it owns the guards)
        state.transcript_fn = self.transcript_tail
        self._limit_task: asyncio.Task | None = None
        self._fallback_task: asyncio.Task | None = None
        self._recovery_task: asyncio.Task | None = None
        self.max_recoveries = int(os.getenv("MODEL_RECOVERY_MAX", "2"))
        self._ending = False
        self._escalate_task: asyncio.Task | None = None
        self._escalations = 0
        self.keypad = Keypad(self)
        self.watch = watch.Watcher(self)

    # ---------- wiring ----------
    def attach(self) -> None:
        """Register session listeners. Call before session.start."""
        self.session.on("user_state_changed", self._on_user_state)
        self.session.on("agent_state_changed", self._on_agent_state)
        self.session.on("close", self._on_close)
        self.session.on("error", self._on_error)
        self.session.on("user_input_transcribed", self._on_transcript)
        self.session.on("conversation_item_added", self.watch.on_item)

    def attach_room(self, room) -> None:
        """Listen for keypad presses from the phone caller."""
        on = getattr(room, "on", None)
        if on is not None and self.keypad.enabled():
            on("sip_dtmf_received", self.keypad.on_dtmf)

    def start(self) -> None:
        """Start the call-length timer. Call once the session is running."""
        self._limit_task = asyncio.create_task(self._call_limit())

    def _busy(self) -> bool:
        """True while a transfer is in progress or the call is already ending."""
        return self._ending or self.state.transferring or bool(self.state.end_reason)

    # ---------- events ----------
    def _on_agent_state(self, ev) -> None:
        if ev.new_state == "speaking" and self.state.first_audio_s is None:
            self.state.first_audio_s = round(time.monotonic() - self.state.started, 3)
        if ev.new_state == "listening" and self.state.escalation_pending and self.state.may_route() and not self._busy():
            pending, self.state.escalation_pending = self.state.escalation_pending, ""
            self._escalate_task = asyncio.create_task(self.escalate(pending))  # verification finished: now connect them

    def _on_user_state(self, ev) -> None:
        if ev.new_state == "away":
            # LiveKit only reports "away" when the agent is quiet too; if it is not, wait for the next report
            if getattr(self.session, "agent_state", "listening") in ("speaking", "thinking"):
                return
            if not self._busy() and (self._silence_task is None or self._silence_task.done()):
                self._silence_task = asyncio.create_task(self._handle_silence())
        elif ev.new_state == "speaking":
            self.state.silence_prompts = 0
            if self._silence_task is not None and not self._silence_task.done():
                self._silence_task.cancel()
            if self._goodbye_task is not None and not self._goodbye_task.done():
                self._goodbye_task.cancel()  # the caller kept talking: they were not leaving
                self.state.caller_goodbye = False

    def _on_transcript(self, ev) -> None:
        """React to what the caller said, in code, for the two phrases the model must not decide alone."""
        if not getattr(ev, "is_final", True) or self._busy():
            return
        text = getattr(ev, "transcript", "")
        self.watch.on_user(text)
        if is_hold_request(text):
            self.state.holds += 1
            self.state.hold_until = time.monotonic() + self.hold_seconds
            self.state.silence_prompts = 0
            if self._silence_task is not None and not self._silence_task.done():
                self._silence_task.cancel()
            logger.info("[call_control] caller asked to hold (%d), silence timers paused %.0fs", self.state.holds, self.hold_seconds)
        elif is_goodbye(text) and (self._goodbye_task is None or self._goodbye_task.done()):
            self.state.caller_goodbye = True
            self._goodbye_task = asyncio.create_task(self._end_after_goodbye())
        else:
            self._screen(text)

    # ---------- escalation (14.4, 17.13) ----------
    def _screen(self, text: str) -> None:
        """Look for a request for a person, anger, repeated confusion or a sensitive phrase, in code."""
        if self.profile is None:
            return
        rules = self.profile.escalation
        flags = escalation.classify(text, rules.sensitive_terms)
        if escalation.CRISIS in flags and self.profile.safety.enabled:
            if self._safety_task is None or self._safety_task.done():
                self._safety_task = asyncio.create_task(self.safety_response())
            return
        self.state.confused_streak = self.state.confused_streak + 1 if escalation.CONFUSION in flags else 0
        reason = escalation.decide(flags, self.state.confused_streak, rules)
        if reason and (self._escalate_task is None or self._escalate_task.done()):
            self._escalate_task = asyncio.create_task(self.escalate(reason))

    async def safety_response(self) -> None:
        """The caller may be in danger: say the scripted emergency line at once, in code (feature 20.17).

        Not gated by verification or the hours: this must never wait. At most twice a call; the text is never logged."""
        if self.state.safety_events >= MAX_SAFETY_LINES or self.profile is None:
            return
        self.state.safety_events += 1
        logger.info("[call_control] safety phrase heard, saying the emergency line (%d)", self.state.safety_events)
        await self._say(prompt.say_exactly(self.profile.safety.spoken_line()))
        await self.tell_model(prompt.SAFETY_FOLLOW_UP)
        if self.profile.safety.route and self.state.may_route():
            await self.escalate("sensitive")

    async def escalate(self, reason: str) -> None:
        """Get the caller a person, through the same checks as any transfer."""
        if self._busy() or self._escalations >= MAX_ESCALATIONS or self.profile is None:
            return
        self.state.escalation_reason = self.state.escalation_reason or reason
        route = (self.profile.vip.route if self.state.vip else "") or self.profile.escalation.route or self.profile.fallback_route
        if not route:
            logger.info("[call_control] escalation (%s) but no transfer target is set", reason)
            return
        if not self.state.may_route():
            # the verification gate is not weakened for an angry caller: finish it, then connect
            if not self.state.escalation_pending:
                self.state.escalation_pending = reason
                logger.info("[call_control] escalation (%s) waits for verification", reason)
                await self.tell_model(prompt.ESCALATION_NEEDS_VERIFICATION)
            return
        if not self.profile.effective_route(route):
            ah = self.profile.after_hours
            alt = ah.route if ah.mode == "route" and self.profile.target_open(ah.route) else ""
            if not alt:
                self._escalations += 1
                logger.info("[call_control] escalation (%s): no one is available", reason)
                await self.tell_model(prompt.ESCALATION_CLOSED)
                return
            route = alt
        self._escalations += 1
        logger.info("[call_control] escalating reason=%s route=%s", reason, route)
        await self._say(prompt.say_exactly(self.profile.escalation.line))
        result = await self.route(route, source="escalation", reason=reason, summary=f"Escalated: {reason.replace('_', ' ')}", announce=False)
        if result not in ("transferred", "already_in_progress"):
            await self.tell_model(prompt.ESCALATION_FAILED)

    async def route(self, route: str, *, source: str, reason: str, summary: str, announce: bool = True) -> str:
        """Start a transfer chosen by code (a key press or an escalation). The checks are the router's: verification,
        opening hours, one transfer per call, the profile's allow-list."""
        s = self.state
        if not s.may_route():
            return "not_verified"
        if self.profile is not None and not self.profile.effective_route(route):
            s.transfer_detail = "target_closed"
            return "target_closed"
        if s.transferring or s.end_reason == "transferred":
            return "already_in_progress"
        if announce and self.profile is not None:
            await self._say(prompt.say_exactly(prompt.announce_line(self.profile, route)))
        return await tools._transfer(None, route, state=s, source=source, reason=reason, summary=summary)

    async def tell_model(self, instructions: str) -> None:
        """Give the model a result decided in code (a keypad check, a refusal) and let it answer the caller."""
        if not instructions:
            return
        try:
            handle = self.session.generate_reply(instructions=instructions)
            await asyncio.wait_for(asyncio.ensure_future(_await(handle)), timeout=SAY_TIMEOUT_SECONDS)
        except Exception as exc:
            logger.warning("[call_control] could not tell the model: %s", exc)

    def request_end(self) -> None:
        """The assistant decided the caller is done (any language). Same path as a spoken goodbye: let the closing
        finish, then end, unless a transfer or a hold has started since."""
        if self._goodbye_task is None or self._goodbye_task.done():
            self.state.caller_goodbye = True
            self._goodbye_task = asyncio.create_task(self._end_after_goodbye())

    def transcript_tail(self, turns: int = 12) -> list[dict]:
        """The last turns of the call with digits and emails masked, for a person taking a transferred call."""
        items = [m for m in getattr(self.session.history, "items", []) if getattr(m, "role", None) in ("user", "assistant")]
        out = []
        for m in items[-turns:]:
            text = getattr(m, "text_content", None)
            if text is None:
                text = " ".join(str(c) for c in (getattr(m, "content", None) or []) if isinstance(c, str))
            out.append({"role": m.role, "text": security.mask_pii(messages.redact(text))[:400]})
        return out

    def _history_items(self) -> list[dict]:
        """Turns for the conversation metrics: role and length only, with the text kept just long enough to count."""
        out = []
        try:
            for m in getattr(self.session.history, "items", []):
                if getattr(m, "role", None) in ("user", "assistant"):
                    text = getattr(m, "text_content", None) or ""
                    out.append({"role": m.role, "text": text, "interrupted": bool(getattr(m, "interrupted", False)),
                                "t": getattr(m, "created_at", None)})
        except Exception:
            pass
        return out

    async def _end_after_goodbye(self) -> None:
        """The caller said goodbye: let the assistant's closing finish, then end the call."""
        await asyncio.sleep(GOODBYE_GRACE_SECONDS)
        waited = 0.0
        while waited < GOODBYE_MAX_WAIT_SECONDS and getattr(self.session, "agent_state", "listening") in ("speaking", "thinking"):
            await asyncio.sleep(0.25)
            waited += 0.25
        if self._busy() or not self.state.caller_goodbye or self.state.hold_until > time.monotonic():
            return
        logger.info("[call_control] caller said goodbye, ending the call")
        self._ending = True
        await self.hang_up("caller_goodbye")

    def _on_error(self, ev) -> None:
        error = getattr(ev, "error", ev)
        logger.error("session error from %s: %s", type(getattr(ev, "source", None)).__name__, error)
        # Unrecoverable errors close the session; _on_close then moves the caller to TSO.
        # A recoverable model error leaves the session open but the caller's turn can go unanswered.
        if getattr(error, "type", "") not in ("realtime_model_error", "llm_error"):
            return
        if not getattr(error, "recoverable", False) or self._busy():
            return
        if self._recovery_task is not None and not self._recovery_task.done():
            return  # a burst of errors is one recovery
        self._recovery_task = asyncio.create_task(self._recover())

    def _on_close(self, ev) -> None:
        reason = str(getattr(getattr(ev, "reason", None), "value", getattr(ev, "reason", "")))
        logger.info("[call_control] session closed reason=%s", reason)
        self._cancel_timers()
        if reason == "error" and not self._busy():
            self._fallback_task = asyncio.create_task(self.fallback("model_error"))

    # ---------- behaviours ----------
    async def _say(self, instructions: str) -> None:
        try:
            handle = self.session.generate_reply(instructions=instructions, tool_choice="none")
            await asyncio.wait_for(asyncio.ensure_future(_await(handle)), timeout=SAY_TIMEOUT_SECONDS)
        except Exception as exc:
            logger.warning("[call_control] could not speak: %s", exc)

    def _agent_owes_a_reply(self) -> bool:
        """False when the model is already speaking or thinking, or its last turn was an answer."""
        if getattr(self.session, "agent_state", "listening") in ("speaking", "thinking"):
            return False
        try:
            items = [m for m in self.session.history.items if getattr(m, "role", None) in ("user", "assistant")]
            return not items or items[-1].role == "user"
        except Exception:
            return True  # cannot tell: recovering is the safer way to be wrong

    async def _recover(self) -> None:
        """After a recoverable model error: a short filler, then ask the model to answer again.

        Waits a moment first, because the model often recovers by itself and a second answer on top
        of its own would be worse than silence. Capped per call; past the cap the caller goes to TSO.
        """
        await asyncio.sleep(RECOVERY_SETTLE_SECONDS)
        if self._busy() or not self._agent_owes_a_reply():
            return
        if self.state.model_recoveries >= self.max_recoveries:
            logger.error("[call_control] model errors persist after %d recoveries", self.state.model_recoveries)
            await self.fallback("model_error_repeated")
            return
        self.state.model_recoveries += 1
        logger.warning("[call_control] recovering from a model error (%d/%d)", self.state.model_recoveries, self.max_recoveries)
        await self._say(prompt.say_exactly(prompt.RECOVERY_FILLER_LINE))
        try:
            self.session.generate_reply()
        except Exception as exc:
            logger.warning("[call_control] could not retry the reply: %s", exc)

    async def _wait_out_hold(self) -> bool:
        """Sleep while the caller is on hold. True if the caller came back during it."""
        while (remaining := self.state.hold_until - time.monotonic()) > 0:
            await asyncio.sleep(min(remaining, 1.0))
            if getattr(self.session, "user_state", "away") != "away":
                return True
        return False

    async def _handle_silence(self) -> None:
        while not self._busy():
            if await self._wait_out_hold():
                return
            if self.state.silence_prompts >= self.silence_reprompts:
                logger.info("[call_control] caller silent after %d reprompt(s), hanging up", self.state.silence_prompts)
                self._ending = True
                await self._say(prompt.say_exactly(prompt.SILENCE_GOODBYE_LINE))
                await self.hang_up("silence")
                return
            self.state.silence_prompts += 1
            await self._say(prompt.silence_instructions(self.state.silence_prompts, bool(self.profile and self.profile.messages.enabled)))
            await asyncio.sleep(self.silence_timeout)
            if getattr(self.session, "user_state", "away") != "away":
                return  # the caller answered

    async def _call_limit(self) -> None:
        await asyncio.sleep(self.max_call_seconds)
        if self._busy():
            return
        logger.info("[call_control] call reached %.0fs, transferring to TSO", self.max_call_seconds)
        self._ending = True
        if self._silence_task is not None:
            self._silence_task.cancel()
        self.state.end_reason = "max_duration"
        await self._say(prompt.say_exactly(prompt.max_duration_line(self.profile)))
        await self._transfer_or_hang_up("max_duration_transfer")

    async def fallback(self, reason: str) -> None:
        """The speech model is gone: no one can talk to the caller, so move them to TSO."""
        if self.state.transferring or self.state.end_reason == "transferred":
            return
        logger.error("[call_control] %s: transferring caller to TSO", reason)
        self._ending = True
        self.state.end_reason = reason
        await self._transfer_or_hang_up("fallback_transfer")

    async def _transfer_or_hang_up(self, label: str) -> None:
        if self.state.transferring or self.state.end_reason == "transferred":
            # the model's own transfer tool is already moving the caller; a second REFER could drop them
            logger.info("[call_control] %s skipped: a transfer is already in progress or done", label)
            return
        route = (self.profile.fallback_route if self.profile is not None else "tso") or ""
        if self.profile is not None and route and not self.profile.target_open(route):
            # never hand a caller to a closed team: use the after-hours route, else just end the call
            ah = self.profile.after_hours
            route = ah.route if ah.mode == "route" and self.profile.target_open(ah.route) else ""
            if not route:
                logger.warning("[call_control] %s: no open transfer target, hanging up", label)
                await self.hang_up(self.state.end_reason or label)
                return
        self.state.route, self.state.transferring, self.state.transfer_detail = route, True, ""
        self.state.handoff_reason, self.state.handoff_source = "other", "fallback"
        await asyncio.to_thread(messages.save_handoff, self.state, route=route, reason="other",
                                summary="The assistant could not continue the call", source="fallback")
        try:
            result = await tools.sip_transfer(
                tools.transfer_target(route, self.state), label, job_ctx=self.job_ctx, state=self.state,
                headers={"X-Handoff-Reason": "other"},
            )
        finally:
            self.state.transferring = False
        self.state.transfer_result = result
        if result != "transferred":
            await self.hang_up(self.state.end_reason or label)

    async def hang_up(self, reason: str) -> None:
        """Deleting the room disconnects everyone, which ends the phone call."""
        self.state.end_reason = self.state.end_reason or reason
        self._cancel_timers()
        try:
            await asyncio.wait_for(self.job_ctx.delete_room(), timeout=hangup_api_timeout())
        except asyncio.TimeoutError:
            logger.error("[call_control] hang up timed out after %.0fs", hangup_api_timeout())
        except Exception as exc:
            logger.error("[call_control] hang up failed: %s", exc)

    def _cancel_timers(self) -> None:
        current = asyncio.current_task()
        for task in (self._safety_task, self._silence_task, self._limit_task, self._recovery_task, self._goodbye_task, self._escalate_task):
            if task is not None and task is not current and not task.done():
                task.cancel()
        self.keypad._cancel_timer()

    # ---------- reporting ----------
    def summary(self) -> dict:
        s = self.state
        out = {
            "provider": s.provider,
            "room": s.room,
            "duration_s": round(time.monotonic() - s.started, 1),
            "first_audio_s": s.first_audio_s,
            "caller_id_present": s.caller_id_present,
            "verified": s.verified,
            "verified_by": s.verified_by,
            "phone_attempts": s.attempts,
            "route": s.route,
            "transfer_result": s.transfer_result,
            "transfer_detail": s.transfer_detail,
            "profile": getattr(self.profile, "id", ""),
            "tenant": s.tenant_id,
            "open_reason": s.open_reason,
            "holds": s.holds,
            "keypad_presses": s.keypad_presses,
            "keypad_entries": self.keypad.entries,
            "messages_taken": s.messages_taken,
            "faq_hits": s.faq_hits,
            "faq_misses": s.faq_misses,
            "safety_events": s.safety_events,
            "vip": s.vip,
            "overflow_from": s.overflow_from,
            "end_requests": s.end_requests,
            "escalation": s.escalation_reason,
            "handoff_reason": s.handoff_reason,
            "handoff_source": s.handoff_source,
            "silence_prompts": s.silence_prompts,
            "model_recoveries": s.model_recoveries,
            "end_reason": s.end_reason or "caller_hung_up",
            "outcome": observability.outcome_code(s),
            "guardrail_flags": sorted(set(s.guardrail_flags)),
            "injection_attempts": s.injection_attempts,
            "tone": sorted(s.tone),
            "accessibility": s.accessibility,
            "intents": list(dict.fromkeys(s.intents)),
            "actions": dict(getattr(getattr(s, "layer", None), "counts", {}) or {}),
            "sensitive_capture": s.sensitive_capture,
        }
        out.update(_latency(self.session))
        out["usage"] = _usage(self.session)
        return out

    async def finish(self, *_args) -> None:
        """Job shutdown callback: stop timers and log the call summary (never phone numbers)."""
        self._cancel_timers()
        if self._fallback_task is not None and not self._fallback_task.done():
            try:
                await asyncio.wait_for(asyncio.shield(self._fallback_task), timeout=10)
            except Exception:
                pass
        try:
            summary = self.summary()
            logger.info("[call_summary] %s", json.dumps(summary, default=str))
            if self.profile is not None and self.profile.retention.calls_days > 0:  # 7.2: one record per call, no caller words
                record = observability.build_record(self.state, summary, self._history_items())
                await asyncio.wait_for(asyncio.to_thread(observability.save_record, record), timeout=5)
                if self.state.caller_e164 and self.profile.memory.enabled:
                    import callers

                    await asyncio.to_thread(callers.remember, self.state.tenant_id, self.state.caller_e164,
                                            topic=(self.state.intents[-1] if self.state.intents else ""),
                                            open_case=self.state.open_case, outcome=record["outcome"],
                                            days=self.profile.memory.retention_days)
        except Exception as exc:
            logger.warning("[call_summary] failed: %s", type(exc).__name__)


async def _await(handle) -> None:
    await handle


def _latency(session) -> dict:
    """Average and worst end-to-end reply latency, from LiveKit's per-message metrics."""
    try:
        values = [
            m.metrics["e2e_latency"]
            for m in session.history.items
            if getattr(m, "role", None) == "assistant" and "e2e_latency" in (getattr(m, "metrics", None) or {})
        ]
    except Exception:
        values = []
    if not values:
        return {"replies_measured": 0}
    return {
        "replies_measured": len(values),
        "e2e_latency_avg_s": round(sum(values) / len(values), 3),
        "e2e_latency_max_s": round(max(values), 3),
    }


def _usage(session) -> list[dict]:
    """Token usage per model, from AgentSession.usage."""
    try:
        return [
            {k: v for k, v in u.model_dump().items() if v not in (0, 0.0, None, "")}
            for u in session.usage.model_usage
        ]
    except Exception:
        return []
