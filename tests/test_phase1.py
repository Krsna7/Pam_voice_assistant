"""Phase 1: business profile, hours in code, profile-driven prompt and opening, and call lifecycle
(hold, goodbye). Offline."""
import asyncio
import copy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml

import agent
import business_profile as bp
import call_control
import prompt
import tools
from tools import CallState

from test_e2e import (  # noqa: E402,F401
    FakeRunCtx, FakeSip, call, controller, job_ctx, patch_ctx, run_entrypoint, sip_participant,
)

ROOT = Path(__file__).resolve().parent.parent
NY = ZoneInfo("America/New_York")


def at(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=NY)


@pytest.fixture
def telecom():
    return bp.registry().by_id["frontier_telecom"]


@pytest.fixture
def dental():
    return bp.registry().by_id["demo_dental"]


def raw(name):
    return yaml.safe_load((ROOT / "profiles" / f"{name}.yaml").read_text())


def state_for(profile, **kw):
    return CallState(profile=profile, tenant_id=profile.tenant_id, verification_required=profile.verification.required,
                     max_attempts=profile.limits.max_phone_attempts, **kw)


# ---------- 10.1 / 4.3: profiles are validated data, found by dialed number ----------
def test_shipped_profiles_load_and_have_distinct_tenants(telecom, dental):
    assert telecom.default and not dental.default
    assert telecom.tenant_id != dental.tenant_id


def test_dialed_number_selects_the_profile_and_unknown_falls_back_to_default():
    reg = bp.registry()
    assert reg.resolve("+1 212 555 0199")[0].id == "demo_dental"
    p, matched = reg.resolve("+12125550000")
    assert p.id == "frontier_telecom" and not matched
    assert reg.resolve("")[0].id == "frontier_telecom"


def test_entrypoint_loads_a_different_profile_for_a_different_number(monkeypatch):
    ctx, session, state = run_entrypoint(
        monkeypatch, sip_participant(phone="+19999999999", trunk_number="+12125550199"))
    started_agent, _ = session.started_with
    assert state.profile.id == "demo_dental" and state.tenant_id == "brightside"
    assert "Brightside Dental" in started_agent.instructions
    assert "Frontier" not in started_agent.instructions
    names = {t.info.name for t in started_agent.tools}
    assert "get_registered_phone_numbers" not in names and "transfer_call" in names
    assert session.said[0].startswith('Start the call now. Say exactly: "This is Maya')


def test_entrypoint_default_profile_is_the_telecom_flow_unchanged(monkeypatch):
    ctx, session, state = run_entrypoint(monkeypatch, sip_participant(phone="+12125550101"))
    assert state.profile.id == "frontier_telecom" and state.verified
    assert session.said == [prompt.opening_instructions(True)]
    assert prompt.VERIFIED_GREETING in session.said[0]


def test_telecom_prompt_keeps_every_exact_line_of_the_original_script(telecom):
    text = prompt.build_instructions(False, telecom)
    for line in [
        "Please provide your phone number associated with your Frontier account",
        "Have you registered for My Premium Tech Pro recently?",
        "Is this device provided by Frontier or owned by you?",
        "Are you facing a technical or billing related issue?",
        "Please give me a moment while I connect this call with an agent.",
        "If the call is disconnected then you can directly call 1-800-921-8101",
        "In case you get disconnected during the transfer the direct number is 1-800-921-8103",
    ]:
        assert line in text


def write_profiles(tmp_path, **files):
    for name, data in files.items():
        (tmp_path / f"{name}.yaml").write_text(yaml.safe_dump(data, sort_keys=False))
    return tmp_path


def test_duplicate_number_between_profiles_is_rejected(tmp_path):
    a, b = raw("demo_dental"), raw("demo_dental")
    b["id"] = "other"
    write_profiles(tmp_path, a=a, b=b)
    with pytest.raises(bp.ProfileError, match="number already used"):
        bp.ProfileRegistry(tmp_path)


def test_two_default_profiles_are_rejected(tmp_path):
    a, b = raw("frontier_telecom"), raw("frontier_telecom")
    b["id"] = "b"
    write_profiles(tmp_path, a=a, b=b)
    with pytest.raises(bp.ProfileError, match="more than one profile is marked default"):
        bp.ProfileRegistry(tmp_path).default()


