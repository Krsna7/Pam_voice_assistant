"""Phase 3 (first slice): answers from the business's own FAQ (4.4, 15.1) and the safety line (20.17). Offline."""
import asyncio
import logging

import pytest
from pydantic import ValidationError

import business_profile as bp
import escalation
import knowledge
import prompt
import tools
from test_e2e import FakeRunCtx, FakeSip, patch_ctx  # noqa: F401
from test_phase1 import dental, state_for, telecom  # noqa: F401
from test_phase2 import make, open_profile, run, settle, transcript


# ---------- knowledge search ----------
@pytest.mark.parametrize("question,faq_id", [
    ("do you take my insurance", "insurance"), ("Do you accept Delta Dental coverage?", "insurance"),
    ("where can I park my car", "parking"), ("is there parking", "parking"),
    ("how can I pay, do you take cash", "payment"), ("do you see kids", "kids"), ("can my toddler come in", "kids"),
])
def test_a_question_finds_the_business_answer(dental, question, faq_id):
    faq, outcome = knowledge.search(dental.faqs, question)
    assert outcome == "match" and faq.id == faq_id


@pytest.mark.parametrize("question", [
    "how do I get to the moon", "what is the meaning of life", "", "the", "do you do braces",
])
def test_an_unrelated_question_has_no_answer(dental, question):
    assert knowledge.search(dental.faqs, question) == (None, "none")


def test_no_faqs_means_no_answer():
    assert knowledge.search([], "do you take insurance") == (None, "none")


def test_two_equally_good_entries_are_reported_unclear():
    faqs = [bp.Faq(id="a", question="Do you offer weekend hours?", answer="No."),
            bp.Faq(id="b", question="Do you offer weekend appointments?", answer="Yes, Saturdays.")]
    faq, outcome = knowledge.search(faqs, "do you offer weekend")
    assert outcome == "unclear"


# ---------- the tool ----------
def ctx_for(profile):
    return FakeRunCtx(state=state_for(profile))


def test_answer_question_returns_only_what_the_business_wrote(dental):
    ctx = ctx_for(dental)
    out = run(tools.answer_question._func(ctx, "where do I park?"))
    assert out == "answer: There is street parking on Example Street and a paid garage next door."
    assert ctx.userdata.faq_hits == 1 and ctx.userdata.faq_misses == 0


def test_answer_question_with_no_match_says_no_answer_and_counts_it(dental):
    ctx = ctx_for(dental)
    assert run(tools.answer_question._func(ctx, "do you do braces")) == "no_answer"
    assert ctx.userdata.faq_misses == 1


def test_the_tool_and_prompt_appear_only_when_the_business_has_faqs(dental, telecom):
    assert tools.answer_question in tools.tools_for(dental) and tools.answer_question not in tools.tools_for(telecom)
    assert "answer_question" in prompt.build_instructions(True, dental, None)
    assert "answer_question" not in prompt.build_instructions(True, telecom, None)


def test_duplicate_faq_ids_are_rejected(dental):
    data = dental.model_dump()
    data["faqs"].append(dict(data["faqs"][0]))
    with pytest.raises(ValidationError):
        bp.BusinessProfile(**data)


def test_the_faq_lookup_logs_the_entry_id_never_the_question(dental, caplog):
    caplog.set_level(logging.INFO)
    run(tools.answer_question._func(ctx_for(dental), "do you take my insurance, my number is 5551234567"))
    text = caplog.text
    assert "match id=insurance" in text and "5551234567" not in text and "insurance," not in text


# ---------- crisis phrases ----------
@pytest.mark.parametrize("text", [
    "I want to kill myself", "I'm thinking about suicide", "I don't want to live anymore", "my husband is hitting me",
    "I can't breathe", "I think I'm having a heart attack", "he took an overdose", "she is unconscious", "I have chest pain",
])
def test_danger_phrases_are_flagged(text):
    assert escalation.CRISIS in escalation.classify(text)


@pytest.mark.parametrize("text", [
    "you gave me a heart attack with that price", "my tooth hurts", "I need a cleaning", "the kill switch on my router",
    "I'm dying to know the price", "can you breathe new life into my account",
])
def test_ordinary_talk_is_not_a_crisis(text):
    assert escalation.CRISIS not in escalation.classify(text)


# ---------- the safety line, spoken from code ----------
def test_a_crisis_phrase_gets_the_emergency_line_even_before_verification(monkeypatch, patch_ctx, telecom):
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(telecom), verified=False, sip=sip)

    async def go():
        transcript(c, "I think I'm having a heart attack")
        await settle(0.3)
    run(go())
    assert state.safety_events == 1 and sip.requests == []
    assert any("call 911 right now" in t for t in session.told)
    assert any(prompt.SAFETY_FOLLOW_UP == t for t in session.told)


def test_the_safety_line_is_said_at_most_twice(monkeypatch, patch_ctx, dental):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=FakeSip())

    async def go():
        for _ in range(4):
            transcript(c, "I want to hurt myself")
            await settle(0.2)
    run(go())
    assert state.safety_events == 2


def test_safety_can_be_switched_off_or_reworded(monkeypatch, patch_ctx, dental):
    off = open_profile(dental).model_copy(update={"safety": bp.Safety(enabled=False)})
    c, session, job, state = make(monkeypatch, patch_ctx, off, verified=True, sip=FakeSip())
    run(_say(c, "I want to hurt myself"))
    assert state.safety_events == 0
    assert "999" in bp.Safety(emergency_number="999", crisis_line="").spoken_line()
    assert "988" not in bp.Safety(emergency_number="999", crisis_line="").spoken_line()
    assert bp.Safety(line="Call help now.").spoken_line() == "Call help now."


async def _say(c, text):
    transcript(c, text)
    await settle(0.2)


def test_the_safety_route_also_connects_a_person(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    p = open_profile(dental).model_copy(update={"safety": bp.Safety(route="front_desk")})
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=True, sip=sip)
    run(_say(c, "my wife is unresponsive"))
    run(settle(0.3))
    assert state.safety_events == 1 and len(sip.requests) == 1


def test_a_bad_safety_route_is_rejected(dental):
    data = dental.model_dump()
    data["safety"]["route"] = "nowhere"
    with pytest.raises(ValidationError):
        bp.BusinessProfile(**data)


def test_the_summary_carries_the_counts_but_no_text(monkeypatch, patch_ctx, dental, caplog):
    c, session, job, state = make(monkeypatch, patch_ctx, open_profile(dental), verified=True, sip=FakeSip())
    run(_say(c, "I want to kill myself"))
    summary = c.summary()
    assert summary["safety_events"] == 1 and "faq_hits" in summary and "faq_misses" in summary
    assert "kill" not in str(summary)
