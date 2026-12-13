"""Phase 2 (first slice): the router shared by keypad, speech and escalation; keypad menu and number entry;
message taking; handoff records; the transfer allow-list; escalation rules. Offline."""
import asyncio
import json
import logging
import types
from pathlib import Path

import pytest
from pydantic import ValidationError

import business_profile as bp
import call_control
import escalation
import keypad
import messages
import prompt
import tools
from tools import CallState

from test_e2e import FakeHandle, FakeJob, FakeRunCtx, FakeSession, FakeSip, call, patch_ctx, sip_participant  # noqa: F401
from test_phase1 import dental, raw, state_for, telecom  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


# ---------- helpers ----------
class Session2(FakeSession):
    """Records every instruction given to the model, with or without a tool choice."""

    def __init__(self):
        super().__init__()
        self.told, self.agent_state = [], "listening"

    def generate_reply(self, instructions=None, tool_choice=None, **kw):
        self.told.append(instructions)
        return FakeHandle()


def open_profile(profile, **extra):
    """A copy of the profile whose transfer targets are always open, so a test does not depend on the clock."""
    p = profile.model_copy(deep=True)
    for t in p.transfer_targets.values():
        t.hours = bp.Hours(always_open=True, weekly={})
    return p.model_copy(update=extra) if extra else p


def make(monkeypatch, patch_ctx, profile, *, verified=False, attempts=0, sip=None, **env):
    for k, v in {"SILENCE_TIMEOUT_SECONDS": "5", "MAX_CALL_SECONDS": "60", "TRANSFER_PLAYOUT_TIMEOUT": "0.1",
                 "DEMO_DENTAL_FRONT_DESK": "+15550000009", "DEMO_DENTAL_ONCALL": "+15550000008",
                 "TRANSFER_TO_TSO": "+15550000002", "TRANSFER_TO_PTS": "+15550000001",
                 "TRANSFER_TO_BILLING": "+15550000003", "REGISTERED_NUMBERS_FILE": "data/registered_numbers.sample.csv",
                 **env}.items():
        monkeypatch.setenv(k, v)
    state = state_for(profile, provider="nova", room="call-test", verified=verified, attempts=attempts)
    session, job = Session2(), FakeJob(sip)
    patch_ctx(job)
    c = call_control.CallController(session, job, state)
    c.attach()
    return c, session, job, state


NO_DEBOUNCE = bp.Keypad(number_entry=True, debounce_s=0)


def run(coro):
    return asyncio.run(coro)


async def settle(t=0.05):
    await asyncio.sleep(t)


def transcript(c, text):
    c._on_transcript(types.SimpleNamespace(transcript=text, is_final=True))


# ---------- escalation classifier (14.4, 17.13) ----------
@pytest.mark.parametrize("text", [
    "I want to talk to a real person", "let me speak to a human", "can I speak to a manager", "get me a supervisor",
    "I need a representative", "representative", "operator", "just give me a live person please",
])
def test_asking_for_a_person_is_flagged(text):
    assert escalation.HUMAN_REQUEST in escalation.classify(text)


@pytest.mark.parametrize("text", [
    "I'd like to speak to someone about my bill", "I am a person with a billing question", "my human resources office",
    "what is your name", "the agent said it would be fixed", "",
])
def test_ordinary_talk_is_not_an_escalation(text):
    assert escalation.classify(text) == set()


@pytest.mark.parametrize("text,flag", [
    ("this is ridiculous", escalation.ANGER), ("you are useless", escalation.ANGER), ("what a waste of my time", escalation.ANGER),
    ("I don't understand", escalation.CONFUSION), ("that's not what I asked", escalation.CONFUSION), ("no no no", escalation.CONFUSION),
])
def test_anger_and_confusion_are_flagged(text, flag):
    assert flag in escalation.classify(text)


def test_sensitive_terms_come_from_the_profile():
    assert escalation.SENSITIVE in escalation.classify("I want to make a legal complaint", ["legal complaint"])
    assert escalation.SENSITIVE not in escalation.classify("I want to make a complaint", ["legal complaint"])