@pytest.mark.parametrize("mutate,message", [
    (lambda d: d["hours"]["weekly"].update(mon=["9-5"]), "09:00-17:00"),
    (lambda d: d["hours"]["weekly"].update(mon=["17:00-08:00"]), "end must be after start"),
    (lambda d: d["hours"].update(timezone="Mars/Base"), "Mars"),
    (lambda d: d["hours"]["weekly"].update(funday=["09:00-10:00"]), "unknown day"),
    (lambda d: d["flow"][0]["rules"][0].update(transfer="nobody"), "unknown transfer target"),
    (lambda d: d.update(fallback_route="nobody"), "fallback_route"),
    (lambda d: d["after_hours"].update(route="nobody"), "after_hours.route"),
    (lambda d: d.update(typo_field=1), "typo_field"),
    (lambda d: d["services"][0].update(locations=["nowhere"]), "unknown location"),
    (lambda d: d.update(numbers=["not a number"]), "not a valid phone number"),
])
def test_bad_profiles_are_rejected_with_a_clear_message(tmp_path, mutate, message):
    data = raw("demo_dental")
    mutate(data)
    write_profiles(tmp_path, p=data)
    with pytest.raises(bp.ProfileError, match=message):
        bp.ProfileRegistry(tmp_path)


def test_telecom_profile_that_verifies_needs_an_unverified_entry(tmp_path):
    data = raw("frontier_telecom")
    data.pop("entry_unverified")
    write_profiles(tmp_path, p=data)
    with pytest.raises(bp.ProfileError, match="entry_unverified"):
        bp.ProfileRegistry(tmp_path)


def test_real_numbers_stay_out_of_profile_files():
    for path in (ROOT / "profiles").glob("*.yaml"):
        for tgt in yaml.safe_load(path.read_text()).get("transfer_targets", {}).values():
            assert not tgt.get("number"), f"{path.name}: use number_env, not a literal number"


# ---------- 1.19 / 18.32: hours, holidays, closures, evaluated in code ----------
@pytest.mark.parametrize("when,is_open,reason", [
    (at(2026, 12, 14, 10), True, ""),            # Monday morning
    (at(2026, 12, 14, 7, 59), False, "closed_hours"),
    (at(2026, 12, 14, 17, 0), False, "closed_hours"),  # closing time itself is closed
    (at(2026, 12, 18, 12, 59), True, ""),        # Friday half day
    (at(2026, 12, 18, 13, 0), False, "closed_hours"),
    (at(2026, 12, 19, 10), False, "closed_hours"),     # Saturday
    (at(2026, 12, 25, 10), False, "holiday"),    # Christmas, a Friday
])
def test_open_status(dental, when, is_open, reason):
    s = dental.status(when)
    assert (s.open, s.reason) == (is_open, reason)


def test_holiday_name_and_next_open_are_computed(dental):
    when = at(2026, 12, 25, 10)
    s = dental.status(when)
    assert s.message == "Christmas Day"
    assert bp.describe_next_open(s, when) == "Monday at 8 AM"


@pytest.mark.parametrize("when,want", [
    (at(2026, 12, 14, 18), "tomorrow at 8 AM"),
    (at(2026, 12, 14, 6), "today at 8 AM"),
    (at(2026, 12, 18, 14), "Monday at 8 AM"),
])
def test_next_open_wording(dental, when, want):
    assert bp.describe_next_open(dental.status(when), when) == want


def test_time_zone_is_the_business_not_the_server(dental):
    # 15:00 UTC on Monday is 10:00 in New York: open. 23:00 UTC is 18:00 in New York: closed.
    assert dental.status(datetime(2026, 12, 14, 15, 0, tzinfo=ZoneInfo("UTC"))).open
    assert not dental.status(datetime(2026, 12, 14, 23, 0, tzinfo=ZoneInfo("UTC"))).open


