"""Phase 7: outbound campaigns, windows, limits, do-not-call, machines, generators. Offline, fake dialer."""
import asyncio
import json
import types
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import business_profile as bp
import ivr
import outbound
import outbound_call
from test_phase1 import raw
from test_phases_4_6 import stack_profile

run = lambda c: asyncio.run(c)
UTC = timezone.utc


def prof(**ob):
    base = {"enabled": True, "max_attempts": 3, "retry_minutes": 60, "concurrency": 2, "per_minute": 5, "voicemail": "Hi, this is Brightside Dental with a message. Please call us back."}
    base.update(ob)
    return stack_profile(outbound=base, survey={"enabled": True})


class FakeDialer:
    def __init__(self, fail=0):
        self.calls, self.fail = [], fail

    async def place(self, campaign_id, contact, *, from_number):
        if self.fail:
            self.fail -= 1
            raise RuntimeError("provider down")
        self.calls.append(contact.id)
        return "room"


def contacts(n=3, tz="America/New_York"):
    return [outbound.Contact(id=f"c{i}", phone=f"+1415555010{i}", name=f"Pat {i}", tz=tz, vars={"when": "Tuesday at 2"}) for i in range(n)]


NOON_ET = datetime(2026, 3, 3, 17, 0, tzinfo=UTC)  # 12:00 in New York
CLOCK = [1000.0]


def sched(p=None, n=3, dialer=None, **kw):
    camp = outbound.Campaign("camp1", p or prof(), "reminder", "a reminder about your visit on {when}", contacts=contacts(n))
    return outbound.Scheduler(camp, dialer or FakeDialer(), dnc=outbound.Dnc(kw.pop("dnc_path", None)), clock=lambda: CLOCK[0], **kw)


def test_calls_only_inside_the_callees_own_legal_hours(tmp_path):
    s = sched(dnc_path=tmp_path / "d.txt")
    early_et = datetime(2026, 3, 3, 12, 30, tzinfo=UTC)  # 07:30 New York, 04:30 Los Angeles
    assert run(s.tick(early_et)).placed == []
    s2 = sched(dnc_path=tmp_path / "d2.txt")
    s2.c.contacts[0].tz = "Asia/Tokyo"  # 02:00 there at NOON_ET: that one waits, the others go
    placed = run(s2.tick(NOON_ET)).placed
    assert "c0" not in placed and placed == ["c1", "c2"]
    late = datetime(2026, 3, 4, 2, 30, tzinfo=UTC)  # 21:30 New York
    assert run(sched(dnc_path=tmp_path / "d3.txt").tick(late)).placed == []
    assert run(sched(dnc_path=tmp_path / "d4.txt").tick(NOON_ET)).placed  # midday is fine


def test_profile_window_cannot_widen_the_legal_hours(tmp_path):
    wide = bp.Hours(timezone="America/New_York", always_open=True)
    s = sched(prof(window=wide.model_dump()), dnc_path=tmp_path / "d.txt")
    assert run(s.tick(datetime(2026, 3, 3, 4, 0, tzinfo=UTC))).placed == []  # 23:00 local
    narrow = {"timezone": "America/New_York", "weekly": {"tue": ["13:00-15:00"]}}
    s = sched(prof(window=narrow), dnc_path=tmp_path / "e.txt")
    assert run(s.tick(NOON_ET)).placed == []
    assert run(s.tick(datetime(2026, 3, 3, 19, 0, tzinfo=UTC))).placed  # 14:00


def test_concurrency_rate_retry_and_attempts(tmp_path):
    CLOCK[0] = 1000.0
    s = sched(n=5, dnc_path=tmp_path / "d.txt")
    t = run(s.tick(NOON_ET))
    assert len(t.placed) == 2 and t.skipped["rate_limited"] == 3  # concurrency 2
    s.finished("c0", "no_answer"); s.finished("c1", "no_answer")
    assert len(run(s.tick(NOON_ET)).placed) == 2  # the next two, not the first two again
    CLOCK[0] += 30 * 60
    s.finished("c2", "no_answer"); s.finished("c3", "no_answer")
    t = run(s.tick(NOON_ET))
    assert "c0" not in t.placed and t.skipped["retry_wait"] >= 2
    CLOCK[0] += 61 * 60
    assert "c0" in run(s.tick(NOON_ET)).placed
    for _ in range(4):
        CLOCK[0] += 61 * 60
        for c in s.c.contacts:
            s.finished(c.id, "no_answer")
        run(s.tick(NOON_ET))
    assert all(c.attempts <= 3 for c in s.c.contacts) and s.c.contacts[0].status == "no_answer_final"