def test_decide_follows_the_profile_rules():
    rules = bp.Escalation()
    assert escalation.decide({escalation.HUMAN_REQUEST}, 0, rules) == "requested"
    assert escalation.decide({escalation.ANGER}, 0, rules) == "frustrated"
    assert escalation.decide({escalation.CONFUSION}, 1, rules) == ""
    assert escalation.decide({escalation.CONFUSION}, 2, rules) == "failed_twice"
    assert escalation.decide({escalation.SENSITIVE}, 0, rules) == "sensitive"
    off = bp.Escalation(on_human_request=False, on_anger=False, confused_limit=0)
    assert escalation.decide({escalation.HUMAN_REQUEST, escalation.ANGER, escalation.CONFUSION}, 5, off) == ""


# ---------- profile validation ----------
def test_new_profile_sections_are_validated():
    base = raw("demo_dental")
    for change in ({"keypad": {"menu": {"1": "nowhere"}}}, {"keypad": {"menu": {"12": "front_desk"}}},
                   {"keypad": {"menu": {"x": "front_desk"}}}, {"escalation": {"route": "nowhere"}},
                   {"after_hours": {"mode": "message"}, "messages": {"enabled": False}},
                   {"keypad": {"debounce_s": -1}}, {"escalation": {"confused_limit": -1}}):
        with pytest.raises((ValidationError, ValueError)):
            bp.BusinessProfile(**{**base, **change})
    ok = bp.BusinessProfile(**{**base, "after_hours": {"mode": "message"}, "messages": {"enabled": True}})
    assert ok.after_hours.mode == "message"


def test_shipped_profiles_use_the_new_sections(dental, telecom):
    assert dental.keypad.menu == {"1": "front_desk"} and dental.messages.enabled
    assert telecom.keypad.number_entry and not telecom.keypad.menu and not telecom.messages.enabled


def test_prompt_mentions_keypad_and_messages_only_when_configured(dental, telecom):
    d, t = prompt.build_instructions(True, dental), prompt.build_instructions(False, telecom)
    assert "take_message" in d and "Menu keys: 1 for" in d
    assert "take_message" not in t and "type their phone number on the keypad" in t and "Menu keys" not in t


def test_take_message_tool_only_when_enabled(dental, telecom):
    assert tools.take_message in tools.tools_for(dental)
    assert tools.take_message not in tools.tools_for(telecom)


# ---------- message taking (1.18, 1.16) ----------
def stored(tmp_path, tenant="brightside"):
    f = tmp_path / f"{tenant}.jsonl"
    return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []


def test_message_is_on_disk_before_it_is_reported_saved(monkeypatch, tmp_path, dental):
    monkeypatch.setenv("MESSAGES_DIR", str(tmp_path))
    state = state_for(dental)
    seen = {}
    real = messages.save_message

    def spy(*a, **kw):
        out = real(*a, **kw)
        seen["rows_when_written"] = len(stored(tmp_path))
        return out
    monkeypatch.setattr(messages, "save_message", spy)
    result = run(call(tools.take_message, "Sam Lee", "Please call me about my crown", "2125550177",
                      ctx=FakeRunCtx(state=state)))
    assert result == "saved" and seen["rows_when_written"] == 1 and state.messages_taken == 1
    rec = stored(tmp_path)[0]
    assert rec["name"] == "Sam Lee" and rec["callback_number"] == "+12125550177" and rec["status"] == "new"
    assert rec["tenant"] == "brightside" and rec["message"].startswith("Please call me")


def test_message_without_text_or_with_a_bad_number_is_not_saved(monkeypatch, tmp_path, dental):
    monkeypatch.setenv("MESSAGES_DIR", str(tmp_path))
    ctx = FakeRunCtx(state=state_for(dental))
    assert run(call(tools.take_message, "Sam", "  ", "", ctx=ctx)) == "need_message"
    assert run(call(tools.take_message, "Sam", "hello", "12", ctx=ctx)) == "invalid_number"
    assert stored(tmp_path) == [] and ctx.userdata.messages_taken == 0


def test_message_without_a_callback_number_is_still_taken(monkeypatch, tmp_path, dental):
    monkeypatch.setenv("MESSAGES_DIR", str(tmp_path))
    assert run(call(tools.take_message, "Sam", "Running late", "", ctx=FakeRunCtx(state=state_for(dental)))) == "saved"
    assert stored(tmp_path)[0]["callback_number"] == ""