def test_daylight_saving_day_is_handled(dental):
    # 2027-03-14 is the spring-forward Sunday; Monday the 15th still opens at 8 local.
    s = dental.status(datetime(2027, 3, 14, 12, tzinfo=NY))
    assert not s.open and bp.describe_next_open(s, datetime(2027, 3, 14, 12, tzinfo=NY)) == "tomorrow at 8 AM"


def test_closure_banner_overrides_open_hours():
    hours = bp.Hours.model_validate({
        "weekly": {"mon": ["08:00-17:00"]},
        "closures": [{"start": "2026-12-14T00:00:00", "end": "2026-12-15T00:00:00", "message": "We are closed for the storm."}],
    })
    s = bp.open_status(hours, at(2026, 12, 14, 10))
    assert (s.open, s.reason, s.message) == (False, "closure", "We are closed for the storm.")
    assert bp.open_status(hours, at(2026, 12, 21, 10)).open


def test_always_open_and_no_hours_are_open(telecom):
    assert telecom.status().open
    assert bp.open_status(bp.Hours(always_open=True), at(2026, 12, 14, 3)).open


# ---------- 17.1 / 17.5 / 6.1 / 6.2: opening lines come from the profile ----------
def test_opening_says_disclosure_then_consent_then_greeting(dental):
    line = prompt.opening_line(dental, False, now=at(2026, 12, 14, 10))
    assert line == ("This is Maya, the automated assistant for Brightside Dental. "
                    "This call may be recorded to help us serve you better. How can I help you today?")


def test_after_hours_opening_names_the_real_next_opening_time(dental):
    line = prompt.opening_line(dental, False, now=at(2026, 12, 14, 18))
    assert "closed right now and opens tomorrow at 8 AM" in line and "dental emergency" in line
    assert line.startswith("This is Maya")


def test_holiday_and_closure_use_their_own_greeting(dental):
    assert "closed today for Christmas Day" in prompt.opening_line(dental, False, now=at(2026, 12, 25, 10))


def test_telecom_opening_is_unchanged(telecom):
    assert prompt.opening_line(telecom, True) == prompt.VERIFIED_GREETING
    assert prompt.opening_line(telecom, False) == prompt.UNVERIFIED_GREETING


def test_prompt_tells_the_model_the_status_but_not_to_compute_it(dental):
    closed = prompt.build_instructions(False, dental, now=at(2026, 12, 14, 18))
    assert "CLOSED (closed hours)" in closed and "opens tomorrow at 8 AM" in closed
    assert "the only transfer available is oncall" in closed
    opened = prompt.build_instructions(False, dental, now=at(2026, 12, 14, 10))
    assert "OPEN." in opened and "CLOSED" not in opened
    assert "Today is" not in closed


# ---------- code, not the prompt, decides who can be transferred to ----------
def open_target(profile, route, always):
    p = profile.model_copy(deep=True)
    p.transfer_targets[route].hours = bp.Hours(always_open=True) if always else bp.Hours(weekly={})
    return p


def test_transfer_to_a_closed_team_is_refused_in_code(monkeypatch, patch_ctx, dental):
    monkeypatch.setenv("DEMO_DENTAL_FRONT_DESK", "+15550000009")
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant()], sip))
    ctx = FakeRunCtx(state=state_for(open_target(dental, "front_desk", False)))
    assert asyncio.run(call(tools.transfer_call, "front_desk", ctx=ctx)) == "target_closed"
    assert not sip.requests and ctx.userdata.transfer_detail == "target_closed"
    assert not ctx.userdata.transferring and not ctx.userdata.end_reason


def test_transfer_to_an_open_team_goes_to_the_profile_number(monkeypatch, patch_ctx, dental):
    monkeypatch.setenv("DEMO_DENTAL_FRONT_DESK", "+15550000009")
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant()], sip))
    ctx = FakeRunCtx(state=state_for(open_target(dental, "front_desk", True)))
    assert asyncio.run(call(tools.transfer_call, "front_desk", ctx=ctx)) == "transferred"
    assert sip.requests[0].transfer_to == "tel:+15550000009"


