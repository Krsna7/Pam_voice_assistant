"""The outbound call itself: its tools, and the glue between a LiveKit job and the campaign engine (Phase 7).

An outbound job carries metadata `{"outbound": {"campaign": id, "contact": id}}`. The worker loads the campaign state
from `data/outbound/`, builds the opening, and records the result. The pieces that need a live network are `LiveKitDialer`
and `entrypoint`; both are only exercised here with fakes.
"""
from __future__ import annotations

import json
import logging
import os
import time

from livekit.agents import RunContext, function_tool

import outbound
from tools import _state

logger = logging.getLogger("phone-assistant")


@function_tool
async def opt_out(ctx: RunContext) -> str:
    """The person asked not to be called again. Call this at once, then say it will not happen and end the call politely."""
    state = _state(ctx)
    call = getattr(state, "outbound", None)
    if call is None:
        return "not_outbound"
    ok = call["dnc"].add(call["contact"].phone)
    call["contact"].status, call["contact"].outcome = "opted_out", "opted_out"
    state.outcome = "opted_out"
    logger.info("[outbound] opt-out recorded (saved=%s)", ok)
    return "recorded" if ok else "could_not_save: say you will pass it on, and tell a person"


@function_tool
async def callback_later(ctx: RunContext, when: str) -> str:
    """The person asked for another time. `when` is what they said ("tomorrow after 5")."""
    state = _state(ctx)
    call = getattr(state, "outbound", None)
    if call is None:
        return "not_outbound"
    call["contact"].vars["callback_request"] = str(when)[:60]
    call["contact"].outcome = "callback_requested"
    return "noted"


@function_tool
async def record_survey_answer(ctx: RunContext, question_id: str, answer: str) -> str:
    """Save one survey answer exactly as given (a number from one to five, or a short comment)."""
    state = _state(ctx)
    call = getattr(state, "outbound", None)
    store = call["survey"] if call else None
    if store is None:
        return "not_a_survey"
    p = state.profile
    q = next((x for x in p.survey.questions if x["id"] == question_id), None)
    if q is None:
        return "unknown_question"
    value = str(answer).strip()[:300]
    if q.get("kind") == "score":
        digits = [c for c in value if c.isdigit()]
        if not digits or not 1 <= int(digits[0]) <= 5:
            return "invalid: ask for a number from one to five"
        value = digits[0]
    store.setdefault("answers", {})[question_id] = value
    return "saved"


@function_tool
async def hang_up_machine(ctx: RunContext, kind: str) -> str:
    """You reached an answering machine or a call screener. kind: machine or screener. Returns the message to leave, if any."""
    state = _state(ctx)
    call = getattr(state, "outbound", None)
    if call is None:
        return "not_outbound"
    text = outbound.voicemail_text(call["campaign"], call["contact"])
    call["contact"].outcome = "voicemail" if kind == "machine" else "screener"
    return f"leave exactly this, then end the call: {text}" if text else "end the call now without leaving a message"


OUTBOUND_TOOLS = [opt_out, callback_later, record_survey_answer, hang_up_machine]


class LiveKitDialer:
    """Places the call through LiveKit SIP and dispatches the agent. Not yet run against a live trunk."""

    def __init__(self, lkapi, trunk_id: str, agent_name: str) -> None:
        self.api, self.trunk_id, self.agent_name = lkapi, trunk_id, agent_name

    async def place(self, campaign_id: str, contact, *, from_number: str) -> str:
        from livekit import api

        room = f"out-{campaign_id}-{contact.id}-{int(time.time())}"
        meta = json.dumps({"outbound": {"campaign": campaign_id, "contact": contact.id}})
        await self.api.agent_dispatch.create_dispatch(api.CreateAgentDispatchRequest(agent_name=self.agent_name, room=room, metadata=meta))
        await self.api.sip.create_sip_participant(api.CreateSIPParticipantRequest(
            sip_trunk_id=self.trunk_id, sip_call_to=contact.phone, room_name=room, participant_identity=f"callee-{contact.id}",
            participant_name="callee", wait_until_answered=True, krisp_enabled=True,
            **({"sip_number": from_number} if from_number else {})))
        return room


