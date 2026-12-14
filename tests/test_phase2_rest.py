"""Rest of Phase 2 that can be built and checked offline: second-model fallback (1.13), overflow (17.3), priority callers
(18.31), end-call in any language (20.26), screen pop and transcript for the person taking a transfer (14.2, 14.3),
and the wording audit (17.12). Offline."""
import asyncio
import json
from pathlib import Path
import types

import pytest
from pydantic import ValidationError

import agent
import business_profile as bp
import messages
import prompt
import tools
from livekit import api
from test_e2e import FakeJob, FakeRunCtx, FakeSip, patch_ctx, sip_participant  # noqa: F401
from test_phase1 import dental, state_for, telecom  # noqa: F401
from test_phase2 import make, open_profile, run, settle, stored, transcript


# ---------- 1.13 second-model fallback ----------
def test_no_fallback_provider_means_the_plain_model(monkeypatch):
    monkeypatch.delenv("FALLBACK_PROVIDER", raising=False)
    assert agent.fallback_provider("openai") == ""


def test_fallback_provider_is_validated_and_never_the_same_as_the_main_one(monkeypatch):
    monkeypatch.setenv("FALLBACK_PROVIDER", "openai")
    assert agent.fallback_provider("openai") == ""
    monkeypatch.setenv("FALLBACK_PROVIDER", "gemini")
    assert agent.fallback_provider("openai") == "gemini"
    monkeypatch.setenv("FALLBACK_PROVIDER", "nope")
    with pytest.raises(RuntimeError):
        agent.fallback_provider("openai")


def test_models_that_cannot_be_combined_leave_the_call_on_the_main_model(monkeypatch, caplog):
    monkeypatch.setenv("FALLBACK_PROVIDER", "gemini")
    primary = object()
    made = []

    def fake_make(name, userdata=None):
        made.append(name)
        return primary if name == "openai" else object()  # plain objects are not RealtimeModels: the adapter refuses them

    monkeypatch.setattr(agent, "_make_llm", fake_make)
    with caplog.at_level("WARNING"):
        assert agent.build_llm("openai") is primary
    assert made == ["openai", "gemini"] and "continuing without a second model" in caplog.text


def test_a_broken_second_model_never_stops_the_call(monkeypatch):
    monkeypatch.setenv("FALLBACK_PROVIDER", "gemini")
    primary = object()

    def fake_make(name, userdata=None):
        if name == "gemini":
            raise RuntimeError("no key")
        return primary

    monkeypatch.setattr(agent, "_make_llm", fake_make)
    assert agent.build_llm("openai") is primary


def test_real_models_combine_into_the_framework_adapter(monkeypatch):
    monkeypatch.setenv("FALLBACK_PROVIDER", "gemini")
    llm = agent.build_llm("openai")
    # either the framework's adapter, or (if the two models disagree on capabilities) the main model alone
    assert type(llm).__name__ in ("RealtimeModelFallbackAdapter", "RealtimeModel")


# ---------- 17.3 overflow ----------
def with_overflow(dental, front_closed=True):
    p = open_profile(dental)
    p.transfer_targets["front_desk"].overflow = "oncall"
    if front_closed:
        p.transfer_targets["front_desk"].hours = bp.Hours(weekly={}, always_open=False)
    return p


def test_a_closed_target_uses_its_overflow(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, with_overflow(dental), verified=True, sip=sip)
    assert run(c.keypad.press("1")) == "transferred"
    assert sip.requests[0].transfer_to.endswith("5550000008") and state.overflow_from == "front_desk"
    assert stored(tmp_path)[0]["overflow_from"] == "front_desk"


def test_a_closed_target_with_a_closed_overflow_is_refused(monkeypatch, patch_ctx, dental):
    p = with_overflow(dental)
    p.transfer_targets["oncall"].hours = bp.Hours(weekly={}, always_open=False)
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=True, sip=sip)
    assert run(c.keypad.press("1")) == "target_closed" and sip.requests == []