def test_do_not_call_and_opt_out_are_permanent(tmp_path):
    s = sched(dnc_path=tmp_path / "dnc.txt")
    run(s.tick(NOON_ET))
    s.finished("c0", "opted_out")
    assert s.c.contacts[0].status == "opted_out" and s.dnc.contains("+14155550100")
    assert "4155550100" not in (tmp_path / "dnc.txt").read_text()  # stored as a hash
    s2 = outbound.Scheduler(outbound.Campaign("c2", prof(), "reminder", "x", contacts=contacts(1)), FakeDialer(), dnc=outbound.Dnc(tmp_path / "dnc.txt"))
    t = run(s2.tick(NOON_ET))
    assert t.placed == [] and s2.c.contacts[0].status == "dnc"


def test_provider_errors_pause_the_campaign(tmp_path):
    s = sched(n=10, dialer=FakeDialer(fail=99), dnc_path=tmp_path / "d.txt", breaker_threshold=3)
    run(s.tick(NOON_ET))
    assert s.c.paused and s.c.pause_reason == "provider_errors"
    assert run(s.tick(NOON_ET)).skipped == {"paused": 10}
    assert sum(c.attempts for c in s.c.contacts) == 3


def test_sms_campaign_names_the_business_and_how_to_stop(tmp_path):
    class N:
        sent = []
        async def send(self, to, body, key):
            N.sent.append((to, body, key))
    camp = outbound.Campaign("c", prof(), "reminder", "Hi {name}, reminder for {when}.", channel="sms", contacts=contacts(2))
    s = outbound.Scheduler(camp, None, dnc=outbound.Dnc(tmp_path / "d.txt"), notifier=N(), clock=lambda: 1.0)
    run(s.tick(NOON_ET))
    assert len(N.sent) == 2 and N.sent[0][1] == "Brightside Dental: Hi Pat, reminder for Tuesday at 2. Reply STOP to opt out."


def test_priority_lead_goes_first():
    camp = outbound.Campaign("c", prof(), "lead", "x", contacts=contacts(3))
    lead = outbound.new_lead(camp, "+14155559999", "Zoe")
    assert lead.priority == 100 and camp.contacts[-1] is lead and outbound.new_lead(camp, "+14155559999") is lead and len(camp.contacts) == 4


def test_opt_out_and_machine_detection():
    for t in ("stop calling me", "please take me off your list", "do not call this number again", "remove my number"):
        assert outbound.is_opt_out(t), t
    assert not outbound.is_opt_out("can you call me tomorrow") and not outbound.is_opt_out("I'll be there, thanks")
    assert outbound.classify_answer("Hi, you've reached Sam, please leave a message after the tone") == "machine"
    assert outbound.classify_answer("Please state your name and reason for calling after the beep. Stay on the line") == "screener"
    assert outbound.classify_answer("Hello?") == "human" and outbound.classify_answer("") == "human"


def test_contacts_csv_dedupes_and_rejects_short_numbers(tmp_path):
    f = tmp_path / "c.csv"
    f.write_text("phone,name,when\n415-555-0100,Ann Lee,Tuesday\n(415) 555-0100,Dup,x\n123,Short,y\n4155550101,Bo,Wed\n")
    got = outbound.load_contacts(f, default_tz="America/Chicago")
    assert [c.name for c in got] == ["Ann Lee", "Bo"] and got[0].phone == "+14155550100" and got[0].vars == {"when": "Tuesday"} and got[0].tz == "America/Chicago"


def test_reminders_and_no_shows_from_bookings(tmp_path, monkeypatch):
    import booking
    monkeypatch.setenv("BOOKINGS_DIR", str(tmp_path))
    now = datetime(2026, 3, 2, 12, tzinfo=ZoneInfo("America/New_York"))
    for i, (hrs, phone) in enumerate([(5, "+14155550100"), (30, "+14155550101"), (-2, "+14155550102"), (-1, "")]):
        booking._write("brightside", "bookings", {"id": f"b{i}", "status": "booked", "start": (now + timedelta(hours=hrs)).isoformat(), "phone": phone, "name": f"N{i}"})
    p = prof()
    assert [c.id for c in outbound.reminders_from_bookings(p, "brightside", now)] == ["rem-b0"]
    assert [c.id for c in outbound.no_show_followups(p, "brightside", now)] == ["nos-b2"]


def test_prompt_and_voicemail_text_hold_back_private_details():
    camp = outbound.Campaign("c", prof(), "reminder", "a reminder about your visit on {when}", contacts=contacts(1))
    text = outbound.outbound_instructions(camp, camp.contacts[0])
    assert "automated assistant" in text and "Am I speaking with Pat?" in text and "Tuesday at 2" in text and "opt_out" in text and "Survey questions" in text
    vm = outbound.voicemail_text(camp, camp.contacts[0])
    assert "Tuesday" not in vm and "Pat" not in vm and "Brightside" in vm
    assert outbound.voicemail_text(outbound.Campaign("c", prof(voicemail=""), "x", "y"), camp.contacts[0]) == ""