def test_a_failed_write_is_reported_and_never_counted(monkeypatch, tmp_path, dental, caplog):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("MESSAGES_DIR", str(blocker / "sub"))  # a directory cannot be created under a file
    ctx = FakeRunCtx(state=state_for(dental))
    with caplog.at_level(logging.INFO):
        result = run(call(tools.take_message, "Sam", "secret toothache details", "2125550177", ctx=ctx))
    assert result == "not_saved" and ctx.userdata.messages_taken == 0
    assert "secret toothache" not in caplog.text and "2125550177" not in caplog.text


def test_message_content_is_never_logged(monkeypatch, tmp_path, dental, caplog):
    monkeypatch.setenv("MESSAGES_DIR", str(tmp_path))
    with caplog.at_level(logging.DEBUG):
        run(call(tools.take_message, "Sam Lee", "my crown fell out, swelling", "2125550177",
                 ctx=FakeRunCtx(state=state_for(dental))))
    assert "crown" not in caplog.text and "2125550177" not in caplog.text and "Sam" not in caplog.text


def test_message_files_are_per_tenant(monkeypatch, tmp_path, dental):
    monkeypatch.setenv("MESSAGES_DIR", str(tmp_path))
    other = dental.model_copy(update={"tenant_id": "Other Co!"})
    run(call(tools.take_message, "A", "one", "", ctx=FakeRunCtx(state=state_for(dental))))
    run(call(tools.take_message, "B", "two", "", ctx=FakeRunCtx(state=state_for(other))))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["brightside.jsonl", "other_co_.jsonl"]


# ---------- handoff record and reason (14.1, 14.5) ----------
def test_transfer_records_reason_summary_and_sends_a_reason_header(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)
    ctx = FakeRunCtx(state=state)
    out = run(call(tools.transfer_call, "front_desk", "failed_twice", "Wants to move Tuesday's visit " + "x" * 400, ctx=ctx))
    assert out == "transferred" and state.handoff_reason == "failed_twice" and state.handoff_source == "speech"
    assert sip.requests[0].headers == {"X-Handoff-Reason": "failed_twice"}
    rec = stored(tmp_path)[0]
    assert rec["route"] == "front_desk" and rec["reason"] == "failed_twice" and rec["source"] == "speech"
    assert len(rec["summary"]) == messages.MAX_SUMMARY and rec["verified"] is True


def test_an_unknown_reason_is_stored_as_other_and_none_means_requested(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True)
    run(call(tools.transfer_call, "front_desk", "because i said so", "", ctx=FakeRunCtx(state=state)))
    assert state.handoff_reason == "other"
    c2, _, _, state2 = make(monkeypatch, patch_ctx, open_profile(dental), verified=True)
    run(call(tools.transfer_call, "front_desk", ctx=FakeRunCtx(state=state2)))
    assert state2.handoff_reason == "requested"


def test_a_failed_handoff_record_never_blocks_the_transfer(monkeypatch, tmp_path, patch_ctx, dental):
    blocker = tmp_path / "f"
    blocker.write_text("x")
    monkeypatch.setenv("HANDOFFS_DIR", str(blocker / "sub"))
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)
    assert run(call(tools.transfer_call, "front_desk", "requested", "", ctx=FakeRunCtx(state=state))) == "transferred"
    assert len(sip.requests) == 1


# ---------- allow-list (3.10) ----------
def test_only_profile_numbers_can_be_dialed(monkeypatch, dental):
    monkeypatch.setenv("DEMO_DENTAL_FRONT_DESK", "+15550000009")
    monkeypatch.setenv("DEMO_DENTAL_ONCALL", "+15550000008")
    state = state_for(dental)
    assert tools.transfer_allowed(tools.transfer_target("front_desk", state), state)
    assert tools.transfer_allowed(tools.transfer_target("oncall", state), state)
    assert not tools.transfer_allowed("tel:+15559999999", state)
    assert tools.transfer_allowed("tel:+15559999999", None)  # no profile: the old env-only behaviour