def test_unknown_route_and_missing_number_fail_safely(monkeypatch, patch_ctx, dental):
    monkeypatch.delenv("DEMO_DENTAL_FRONT_DESK", raising=False)
    patch_ctx(job_ctx([sip_participant()], FakeSip()))
    ctx = FakeRunCtx(state=state_for(open_target(dental, "front_desk", True)))
    assert asyncio.run(call(tools.transfer_call, "nope", ctx=ctx)) == "unknown_route"
    assert asyncio.run(call(tools.transfer_call, "front_desk", ctx=ctx)) == "error"
    assert ctx.userdata.transfer_detail == "no_target"


def test_telecom_still_refuses_transfers_until_verified(monkeypatch, patch_ctx, telecom):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant()], sip))
    ctx = FakeRunCtx(state=state_for(telecom))
    assert asyncio.run(call(tools.transfer_call, "pts", ctx=ctx)) == "not_verified"
    assert not sip.requests


def test_a_profile_may_opt_out_of_verification_but_only_by_data(monkeypatch, patch_ctx, dental):
    monkeypatch.setenv("DEMO_DENTAL_ONCALL", "+15550000008")
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant()], sip))
    ctx = FakeRunCtx(state=state_for(dental))
    assert not ctx.userdata.verified
    assert asyncio.run(call(tools.transfer_call, "oncall", ctx=ctx)) == "transferred"


def test_per_tenant_registry_file(tmp_path, monkeypatch):
    reg = tmp_path / "tenant.csv"
    reg.write_text("phone_number\n+442079460958\n")
    monkeypatch.delenv("API_BASE_URL", raising=False)
    assert asyncio.run(tools.is_registered("+442079460958", str(reg))) is True
    assert asyncio.run(tools.is_registered("2125550101", str(reg))) is False  # in the shared sample, not this tenant's


# ---------- 18.3: services and hours as code-side lookups ----------
def test_service_info_answers_from_the_catalog(dental):
    ctx = FakeRunCtx(state=state_for(dental))
    out = asyncio.run(call(tools.service_info, "teeth whitening", ctx=ctx))
    assert "45 minutes" in out and "$300" in out
    assert "Bring photo ID" in asyncio.run(call(tools.service_info, "first visit", ctx=ctx))
    assert asyncio.run(call(tools.service_info, "root canal", ctx=ctx)) == "unknown_service"


def test_business_hours_tool_reports_regular_hours(dental):
    out = asyncio.run(call(tools.business_hours, "", ctx=FakeRunCtx(state=state_for(dental))))
    assert "Mon 08:00-17:00" in out and "Sat closed" in out and ("open now" in out or "closed now" in out)
    assert asyncio.run(call(tools.business_hours, "mars", ctx=FakeRunCtx(state=state_for(dental)))) == "unknown_location"


# ---------- 17.10 / 18.38 / 12.13 / 1.22: vocabulary, pace, languages ----------
def test_glossary_language_and_pace_reach_the_prompt(dental):
    text = prompt.build_instructions(False, dental, now=at(2026, 12, 14, 10))
    assert 'Brightside: say it as "bright-side"' in text
    assert "You can speak English, Spanish" in text and "Speak English only" not in text
    assert "ask the caller to repeat or spell it" in text
    slow = dental.model_copy(deep=True)
    slow.voice.pace = "slow"
    assert "Speak slowly" in prompt.build_instructions(False, slow, now=at(2026, 12, 14, 10))


def test_objection_policy_follows_the_profile(dental):
    text = prompt.build_instructions(False, dental, now=at(2026, 12, 14, 10))
    assert "continue without recording" in text and "connect them with a person" in text
    assert "never claim to be human" in text.lower()


def test_profile_voice_beats_env_and_env_beats_default(monkeypatch, dental):
    st = state_for(dental)
    assert agent._voice(st, "openai_voice", "OPENAI_VOICE", "alloy") == "alloy"
    monkeypatch.setenv("OPENAI_VOICE", "verse")
    assert agent._voice(st, "openai_voice", "OPENAI_VOICE", "alloy") == "verse"
    st.profile = st.profile.model_copy(deep=True)
    st.profile.voice.openai_voice = "coral"
    assert agent._voice(st, "openai_voice", "OPENAI_VOICE", "alloy") == "coral"