def test_campaign_round_trip_and_prepare_rechecks_at_answer_time(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTBOUND_DIR", str(tmp_path))
    p = prof()
    class Reg:
        by_id = {p.id: p}
    camp = outbound.Campaign("camp1", p, "reminder", "x {when}", contacts=contacts(2))
    assert outbound.save_campaign(camp)
    back = outbound.load_campaign("camp1", Reg())
    assert [c.id for c in back.contacts] == ["c0", "c1"] and outbound.load_campaign("nope", Reg()) is None
    import outbound_call as oc
    monkeypatch.setattr(outbound, "in_window", lambda *a, **k: True)
    c, contact, state, why = oc.prepare({"outbound": {"campaign": "camp1", "contact": "c0"}}, Reg())
    assert why == "" and state.outbound["contact"].id == "c0" and not state.verification_required
    outbound.Dnc(back.cfg.dnc_file or None).add(contact.phone)
    assert oc.prepare({"outbound": {"campaign": "camp1", "contact": "c0"}}, Reg())[3] == "dnc"
    monkeypatch.setattr(outbound, "in_window", lambda *a, **k: False)
    assert oc.prepare({"outbound": {"campaign": "camp1", "contact": "c1"}}, Reg())[3] == "window"
    assert oc.prepare({"outbound": {"campaign": "zzz", "contact": "c1"}}, Reg())[3] == "missing"


def test_outbound_tools_record_the_opt_out_and_survey(tmp_path, monkeypatch):
    from test_e2e import FakeRunCtx
    monkeypatch.setenv("OUTBOUND_DIR", str(tmp_path))
    p = prof()
    camp = outbound.Campaign("c", p, "survey", "x", contacts=contacts(1))
    from tools import CallState
    st = CallState(profile=p, tenant_id=p.tenant_id)
    st.outbound = {"campaign": camp, "contact": camp.contacts[0], "dnc": outbound.Dnc(tmp_path / "dnc.txt"), "survey": {}}
    ctx = FakeRunCtx(state=st)
    assert run(outbound_call.record_survey_answer._func(ctx, "score", "I'd say 4")) == "saved"
    assert run(outbound_call.record_survey_answer._func(ctx, "score", "nine")).startswith("invalid")
    assert run(outbound_call.record_survey_answer._func(ctx, "comment", "Friendly staff")) == "saved" and st.outbound["survey"]["answers"]["score"] == "4"
    assert "leave exactly this" in run(outbound_call.hang_up_machine._func(ctx, "machine"))
    assert run(outbound_call.opt_out._func(ctx)) == "recorded" and st.outbound["dnc"].contains(camp.contacts[0].phone)
    assert st.outcome == "opted_out"
    names = {t.info.name for t in outbound_call.outbound_tools(p)}
    assert names == {"opt_out", "callback_later", "hang_up_machine", "record_survey_answer"}


# ------------------------------------------------------------------ IVR
def test_ivr_loop_silence_and_key_limits():
    t = [0.0]
    w = ivr.IvrWatch(max_presses=5, clock=lambda: t[0])
    menu = "Thank you for calling Acme. For billing press one. For support press two."
    assert [w.heard(menu) for _ in range(3)] == ["ok", "ok", "loop"]
    assert w.heard("Hi") == "ok"
    t[0] = 100
    assert w.silent()
    assert w.may_press("12")[0] and not w.may_press("1a")[0] and not w.may_press("")[0] and not w.may_press("1" * 11)[0]
    w.presses = 4
    assert not w.may_press("12")[0]


def test_press_keys_tool_sends_tones_and_refuses_past_the_limit():
    from test_e2e import FakeRunCtx
    from tools import CallState
    sent = []
    class LP:
        async def publish_dtmf(self, code, digit):
            sent.append((code, digit))
    st = CallState()
    st.ivr = ivr.IvrWatch(max_presses=3)
    st.room_obj = types.SimpleNamespace(local_participant=LP())
    ctx = FakeRunCtx(state=st)
    assert run(ivr.press_keys._func(ctx, "1*")) == "pressed" and sent == [(1, "1"), (10, "*")]
    assert run(ivr.press_keys._func(ctx, "22")).startswith("refused")
    assert run(ivr.press_keys._func(FakeRunCtx(state=CallState()), "1")) == "not_allowed"


def test_livekit_dialer_builds_the_dispatch_and_sip_request():
    from livekit import api
    seen = {}
    class A:
        class agent_dispatch:
            @staticmethod
            async def create_dispatch(req): seen["dispatch"] = req
        class sip:
            @staticmethod
            async def create_sip_participant(req): seen["sip"] = req
    room = run(outbound_call.LiveKitDialer(A, "trunk1", "agent1").place("camp", contacts(1)[0], from_number="+15550001111"))
    assert seen["sip"].sip_call_to == "+14155550100" and seen["sip"].sip_trunk_id == "trunk1" and seen["sip"].room_name == room
    assert json.loads(seen["dispatch"].metadata)["outbound"]["contact"] == "c0" and seen["dispatch"].agent_name == "agent1"