def test_a_number_outside_the_allow_list_is_refused_before_any_request(monkeypatch, patch_ctx, dental):
    monkeypatch.setenv("DEMO_DENTAL_FRONT_DESK", "+15550000009")
    sip = FakeSip()
    patch_ctx(FakeJob(sip))
    state = state_for(dental)
    out = run(tools.sip_transfer("tel:+15559999999", "t", state=state))
    assert out == "error" and state.transfer_detail == "not_allowed" and sip.requests == []


# ---------- keypad menu (2.2, 2.3, 2.5) ----------
def test_menu_key_transfers_through_the_same_router(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)
    assert run(c.keypad.press("1")) == "transferred"
    assert sip.requests[0].transfer_to.endswith("5550000009") and state.end_reason == "transferred"
    assert state.handoff_source == "keypad" and state.keypad_presses == 1
    assert any("connect you with the front desk" in t for t in session.told)  # the announcement came first


def test_menu_key_follows_the_hours_rule(monkeypatch, patch_ctx, dental):
    closed = dental.model_copy(deep=True)
    closed.transfer_targets["front_desk"].hours = bp.Hours(weekly={}, always_open=False)
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, closed, verified=True, sip=sip)
    assert run(c.keypad.press("1")) == "target_closed"
    assert sip.requests == [] and any("closed" in t for t in session.told)


def test_menu_key_needs_verification_when_the_business_checks_callers(monkeypatch, patch_ctx, telecom):
    p = open_profile(telecom).model_copy(update={"keypad": bp.Keypad(menu={"1": "pts"})})
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=False, attempts=p.limits.max_phone_attempts, sip=sip)
    state.attempts = 0  # still being verified
    assert run(c.keypad.press("1")) == "no_keypad_use"  # number entry is off and the caller is not allowed to route yet
    assert sip.requests == []


def test_menu_key_after_attempts_are_used_may_route(monkeypatch, patch_ctx, telecom):
    p = open_profile(telecom).model_copy(update={"keypad": bp.Keypad(menu={"1": "pts"})})
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=False, attempts=p.limits.max_phone_attempts, sip=sip)
    assert run(c.keypad.press("1")) == "transferred" and len(sip.requests) == 1


def test_unmapped_key_is_handled_without_a_transfer(monkeypatch, patch_ctx, dental):
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)
    assert run(c.keypad.press("7")) == "unmapped_key"
    assert sip.requests == [] and session.told[-1] == prompt.KEYPAD_UNKNOWN_KEY


def test_same_key_twice_quickly_is_one_press(monkeypatch, patch_ctx, dental):
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)

    async def go():
        return await asyncio.gather(c.keypad.press("1"), c.keypad.press("1"))
    results = run(go())
    assert sorted(results) == ["debounced", "transferred"] and len(sip.requests) == 1


def test_a_press_during_a_transfer_or_after_the_call_ended_is_ignored(monkeypatch, patch_ctx, dental):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True)
    state.transferring = True
    assert run(c.keypad.press("1")) == "busy" and state.keypad_presses == 0


def test_only_sip_participants_and_real_keys_count(monkeypatch, patch_ctx, dental):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True)
    web = types.SimpleNamespace(kind="PARTICIPANT_KIND_STANDARD")

    async def go():
        c.keypad.on_dtmf(types.SimpleNamespace(digit="1", participant=web))
        await settle()
        return await c.keypad.press("x"), await c.keypad.press("")
    assert run(go()) == ("bad_key", "bad_key") and state.keypad_presses == 0


def test_presses_are_logged_as_outcomes_never_digits(monkeypatch, patch_ctx, telecom, caplog):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(telecom, keypad=NO_DEBOUNCE), verified=False)

    async def go():
        for d in "2125550101":
            await c.keypad.press(d)
        return await c.keypad.press("#")
    with caplog.at_level(logging.INFO):
        assert run(go()) == "valid"
    assert "2125550101" not in caplog.text
    assert not any(ch in caplog.text for ch in ("digit=2", "digit=1"))


# ---------- keypad number entry (2.4) ----------
async def type_number(c, digits, end="#", gap=0.0):
    for d in digits:
        await c.keypad.press(d)
        await asyncio.sleep(gap)
    if end:
        return await c.keypad.press(end)