def test_session_gets_turn_handling_from_the_profile(monkeypatch, dental):
    async def build():
        return agent.build_session("openai", userdata=state_for(dental))

    assert asyncio.run(build()) is not None


# ---------- 20.7 style policy, linted over every profile's own wording ----------
def test_profile_wording_follows_the_style_policy():
    for p in bp.registry().by_id.values():
        lines = [p.greeting.verified, p.greeting.unverified, p.greeting.after_hours, p.greeting.holiday,
                 p.greeting.closure, p.disclosure.ai_line, p.disclosure.recording_line]
        for row in p.flow:
            lines += [row.ask, row.say] + [r.say for r in row.rules] + [r.ask for r in row.rules]
        for line in filter(None, lines):
            assert "anything else" not in line.lower(), (p.id, line)
        for row in p.flow:
            assert row.ask.count("?") <= 1, (p.id, row.id)


# ---------- 20.2 hold handling, 20.5 goodbye ----------
@pytest.mark.parametrize("text,want", [
    ("hold on", True), ("Hold on one second", True), ("just a sec", True), ("let me find it", True),
    ("one moment please", True), ("Let me check my account", True),
    ("I need to hold my phone closer and then talk about my internet bill being very high", False),
    ("no", False), ("my internet is down", False), ("", False),
])
def test_hold_detection(text, want):
    assert call_control.is_hold_request(text) is want


@pytest.mark.parametrize("text,want", [
    ("bye", True), ("Okay, bye!", True), ("that's all", True), ("No that's it, thanks", True),
    ("thanks, that's all", True), ("goodbye", True), ("have a great day", True), ("I'm good", True),
    ("nothing else thanks", True), ("no", False), ("thanks", False), ("yes", False),
    ("bye the way I also need billing", False), ("that's all wrong", False), ("good, bye", True),
])
def test_goodbye_detection(text, want):
    assert call_control.is_goodbye(text) is want


def final(text):
    return dict(transcript=text, is_final=True)


def test_hold_pauses_the_silence_timers_then_resumes(monkeypatch):
    async def go():
        c, session, _ = controller(monkeypatch, SILENCE_TIMEOUT_SECONDS="0.05")
        c.hold_seconds = 0.3
        session.emit("user_input_transcribed", **final("hold on a second"))
        session.user_state = "away"
        session.emit("user_state_changed", new_state="away")
        await asyncio.sleep(0.2)
        before = list(session.said)
        await asyncio.sleep(0.5)
        return c, before, list(session.said)

    c, before, after = asyncio.run(go())
    assert before == [] and c.state.holds == 1  # nothing said during the hold
    assert after and after[0] == prompt.SILENCE_REPROMPT_INSTRUCTIONS  # then the normal check-in


def test_caller_coming_back_during_hold_cancels_the_wait(monkeypatch):
    async def go():
        c, session, _ = controller(monkeypatch, SILENCE_TIMEOUT_SECONDS="0.05")
        c.hold_seconds = 5
        session.emit("user_input_transcribed", **final("one sec"))
        session.user_state = "away"
        session.emit("user_state_changed", new_state="away")
        await asyncio.sleep(0.1)
        session.user_state = "speaking"
        session.emit("user_state_changed", new_state="speaking")
        await asyncio.sleep(1.2)
        return c, session

    c, session = asyncio.run(go())
    assert session.said == [] and c.state.silence_prompts == 0


def test_interim_transcripts_are_ignored(monkeypatch):
    async def go():
        c, session, _ = controller(monkeypatch)
        session.emit("user_input_transcribed", transcript="hold on", is_final=False)
        session.emit("user_input_transcribed", transcript="bye", is_final=False)
        await asyncio.sleep(0.1)
        return c

    c = asyncio.run(go())
    assert c.state.holds == 0 and not c.state.caller_goodbye


