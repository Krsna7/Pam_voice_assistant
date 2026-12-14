from datetime import datetime

import intake
from business_profile import Intake

NOW = datetime(2026, 3, 2, 10, 0)


def spec(**kw):
    base = {"id": "quote", "name": "Roofing quote", "fields": [
        {"id": "name", "ask": "Your name?", "kind": "name", "spell": True},
        {"id": "phone", "ask": "Best number?", "kind": "phone"},
        {"id": "kind", "ask": "Repair or replacement?", "kind": "choice", "choices": ["repair", "replacement"]},
        {"id": "leak", "ask": "Is water coming in now?", "kind": "yesno", "when": {"field": "kind", "equals": "repair"}},
        {"id": "when", "ask": "When can we visit?", "kind": "date"},
        {"id": "email", "ask": "Email?", "kind": "email", "required": False}],
        "rules": [{"field": "leak", "equals": "yes", "level": "emergency", "line": "Water coming in is urgent."},
                  {"field": "kind", "equals": "replacement", "points": 5}, {"field": "when", "contains": "2026-03-03", "points": 3}],
        "hot_score": 6}
    base.update(kw)
    return Intake(**base)


def test_asks_in_order_validates_and_never_stores_a_bad_value():
    run = intake.start(spec())
    assert run.current == "name"
    assert intake.answer(run, "x").status == "invalid" and "name" not in run.answers
    assert intake.answer(run, "Ann Lee").status == "asked" and run.current == "phone"
    bad = intake.answer(run, "555")
    assert bad.status == "invalid" and "phone" not in run.answers and bad.error
    assert intake.answer(run, "415 555 0134").next.id == "kind"
    assert run.answers["phone"].endswith("4155550134")
    assert intake.answer(run, "I think a replacement").status == "asked"
    assert "leak" not in run.answers and run.current == "when"  # conditional question skipped
    assert intake.answer(run, "tomorrow", now=NOW).status == "asked" and run.answers["when"] == "2026-03-03"
    assert intake.answer(run, "ann dot lee at example dot com").status == "collected"
    assert run.answers["email"] == "ann.lee@example.com"
    assert intake.missing_required(run) == [] and intake.score(run.spec, run.answers) == 8


def test_urgent_answer_is_found_in_code():
    run = intake.start(spec())
    for a in ("Ann Lee", "4155550134", "repair"):
        intake.answer(run, a)
    out = intake.answer(run, "yes it is pouring in")
    assert out.status == "urgent" and out.urgent.level == "emergency" and out.say


def test_correction_reopens_and_switching_an_answer_drops_stale_follow_ups():
    run = intake.start(spec())
    for a in ("Ann Lee", "4155550134", "repair", "no"):
        intake.answer(run, a)
    assert "leak" in run.answers
    run.confirmed = True
    out = intake.answer(run, "replacement", field_id="kind")
    assert out.status in ("asked", "collected") and "leak" not in run.answers and run.confirmed is False


def test_optional_can_be_skipped_required_cannot():
    run = intake.start(spec())
    assert intake.skip(run) is False
    for a in ("Ann Lee", "4155550134", "replacement", "march 20"):
        intake.answer(run, a, now=NOW)
    assert run.current == "email" and intake.skip(run) is True and run.current == ""


def test_readback_and_save(tmp_path, monkeypatch):
    run = intake.start(spec())
    for a in ("Ann Lee", "4155550134", "replacement", "march 20"):
        intake.answer(run, a, now=NOW)
    text = intake.readback(run)
    assert "A, N, N" in text and "four one five" in text and "March 20th" in text
    from tools import CallState
    st = CallState(room="r"); st.tenant_id = "acme"
    monkeypatch.setenv("INTAKES_DIR", str(tmp_path))
    rid = intake.save(run, st)
    assert rid and (tmp_path / "acme.jsonl").read_text().count("\n") == 1


def test_validators_by_kind():
    f = lambda kind, **kw: type("F", (), {"kind": kind, "choices": kw.get("choices", [])})()
    assert intake.validate(f("number"), "about 12 people")[1] == "12"
    assert intake.validate(f("number"), "three")[1] == "3"
    assert intake.validate(f("time"), "2:30 pm")[1] == "14:30"
    assert intake.validate(f("time"), "14:30")[1] == "14:30"
    assert intake.validate(f("yesno"), "yeah sure")[1] == "yes" and intake.validate(f("yesno"), "no thanks")[1] == "no"
    assert not intake.validate(f("yesno"), "maybe")[0]
    assert intake.validate(f("address"), "12 Oak Street")[0] and not intake.validate(f("address"), "Oak")[0]
    assert not intake.validate(f("choice", choices=["a", "b"]), "c")[0]
    assert not intake.validate(f("email"), "not an email")[0]


def test_bad_specs_fail_at_load():
    import pytest
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        spec(fields=[{"id": "a", "ask": "?"}, {"id": "a", "ask": "?"}])
    with pytest.raises(ValidationError):
        spec(fields=[{"id": "a", "ask": "?", "kind": "choice"}])
    with pytest.raises(ValidationError):
        spec(rules=[{"field": "nope", "equals": "x"}])