def test_typed_number_verifies_the_caller_and_tells_the_model(monkeypatch, patch_ctx, telecom):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(telecom, keypad=NO_DEBOUNCE), verified=False)
    assert run(type_number(c, "2125550102", gap=0.0)) in ("valid",) or state.verified
    assert state.verified and state.verified_by == "spoken_number" and state.attempts == 1
    assert session.told[-1] == prompt.keypad_entry_result("valid") and c.keypad.entries == 1


def test_typed_wrong_number_uses_an_attempt_and_asks_again(monkeypatch, patch_ctx, telecom):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(telecom, keypad=NO_DEBOUNCE), verified=False)
    run(type_number(c, "2125559999"))
    assert not state.verified and state.attempts == 1 and session.told[-1] == prompt.keypad_entry_result("invalid")


def test_typed_numbers_cannot_exceed_the_attempt_limit(monkeypatch, patch_ctx, telecom):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(telecom, keypad=NO_DEBOUNCE), verified=False)
    run(type_number(c, "2125559999"))
    run(type_number(c, "2125558888"))
    assert state.attempts == state.max_attempts == 2 and not state.verified
    assert session.told[-1] == prompt.keypad_entry_result("invalid_final")
    assert state.may_route()  # attempts are used: the existing rule lets the flow continue


def test_number_entry_ends_after_a_quiet_spell(monkeypatch, patch_ctx, telecom):
    p = open_profile(telecom).model_copy(update={"keypad": bp.Keypad(number_entry=True, entry_timeout_s=0.1, debounce_s=0)})
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=False)

    async def go():
        for d in "2125550103":
            await c.keypad.press(d)
        await asyncio.sleep(0.4)
    run(go())
    assert state.verified and state.attempts == 1


def test_star_clears_a_number_entry(monkeypatch, patch_ctx, telecom):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(telecom, keypad=NO_DEBOUNCE), verified=False)

    async def go():
        for d in "99":
            await c.keypad.press(d)
        await c.keypad.press("*")
        return await type_number(c, "2125550104")
    run(go())
    assert state.verified and state.attempts == 1


def test_an_empty_entry_and_too_many_digits_do_not_count(monkeypatch, patch_ctx, telecom):
    p = open_profile(telecom).model_copy(update={"keypad": bp.Keypad(number_entry=True, max_digits=3, debounce_s=0)})
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=False)
    assert run(c.keypad.press("#")) == "empty" and state.attempts == 0

    async def go():
        outs = []
        for d in "1234":
            outs.append(await c.keypad.press(d))
        return outs
    assert run(go())[-1] == "too_long"


def test_a_verified_caller_never_enters_a_number(monkeypatch, patch_ctx, telecom):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(telecom), verified=True)
    assert run(c.keypad.press("5")) == "no_keypad_use" and c.keypad.entries == 0 and state.attempts == 0


def test_attach_room_listens_only_when_the_profile_uses_the_keypad(monkeypatch, patch_ctx, dental, telecom):
    class Room:
        def __init__(self):
            self.handlers = []

        def on(self, event, cb):
            self.handlers.append(event)
    for profile, expect in ((dental, ["sip_dtmf_received"]), (telecom, ["sip_dtmf_received"]),
                            (dental.model_copy(update={"keypad": bp.Keypad()}), [])):
        c, *_ = make(monkeypatch, patch_ctx, profile, verified=True)
        room = Room()
        c.attach_room(room)
        assert room.handlers == expect


# ---------- escalation in the call (14.4, 17.13) ----------
def test_asking_for_a_person_transfers_with_the_reason(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)

    async def go():
        transcript(c, "I want to talk to a real person")
        await settle(0.3)
    run(go())
    assert len(sip.requests) == 1 and state.escalation_reason == "requested"
    assert state.handoff_source == "escalation" and stored(tmp_path)[0]["escalation"] == "requested"
    assert any(dental.escalation.line in t for t in session.told)


def test_two_confused_turns_in_a_row_escalate_but_one_does_not(monkeypatch, patch_ctx, dental):
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)

    async def go():
        transcript(c, "what do you mean")
        await settle(0.1)
        transcript(c, "ok that works")
        await settle(0.1)
        transcript(c, "I don't understand")
        await settle(0.2)
        assert sip.requests == [] and state.confused_streak == 1
        transcript(c, "that's not what I asked")
        await settle(0.3)
    run(go())
    assert len(sip.requests) == 1 and state.escalation_reason == "failed_twice"