def test_a_refused_transfer_tries_the_overflow_once(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))

    class FailsOnce(FakeSip):
        async def transfer_sip_participant(self, req):
            self.requests.append(req)
            if len(self.requests) == 1:
                raise RuntimeError("boom")

    sip = FailsOnce()
    p = with_overflow(dental, front_closed=False)
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=True, sip=sip)
    assert run(c.keypad.press("1")) == "transferred"
    assert len(sip.requests) == 2 and sip.requests[1].transfer_to.endswith("5550000008")
    assert state.overflow_from == "front_desk"


def test_overflow_must_be_another_target(dental):
    for bad in ("nowhere", "front_desk"):
        data = dental.model_dump()
        data["transfer_targets"]["front_desk"]["overflow"] = bad
        with pytest.raises(ValidationError):
            bp.BusinessProfile(**data)


# ---------- 18.31 priority callers ----------
def vip_profile(dental, **kw):
    return dental.model_copy(update={"vip": bp.Vip(numbers=["+12125550177"], route="oncall", line="Greet warmly.", **kw)})


def test_a_priority_caller_is_found_by_caller_id_only(dental, monkeypatch):
    p = vip_profile(dental)
    assert tools.is_vip(p, sip_participant(phone="+12125550177"))
    assert tools.is_vip(p, sip_participant(phone="(212) 555-0177"))
    assert not tools.is_vip(p, sip_participant(phone="+12125550100"))
    assert not tools.is_vip(dental, sip_participant(phone="+12125550177"))  # no list, nobody is a priority caller
    monkeypatch.setenv("VIP_TEST_NUMBERS", "+12125550188, +12125550199")
    q = dental.model_copy(update={"vip": bp.Vip(numbers_env="VIP_TEST_NUMBERS")})
    assert tools.is_vip(q, sip_participant(phone="+12125550188"))


def test_the_vip_route_must_exist(dental):
    data = dental.model_dump()
    data["vip"] = {"numbers": ["+12125550177"], "route": "nowhere"}
    with pytest.raises(ValidationError):
        bp.BusinessProfile(**data)


def test_a_priority_caller_asking_for_a_person_goes_to_the_vip_route(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(vip_profile(dental)), verified=True, sip=sip)
    state.vip = True

    async def go():
        transcript(c, "let me talk to a person")
        await settle(0.3)
    run(go())
    assert len(sip.requests) == 1 and sip.requests[0].transfer_to.endswith("5550000008")
    assert stored(tmp_path)[0]["vip"] is True


def test_priority_does_not_skip_verification(monkeypatch, patch_ctx, telecom):
    p = open_profile(telecom).model_copy(update={"vip": bp.Vip(numbers=["+12125550177"], route="pts")})
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=False, sip=sip)
    state.vip = True

    async def go():
        transcript(c, "let me talk to a person")
        await settle(0.3)
    run(go())
    assert sip.requests == [] and state.escalation_pending  # the gate stands: finish verifying first


def test_the_prompt_mentions_a_priority_caller_only_when_there_is_one(dental):
    p = vip_profile(dental)
    assert "Priority caller" in prompt.build_instructions(True, p, None, vip=True)
    assert "Priority caller" not in prompt.build_instructions(True, p, None, vip=False)


# ---------- 20.26 end the call, in any language ----------
def end_ctx(profile, **kw):
    return FakeRunCtx(state=state_for(profile, **kw))


def test_end_call_is_only_offered_when_the_profile_allows_it(dental, telecom):
    assert tools.end_call in tools.tools_for(dental) and tools.end_call not in tools.tools_for(telecom)
    assert "end_call()" in prompt.build_instructions(True, dental, None)
    assert "end_call()" not in prompt.build_instructions(True, telecom, None)


@pytest.mark.parametrize("setup,expect", [
    ({"transferring": True}, "a transfer is in progress"),
    ({"end_reason": "transferred"}, "a transfer is in progress"),
    ({"safety_events": 1}, "may be in danger"),
])
def test_end_call_is_refused_when_the_call_must_not_end(dental, setup, expect):
    ctx = end_ctx(dental, **setup)
    ctx.userdata.end_call_cb = lambda: pytest.fail("must not end")
    assert expect in run(tools.end_call._func(ctx))


