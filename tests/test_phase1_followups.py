"""Phase 1 follow-ups from the second research pass: noise model choice (1.24), turn sensitivity per
profile (1.25), filler during a slow lookup (17.9), and the silence guard while the agent speaks. Offline."""
import asyncio
import contextlib
import types

import pytest
from pydantic import ValidationError

import agent
import business_profile as bp
import tools
from tools import CallState

from test_e2e import FakeRunCtx, call, controller  # noqa: F401
from test_phase1 import dental, state_for  # noqa: F401


# ---------- 1.24 noise model ----------
@pytest.mark.parametrize("env,want", [
    ({}, "bvc"),
    ({"NOISE_MODEL": "bvc_telephony"}, "bvc_telephony"),
    ({"NOISE_MODEL": " NC "}, "nc"),
    ({"NOISE_MODEL": "off"}, "off"),
    ({"NOISE_CANCELLATION": "false", "NOISE_MODEL": "bvc_telephony"}, "off"),
])
def test_noise_model_choice(monkeypatch, env, want):
    for k in ("NOISE_MODEL", "NOISE_CANCELLATION"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert agent.noise_model() == want


def test_unknown_noise_model_is_refused_at_start(monkeypatch):
    monkeypatch.delenv("NOISE_CANCELLATION", raising=False)
    monkeypatch.setenv("NOISE_MODEL", "krisp")
    with pytest.raises(RuntimeError, match="NOISE_MODEL"):
        agent.noise_model()


@pytest.mark.parametrize("model,file_part", [("bvc", "hs.c6.f.m"), ("bvc_telephony", "inb.bvc"), ("nc", "c8.f.s")])
def test_room_options_use_the_chosen_noise_model(monkeypatch, model, file_part):
    monkeypatch.delenv("NOISE_CANCELLATION", raising=False)
    monkeypatch.setenv("NOISE_MODEL", model)
    nc = agent.build_room_options("openai").audio_input.noise_cancellation
    assert file_part in nc.options["modelPath"]


def test_noise_cancellation_off_sets_none(monkeypatch):
    monkeypatch.setenv("NOISE_MODEL", "off")
    assert not agent.build_room_options("openai").audio_input.noise_cancellation


# ---------- 1.25 turn sensitivity from the profile ----------
def with_turns(profile, **turns):
    return profile.model_copy(update={"turns": profile.turns.model_copy(update=turns)})


def test_no_sensitivity_set_leaves_provider_defaults(dental):
    for name in ("openai", "gemini", "openai-live", "nova"):
        assert agent.turn_options(name, state_for(dental)) == {}
    assert agent.turn_options("openai", None) == {}


def test_openai_eagerness_reaches_the_model_arguments(dental):
    opts = agent.turn_options("openai", state_for(with_turns(dental, openai_eagerness="low")))
    td = opts["turn_detection"]
    assert td.type == "semantic_vad" and td.eagerness == "low" and td.create_response and td.interrupt_response


def test_gemini_sensitivity_reaches_the_model_arguments(dental):
    p = with_turns(dental, gemini_start_sensitivity="low", gemini_end_sensitivity="high", gemini_silence_ms=900)
    cfg = agent.turn_options("gemini", state_for(p))["realtime_input_config"].automatic_activity_detection
    assert cfg.start_of_speech_sensitivity.name == "START_SENSITIVITY_LOW"
    assert cfg.end_of_speech_sensitivity.name == "END_SENSITIVITY_HIGH"
    assert cfg.silence_duration_ms == 900


def test_only_the_set_gemini_fields_are_sent(dental):
    cfg = agent.turn_options("gemini", state_for(with_turns(dental, gemini_silence_ms=700)))["realtime_input_config"]
    assert cfg.automatic_activity_detection.start_of_speech_sensitivity is None
    assert cfg.automatic_activity_detection.silence_duration_ms == 700


def test_sessions_build_with_sensitivity_set(monkeypatch, dental):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    p = with_turns(dental, openai_eagerness="high")

    async def build():
        return agent.build_session("openai", userdata=state_for(p))
    assert asyncio.run(build()) is not None


@pytest.mark.parametrize("bad", [{"openai_eagerness": "fast"}, {"gemini_start_sensitivity": "medium"},
                                 {"gemini_silence_ms": -1}, {"gemini_silence_ms": 99999}, {"nova_turn_detection": "max"}])
def test_bad_sensitivity_values_fail_at_load(bad):
    with pytest.raises(ValidationError):
        bp.Turns(**bad)


# ---------- 17.9 filler during a slow lookup ----------
class FillerCtx(FakeRunCtx):
    def __init__(self, state, replies):
        super().__init__(state=state)
        self.calls, self.session = [], types.SimpleNamespace(generate_reply=lambda **kw: replies.append(kw) or "handle")

    @contextlib.asynccontextmanager
    async def with_filler(self, source, *, delay=0, interval=None, max_steps=None):
        self.calls.append({"delay": delay, "interval": interval, "max_steps": max_steps, "line": source(0)})
        yield


def test_registry_lookup_runs_inside_the_filler_window(monkeypatch, dental):
    monkeypatch.delenv("FILLER_DELAY_SECONDS", raising=False)
    replies = []
    ctx = FillerCtx(state_for(dental), replies)

    async def slow_lookup(phone, registry_file=""):
        return False
    monkeypatch.setattr(tools, "is_registered", slow_lookup)
    asyncio.run(call(tools.get_registered_phone_numbers, "2125550101", ctx=ctx))
    assert ctx.calls == [{"delay": dental.limits.filler_delay_s, "interval": None, "max_steps": 1, "line": "handle"}]
    assert "Let me check that." in replies[0]["instructions"] and replies[0]["tool_choice"] == "none"


def test_filler_delay_precedence(monkeypatch, dental):
    monkeypatch.delenv("FILLER_DELAY_SECONDS", raising=False)
    assert tools.filler_delay(None) == 2.5
    p = dental.model_copy(update={"limits": dental.limits.model_copy(update={"filler_delay_s": 4.0})})
    assert tools.filler_delay(state_for(p)) == 4.0
    monkeypatch.setenv("FILLER_DELAY_SECONDS", "1.5")
    assert tools.filler_delay(state_for(p)) == 1.5


def test_a_context_without_filler_support_still_works(monkeypatch):
    async def go():
        async with tools.slow_step(FakeRunCtx(), CallState()):
            return "ok"
    assert asyncio.run(go()) == "ok"


# ---------- silence guard: never act on "away" while the agent is speaking or thinking ----------
@pytest.mark.parametrize("agent_state,acts", [("speaking", False), ("thinking", False), ("listening", True)])
def test_silence_timer_ignores_away_while_the_agent_talks(monkeypatch, agent_state, acts):
    async def scenario():
        c, session, job = controller(monkeypatch, SILENCE_TIMEOUT_SECONDS="0.2")
        session.agent_state, session.user_state = agent_state, "away"
        session.emit("user_state_changed", old_state="listening", new_state="away")
        await asyncio.sleep(0.05)
        return c, session
    c, session = asyncio.run(scenario())
    assert (c._silence_task is not None) is acts