def test_goodbye_ends_the_call_after_the_assistant_finishes(monkeypatch):
    monkeypatch.setattr(call_control, "GOODBYE_GRACE_SECONDS", 0.05)

    async def go():
        c, session, job = controller(monkeypatch)
        session.agent_state = "speaking"
        session.emit("user_input_transcribed", **final("okay bye"))
        await asyncio.sleep(0.3)
        mid = job.deleted
        session.agent_state = "listening"
        await asyncio.sleep(0.5)
        return c, mid, job.deleted

    c, mid, deleted = asyncio.run(go())
    assert mid == 0 and deleted == 1 and c.state.end_reason == "caller_goodbye"


def test_caller_who_keeps_talking_after_bye_is_not_hung_up_on(monkeypatch):
    monkeypatch.setattr(call_control, "GOODBYE_GRACE_SECONDS", 0.3)

    async def go():
        c, session, job = controller(monkeypatch)
        session.emit("user_input_transcribed", **final("bye"))
        await asyncio.sleep(0.05)
        session.emit("user_state_changed", new_state="speaking")
        await asyncio.sleep(0.6)
        return c, job

    c, job = asyncio.run(go())
    assert job.deleted == 0 and not c.state.end_reason and not c.state.caller_goodbye


def test_no_goodbye_hangup_during_a_transfer(monkeypatch):
    monkeypatch.setattr(call_control, "GOODBYE_GRACE_SECONDS", 0.05)

    async def go():
        c, session, job = controller(monkeypatch)
        c.state.transferring = True
        session.emit("user_input_transcribed", **final("bye"))
        await asyncio.sleep(0.3)
        return job

    assert asyncio.run(go()).deleted == 0


# ---------- profile limits and fallback ----------
def test_profile_limits_apply_unless_the_environment_overrides(monkeypatch, dental):
    for k in ("SILENCE_TIMEOUT_SECONDS", "SILENCE_REPROMPTS", "MAX_CALL_SECONDS"):
        monkeypatch.delenv(k, raising=False)
    p = dental.model_copy(deep=True)
    p.limits.max_call_seconds, p.limits.silence_timeout_s, p.limits.hold_seconds = 123, 7, 33
    c = call_control.CallController(None, None, state_for(p))
    assert (c.max_call_seconds, c.silence_timeout, c.hold_seconds) == (123, 7, 33)
    monkeypatch.setenv("MAX_CALL_SECONDS", "9")
    assert call_control.CallController(None, None, state_for(p)).max_call_seconds == 9


def test_fallback_goes_to_the_profiles_route_not_a_hard_coded_tso(monkeypatch, dental):
    monkeypatch.setenv("DEMO_DENTAL_FRONT_DESK", "+15550000009")
    sip = FakeSip()

    async def go():
        c, session, job = controller(monkeypatch, sip=sip)
        c.profile = c.state.profile = open_target(dental, "front_desk", True)
        await c.fallback("model_error")
        return c

    asyncio.run(go())
    assert sip.requests[0].transfer_to == "tel:+15550000009"


def test_fallback_never_sends_a_caller_to_a_closed_team(monkeypatch, dental):
    monkeypatch.setenv("DEMO_DENTAL_FRONT_DESK", "+15550000009")
    monkeypatch.setenv("DEMO_DENTAL_ONCALL", "+15550000008")
    sip = FakeSip()

    async def go():
        c, session, job = controller(monkeypatch, sip=sip)
        p = open_target(dental, "front_desk", False)
        c.profile = c.state.profile = p
        await c.fallback("model_error")
        return job

    asyncio.run(go())
    assert [r.transfer_to for r in sip.requests] == ["tel:+15550000008"]  # the after-hours route


def test_max_duration_line_names_the_fallback_team(telecom, dental, monkeypatch):
    monkeypatch.delenv("TSO_DIRECT_NUMBER", raising=False)
    assert "a technical support agent" in prompt.max_duration_line(telecom) and "1-800-921-8102" in prompt.max_duration_line(telecom)
    assert "the front desk" in prompt.max_duration_line(dental)


def test_summary_carries_profile_and_tenant(monkeypatch, dental):
    c, _, _ = controller(monkeypatch)
    c.profile = c.state.profile = dental
    c.state.tenant_id = dental.tenant_id
    s = c.summary()
    assert s["profile"] == "demo_dental" and s["tenant"] == "brightside" and "holds" in s