def test_end_call_is_refused_during_a_hold(dental):
    import time
    ctx = end_ctx(dental)
    ctx.userdata.hold_until = time.monotonic() + 30
    ctx.userdata.end_call_cb = lambda: pytest.fail("must not end")
    assert "hold" in run(tools.end_call._func(ctx))


def test_end_call_lets_the_goodbye_finish_then_ends_the_call(monkeypatch, patch_ctx, dental):
    monkeypatch.setattr("call_control.GOODBYE_GRACE_SECONDS", 0.01)
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=FakeSip())
    session.agent_state = "listening"
    ctx = FakeRunCtx(state=state)

    async def go():
        assert (await tools.end_call._func(ctx)).startswith("ok")
        await settle(0.3)
    run(go())
    assert job.deleted == 1 and state.end_reason == "caller_goodbye" and state.end_requests == 1


def test_a_hold_that_starts_after_end_call_stops_the_ending(monkeypatch, patch_ctx, dental):
    import time
    monkeypatch.setattr("call_control.GOODBYE_GRACE_SECONDS", 0.05)
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=FakeSip())
    session.agent_state = "listening"

    async def go():
        c.request_end()
        state.hold_until = time.monotonic() + 30
        await settle(0.3)
    run(go())
    assert job.deleted == 0


# ---------- 14.2 / 14.3 what the person taking the call sees ----------
@pytest.mark.parametrize("text,masked", [
    ("my card is 4111 1111 1111 1111", "[number]"), ("call 212-555-0177 please", "[number]"),
    ("email me at sam.lee@example.com", "[email]"), ("my pin is 123456", "[number]"), ("I am 42 years old", "42"),
])
def test_transcripts_mask_long_numbers_and_emails(text, masked):
    out = messages.redact(text)
    assert masked in out and "4111" not in out and "0177" not in out and "example.com" not in out


def history(*turns):
    return types.SimpleNamespace(items=[types.SimpleNamespace(role=r, text_content=t) for r, t in turns])


def test_the_handoff_record_has_a_screen_pop_and_no_transcript_by_default(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=FakeSip())
    session.history = history(("user", "my number is 2125550177"))
    state.faq_hits = 2
    run(c.keypad.press("1"))
    rec = stored(tmp_path)[0]
    assert rec["faq_hits"] == 2 and rec["verified"] is True and "transcript" not in rec


def test_the_transcript_is_attached_masked_when_the_profile_asks(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    p = open_profile(dental).model_copy(update={"handoff": bp.Handoff(include_transcript=True, transcript_turns=2)})
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=True, sip=FakeSip())
    session.history = history(("user", "hi"), ("assistant", "How can I help?"), ("user", "my card is 4111 1111 1111 1111"))
    run(c.keypad.press("1"))
    rec = stored(tmp_path)[0]
    assert [t["role"] for t in rec["transcript"]] == ["assistant", "user"]
    assert "4111" not in json.dumps(rec) and "[number]" in rec["transcript"][1]["text"]


# ---------- 17.12 wording audit ----------
BANNED = ("anything else", "is there anything", "how may i help", "how can i assist", "your call is important")


def _spoken_lines():
    lines = [v for k, v in vars(prompt).items() if k.endswith("_LINE") and isinstance(v, str)]
    for path in ("profiles/frontier_telecom.yaml", "profiles/demo_dental.yaml"):
        p = bp.load_profile_file(Path(path))
        lines += [p.escalation.line, p.greeting.verified, p.greeting.unverified, p.greeting.after_hours]
        lines += [t.announce for t in p.transfer_targets.values()]
    return [x for x in lines if x]


def test_spoken_lines_have_no_reflexive_stock_phrases():
    lines = _spoken_lines()
    assert len(lines) >= 8
    for line in lines:
        assert not any(b in line.lower() for b in BANNED), line


def test_spoken_lines_are_not_menu_style_lists():
    for line in _spoken_lines():
        assert "press 1" not in line.lower() and "for sales" not in line.lower(), line