def test_an_angry_caller_is_escalated(monkeypatch, patch_ctx, dental):
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)

    async def go():
        transcript(c, "this is ridiculous")
        await settle(0.3)
    run(go())
    assert len(sip.requests) == 1 and state.escalation_reason == "frustrated"


def test_escalation_can_be_switched_off_per_profile(monkeypatch, patch_ctx, dental):
    p = open_profile(dental, escalation=bp.Escalation(route="front_desk", on_human_request=False, on_anger=False, confused_limit=0))
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=True, sip=sip)

    async def go():
        for text in ("let me talk to a person", "this is ridiculous", "I don't understand", "I don't understand"):
            transcript(c, text)
            await settle(0.05)
        await settle(0.2)
    run(go())
    assert sip.requests == [] and state.escalation_reason == ""


def test_sensitive_phrases_always_go_to_a_person(monkeypatch, patch_ctx, dental):
    p = open_profile(dental, escalation=bp.Escalation(route="front_desk", sensitive_terms=["legal complaint"]))
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=True, sip=sip)

    async def go():
        transcript(c, "I want to file a legal complaint")
        await settle(0.3)
    run(go())
    assert len(sip.requests) == 1 and state.escalation_reason == "sensitive"


def test_the_verification_gate_holds_for_an_angry_caller_then_connects(monkeypatch, patch_ctx, telecom):
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(telecom), verified=False, sip=sip)

    async def go():
        transcript(c, "let me talk to a real person")
        await settle(0.2)
        assert sip.requests == [] and state.escalation_pending == "requested"
        assert session.told[-1] == prompt.ESCALATION_NEEDS_VERIFICATION
        transcript(c, "this is ridiculous")  # a second outburst while waiting does not repeat the line
        await settle(0.2)
        assert session.told.count(prompt.ESCALATION_NEEDS_VERIFICATION) == 1
        state.verified, state.verified_by = True, "spoken_number"  # the caller finishes verification
        session.emit("agent_state_changed", old_state="speaking", new_state="listening")
        await settle(0.3)
    run(go())
    assert len(sip.requests) == 1 and state.escalation_reason == "requested" and state.escalation_pending == ""


def test_escalation_uses_the_after_hours_route_or_tells_the_caller_it_is_closed(monkeypatch, patch_ctx, dental):
    closed = dental.model_copy(deep=True)
    for t in closed.transfer_targets.values():
        t.hours = bp.Hours(weekly={}, always_open=False)
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, closed, verified=True, sip=sip)

    async def go():
        transcript(c, "I need a manager")
        await settle(0.3)
    run(go())
    assert sip.requests == [] and session.told[-1] == prompt.ESCALATION_CLOSED
    # on-call is open: the caller reaches it instead
    alt = dental.model_copy(deep=True)
    alt.transfer_targets["front_desk"].hours = bp.Hours(weekly={}, always_open=False)
    alt.transfer_targets["oncall"].hours = bp.Hours(always_open=True, weekly={})
    sip2 = FakeSip()
    c2, s2, j2, st2 = make(monkeypatch, patch_ctx, alt, verified=True, sip=sip2)

    async def go2():
        transcript(c2, "I need a manager")
        await settle(0.3)
    run(go2())
    assert len(sip2.requests) == 1 and sip2.requests[0].transfer_to.endswith("5550000008")


def test_a_failed_escalation_transfer_is_explained_and_does_not_loop(monkeypatch, patch_ctx, dental):
    sip = FakeSip(exc=RuntimeError("boom"))
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)

    async def go():
        for _ in range(4):
            transcript(c, "let me talk to a real person")
            await settle(0.2)
    run(go())
    assert len(sip.requests) == call_control.MAX_ESCALATIONS
    assert prompt.ESCALATION_FAILED in session.told


def test_summary_reports_the_new_counters_without_numbers(monkeypatch, patch_ctx, dental):
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=sip)
    run(c.keypad.press("1"))
    s = c.summary()
    assert s["keypad_presses"] == 1 and s["handoff_source"] == "keypad" and s["handoff_reason"] == "requested"
    assert s["messages_taken"] == 0 and s["escalation"] == "" and "5550000009" not in json.dumps(s)
