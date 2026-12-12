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
import time

import prompt
import tools
from tools import CallState

logger = logging.getLogger("phone-assistant")

SAY_TIMEOUT_SECONDS = 20.0


def silence_timeout() -> float:
    return float(os.getenv("SILENCE_TIMEOUT_SECONDS", "10"))


class CallController:
    def __init__(self, session, job_ctx, state: CallState) -> None:
        self.session, self.job_ctx, self.state = session, job_ctx, state
        self.silence_reprompts = int(os.getenv("SILENCE_REPROMPTS", "1"))
        self.silence_timeout = silence_timeout()
        self.max_call_seconds = float(os.getenv("MAX_CALL_SECONDS", "600"))
        self._silence_task: asyncio.Task | None = None
        self._limit_task: asyncio.Task | None = None
        self._fallback_task: asyncio.Task | None = None
        self._ending = False

    # ---------- wiring ----------
    def attach(self) -> None:
        """Register session listeners. Call before session.start."""
        self.session.on("user_state_changed", self._on_user_state)
        self.session.on("agent_state_changed", self._on_agent_state)
        self.session.on("close", self._on_close)
        self.session.on(
            "error",
            lambda ev: logger.error(
                "session error from %s: %s", type(getattr(ev, "source", None)).__name__, getattr(ev, "error", ev)
            ),
        )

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

    def _on_user_state(self, ev) -> None:
        if ev.new_state == "away":
            if not self._busy() and (self._silence_task is None or self._silence_task.done()):
                self._silence_task = asyncio.create_task(self._handle_silence())
        elif ev.new_state == "speaking":
            self.state.silence_prompts = 0
            if self._silence_task is not None and not self._silence_task.done():
                self._silence_task.cancel()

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

    async def _handle_silence(self) -> None:
        while not self._busy():
            if self.state.silence_prompts >= self.silence_reprompts:
                logger.info("[call_control] caller silent after %d reprompt(s), hanging up", self.state.silence_prompts)
                self._ending = True
                await self._say(prompt.say_exactly(prompt.SILENCE_GOODBYE_LINE))
                await self.hang_up("silence")
                return
            self.state.silence_prompts += 1
            await self._say(prompt.SILENCE_REPROMPT_INSTRUCTIONS)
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
        await self._say(prompt.say_exactly(prompt.max_duration_line()))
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
        self.state.route, self.state.transferring = "tso", True
        try:
            result = await tools.sip_transfer(tools.transfer_target("tso"), label, job_ctx=self.job_ctx)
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
            await self.job_ctx.delete_room()
        except Exception as exc:
            logger.error("[call_control] hang up failed: %s", exc)

    def _cancel_timers(self) -> None:
        current = asyncio.current_task()
        for task in (self._silence_task, self._limit_task):
            if task is not None and task is not current and not task.done():
                task.cancel()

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
            "silence_prompts": s.silence_prompts,
            "end_reason": s.end_reason or "caller_hung_up",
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
            logger.info("[call_summary] %s", json.dumps(self.summary(), default=str))
        except Exception as exc:
            logger.warning("[call_summary] failed: %s", exc)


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