def prepare(meta: dict, profiles=None):
    """Everything an outbound call needs, decided in code before anyone speaks. Returns (campaign, contact, state, why_not).

    `why_not` is "" to go ahead, else dnc | window | missing. The checks run again here, at answer time, because a
    number may have opted out or the window may have closed since the call was queued."""
    from datetime import datetime, timezone

    import ivr as ivr_mod
    from tools import CallState

    info = (meta or {}).get("outbound") or {}
    camp = outbound.load_campaign(str(info.get("campaign", "")), profiles)
    contact = next((c for c in (camp.contacts if camp else []) if c.id == info.get("contact")), None)
    if camp is None or contact is None:
        return None, None, None, "missing"
    dnc = outbound.Dnc(camp.cfg.dnc_file or None)
    if dnc.contains(contact.phone) or contact.status in ("opted_out", "dnc"):
        return camp, contact, None, "dnc"
    if not outbound.in_window(camp.cfg, contact, datetime.now(timezone.utc)):
        return camp, contact, None, "window"
    state = CallState(profile=camp.profile, tenant_id=camp.profile.tenant_id, verification_required=False, room=str(info.get("room", "")))
    state.verified = False
    state.outbound = {"campaign": camp, "contact": contact, "dnc": dnc, "survey": {}}
    if camp.cfg.ivr:
        state.ivr = ivr_mod.IvrWatch()
    return camp, contact, state, ""


def outbound_tools(profile) -> list:
    out = [opt_out, callback_later, hang_up_machine]
    if profile.survey.enabled:
        out.append(record_survey_answer)
    if profile.outbound.ivr:
        import ivr as ivr_mod

        out.append(ivr_mod.press_keys)
    return out


async def run(ctx, meta: dict) -> None:
    """The entrypoint for an outbound job. Not exercised against a live trunk."""
    import agent as agent_mod
    from livekit.agents import Agent

    from call_control import CallController

    camp, contact, state, why = prepare(meta)
    if why:
        logger.info("[outbound] call not made: %s", why)  # never the number
        return
    state.provider = agent_mod.provider()
    state.room = getattr(ctx.room, "name", "")
    controller = CallController(None, ctx, state)
    ctx.add_shutdown_callback(controller.finish)
    callee = await ctx.wait_for_participant()
    state.room_obj = ctx.room
    session = agent_mod.build_session(state.provider, userdata=state)
    controller.session = session
    controller.attach()
    agent = Agent(instructions=outbound.outbound_instructions(camp, contact), tools=outbound_tools(camp.profile))
    await session.start(room=ctx.room, agent=agent, room_options=agent_mod.build_room_options(state.provider, participant_identity=callee.identity))
    controller.start()
    session.generate_reply(instructions="Begin the call now, following your instructions: say who you are and that you are an automated assistant.")
    session.on("user_input_transcribed", lambda ev: _heard(controller, state, ev))
    ctx.add_shutdown_callback(lambda *_: _finish(state))


def _heard(controller, state, ev) -> None:
    text = getattr(ev, "transcript", "")
    if not getattr(ev, "is_final", True):
        return
    call = state.outbound
    if outbound.is_opt_out(text):  # code, not the model, records the opt-out the moment it is heard
        call["dnc"].add(call["contact"].phone)
        call["contact"].status, call["contact"].outcome = "opted_out", "opted_out"
    watch = getattr(state, "ivr", None)
    if watch is not None and watch.heard(text) == "loop":
        state.end_reason = "ivr_loop"


async def _finish(state) -> None:
    call = state.outbound
    contact = call["contact"]
    if contact.status == "pending":
        contact.status = "done" if contact.outcome in ("", "callback_requested") else contact.status
    outbound.save_campaign(call["campaign"])
