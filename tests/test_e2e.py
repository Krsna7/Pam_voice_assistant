"""Offline end-to-end tests: tools, backend API, model factories, worker CLI, prompt, config."""
import asyncio
import re
import socket
import subprocess
import sys
import threading
import time
import types
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

from livekit import api, rtc  # noqa: E402

import agent  # noqa: E402
import call_control  # noqa: E402
import prompt  # noqa: E402
import tools  # noqa: E402
from tools import CallState  # noqa: E402

REGISTERED = "2125550101"
UNREGISTERED = "9999999999"


# ---------- fakes ----------
def sip_participant(phone=None, trunk_number=None, identity="sip_+15551230000"):
    attrs = {}
    if phone:
        attrs["sip.phoneNumber"] = phone
    if trunk_number:
        attrs["sip.trunkPhoneNumber"] = trunk_number
    return types.SimpleNamespace(
        identity=identity, attributes=attrs, kind=rtc.ParticipantKind.PARTICIPANT_KIND_SIP
    )


class FakeSip:
    def __init__(self, exc=None, events=None):
        self.exc, self.requests, self.events = exc, [], events if events is not None else []

    async def transfer_sip_participant(self, req):
        self.events.append("transfer")
        self.requests.append(req)
        if self.exc:
            raise self.exc


class FakeRunCtx:
    """Stands in for livekit's RunContext: call state, and records when the tool waits for the announcement."""

    def __init__(self, events=None, delay=0.0, state=None):
        self.events, self.delay = events if events is not None else [], delay
        self.userdata = state if state is not None else CallState(verified=True, verified_by="caller_id")

    async def wait_for_playout(self):
        await asyncio.sleep(self.delay)
        self.events.append("playout")


def job_ctx(participants, sip=None):
    room = types.SimpleNamespace(
        name="call-test", remote_participants={p.identity: p for p in participants}
    )
    return types.SimpleNamespace(room=room, api=types.SimpleNamespace(sip=sip or FakeSip()))


@pytest.fixture
def patch_ctx(monkeypatch):
    def _set(ctx):
        monkeypatch.setattr(tools, "get_job_context", lambda: ctx)
    return _set


async def call(tool, *args, ctx=None):
    ctx = ctx or FakeRunCtx()
    return await tool._func(ctx, *args) if hasattr(tool, "_func") else await tool(ctx, *args)


# ---------- tools: pure helpers ----------
@pytest.mark.parametrize("raw,want", [
    ("", ""), ("tel:+15551234567", "tel:+15551234567"), ("tel::+15551234567", "tel:+15551234567"),
    ("+1 (484) 854-2364", "tel:+14848542364"), ("4848542364", "tel:+14848542364"),
    ("14848542364", "tel:+14848542364"), ("sip:a@b.com", "sip:a@b.com"),
])
def test_transfer_target_normalisation(raw, want):
    assert tools.normalize_transfer_target(raw) == want


PHONE_CASES = [
    ("+1 212-555-0101", "+12125550101"), ("12125550101", "+12125550101"),
    ("(212) 555 0101", "+12125550101"), ("2125550101", "+12125550101"), ("", ""),
    ("+1 647 674 6401", "+16476746401"),  # Canada
    ("+44 2125550101", "+442125550101"),  # UK keeps its own country code, never matches the US number
    ("442125550101", ""),  # no '+': a US default accepts only North American shapes
    ("+91 7995475421", "+917995475421"), ("0044 20 7946 0958", "+442079460958"),
    ("+971 50 123 4567", "+971501234567"),
    ("+1234", ""), ("+0123456789", ""), ("+1234567890123456", ""),
    ("0125550101", ""), ("1125550101", ""),  # area code can't start with 0 or 1
    ("2120550101", ""), ("2121550101", ""),  # exchange can't start with 0 or 1
    ("+1 212 555 010", ""), ("212555010", ""), ("22125550101", ""), (None, ""),
]


@pytest.mark.parametrize("raw,want", PHONE_CASES)
def test_phone_normalisation(raw, want):
    assert tools.normalize_phone_number(raw) == want


def test_backend_uses_the_same_phone_rule():
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        import importlib
        main = importlib.import_module("main")
    finally:
        sys.path.remove(str(ROOT / "backend"))
    for raw, want in PHONE_CASES:
        assert main._normalize_phone(raw) == want, raw


def test_registry_loaded_and_header_skipped():
    nums = tools._load_registered_numbers()
    assert "+1" + REGISTERED in nums and "phone_number" not in nums and len(nums) >= 20
    assert all(n.startswith("+") and 8 < len(n) <= 16 for n in nums)


def test_extra_numbers_env(monkeypatch):
    monkeypatch.setenv("REGISTERED_PHONE_NUMBERS", "9156424399")
    assert "+19156424399" in tools._load_registered_numbers()


def test_registry_missing_file(monkeypatch):
    monkeypatch.setenv("REGISTERED_NUMBERS_FILE", "data/nope.csv")
    assert tools._load_registered_numbers() == set()


# ---------- tools: verification flow ----------
def test_is_registered_csv():
    assert asyncio.run(tools.is_registered("+1 212 555 0101")) is True
    assert asyncio.run(tools.is_registered(UNREGISTERED)) is False
    assert asyncio.run(tools.is_registered("123")) is False


def test_caller_id_registered():
    assert asyncio.run(tools.verify_caller_id(sip_participant(phone="+12125550101"))) == (True, True)


def test_caller_id_unregistered():
    assert asyncio.run(tools.verify_caller_id(sip_participant(phone="+19999999999"))) == (True, False)


def test_dialed_number_is_never_used_for_verification():
    """Regression: sip.trunkPhoneNumber is the number DIALED. A registered number there must not verify."""
    p = sip_participant(phone="+19999999999", trunk_number="+12125550101", identity="sip_x")
    assert asyncio.run(tools.verify_caller_id(p)) == (True, False)


def test_hidden_caller_id():
    p = sip_participant(identity="sip_anonymous")
    assert asyncio.run(tools.verify_caller_id(p)) == (False, False)
    assert asyncio.run(tools.verify_caller_id(None)) == (False, False)


def test_spoken_number_valid_marks_caller_verified():
    state = CallState()
    ctx = FakeRunCtx(state=state)
    assert asyncio.run(call(tools.get_registered_phone_numbers, "212-555-0102", ctx=ctx)) == "valid"
    assert state.verified and state.verified_by == "spoken_number" and state.attempts == 1


def test_spoken_number_attempts_are_capped_in_code():
    """Two tries, then the tool itself refuses: the model cannot keep asking."""
    state = CallState()
    ctx = FakeRunCtx(state=state)
    assert asyncio.run(call(tools.get_registered_phone_numbers, UNREGISTERED, ctx=ctx)) == "invalid"
    assert asyncio.run(call(tools.get_registered_phone_numbers, UNREGISTERED, ctx=ctx)) == "invalid_final"
    # even a registered number is not checked once the attempts are used up
    assert asyncio.run(call(tools.get_registered_phone_numbers, REGISTERED, ctx=ctx)) == "no_attempts_left"
    assert state.attempts == 2 and not state.verified


def test_tool_without_call_state_fails_closed():
    ctx = types.SimpleNamespace()  # no userdata
    assert asyncio.run(call(tools.get_registered_phone_numbers, UNREGISTERED, ctx=ctx)) == "invalid"
    assert ctx.userdata.attempts == 1


# ---------- tools: transfers ----------
@pytest.mark.parametrize("tool,env,name", [
    (tools.transfer_to_pts, "TRANSFER_TO_PTS", "pts"),
    (tools.transfer_to_tso, "TRANSFER_TO_TSO", "tso"),
    (tools.transfer_to_billing, "TRANSFER_TO_BILLING", "billing"),
])
def test_transfer_success(monkeypatch, patch_ctx, tool, env, name):
    monkeypatch.setenv(env, "+1 (555) 000-0001")
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant(phone="+12125550101")], sip))
    assert asyncio.run(call(tool)) == "transferred"
    req = sip.requests[0]
    assert req.transfer_to == "tel:+15550000001" and req.room_name == "call-test"
    assert req.participant_identity == "sip_+15551230000"


def test_legacy_env_names_still_work(monkeypatch, patch_ctx):
    monkeypatch.delenv("TRANSFER_TO_TSO", raising=False)
    monkeypatch.setenv("TRANSFER_TSO_NUMBER", "+1 812 666 8465")
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant()], sip))
    assert asyncio.run(call(tools.transfer_to_tso)) == "transferred"
    assert sip.requests[0].transfer_to == "tel:+18126668465"


def test_transfer_without_target_is_error_not_silent_default(monkeypatch, patch_ctx):
    for k in ("TRANSFER_TO_PTS", "TRANSFER_PTS_NUMBER"):
        monkeypatch.delenv(k, raising=False)
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant()], sip))
    assert asyncio.run(call(tools.transfer_to_pts)) == "error" and not sip.requests


def test_transfer_no_sip_participant(monkeypatch, patch_ctx):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    web = types.SimpleNamespace(identity="web", attributes={}, kind=rtc.ParticipantKind.PARTICIPANT_KIND_STANDARD)
    patch_ctx(job_ctx([web]))
    assert asyncio.run(call(tools.transfer_to_pts)) == "error"


def test_transfer_sip_rejection_returns_error(monkeypatch, patch_ctx):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    exc = api.SipCallError("failed_precondition", "rejected", status=400, metadata={"sip_status_code": "603", "sip_transfer_reason": "STR_REJECTED"})
    patch_ctx(job_ctx([sip_participant()], FakeSip(exc)))
    assert asyncio.run(call(tools.transfer_to_pts)) == "error"


def test_transfer_waits_for_announcement_before_refer(monkeypatch, patch_ctx):
    """Regression: the hold message (with the fallback number) must finish before the caller is moved."""
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    events = []
    patch_ctx(job_ctx([sip_participant()], FakeSip(events=events)))
    assert asyncio.run(call(tools.transfer_to_pts, ctx=FakeRunCtx(events, delay=0.05))) == "transferred"
    assert events == ["playout", "transfer"]


def test_transfer_still_happens_if_playout_hangs(monkeypatch, patch_ctx):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    monkeypatch.setenv("TRANSFER_PLAYOUT_TIMEOUT", "0.05")
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant()], sip))
    assert asyncio.run(call(tools.transfer_to_pts, ctx=FakeRunCtx(delay=5))) == "transferred"
    assert len(sip.requests) == 1


def test_no_playout_wait_when_transfer_cannot_happen(monkeypatch, patch_ctx):
    """Config errors return at once so the agent can give the direct number without a pause."""
    for k in ("TRANSFER_TO_PTS", "TRANSFER_PTS_NUMBER"):
        monkeypatch.delenv(k, raising=False)
    events = []
    patch_ctx(job_ctx([sip_participant()], FakeSip(events=events)))
    assert asyncio.run(call(tools.transfer_to_pts, ctx=FakeRunCtx(events))) == "error"
    assert events == []


def test_transfer_refused_until_caller_verified(monkeypatch, patch_ctx):
    """The verification gate is enforced in code, not only in the prompt."""
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant()], sip))
    state = CallState()
    ctx = FakeRunCtx(state=state)
    assert asyncio.run(call(tools.transfer_to_pts, ctx=ctx)) == "not_verified" and not sip.requests
    asyncio.run(call(tools.get_registered_phone_numbers, UNREGISTERED, ctx=ctx))
    assert asyncio.run(call(tools.transfer_to_pts, ctx=ctx)) == "not_verified"
    # second failed number -> Row 2A path: routing is allowed without verification
    asyncio.run(call(tools.get_registered_phone_numbers, UNREGISTERED, ctx=ctx))
    assert asyncio.run(call(tools.transfer_to_pts, ctx=ctx)) == "transferred"
    assert state.route == "pts" and state.transfer_result == "transferred" and state.end_reason == "transferred"


def test_transfer_unsupported_number_type(monkeypatch, patch_ctx):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    exc = api.ServerError("unimplemented", "We don't yet support transfers for this phone number type", status=501)
    patch_ctx(job_ctx([sip_participant()], FakeSip(exc)))
    assert asyncio.run(call(tools.transfer_to_pts)) == "unsupported_phone_number_type"


# ---------- backend API + tool integration over real HTTP ----------
@pytest.fixture(scope="module")
def backend():
    import uvicorn
    sys.path.insert(0, str(ROOT / "backend"))
    import importlib
    main = importlib.import_module("main")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(main.app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=0.5)
            break
        except Exception:
            time.sleep(0.1)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(5)
    sys.path.remove(str(ROOT / "backend"))


def test_backend_health_and_lookup(backend):
    import json
    get = lambda p: json.loads(urllib.request.urlopen(backend + p, timeout=3).read())
    assert get("/health") == {"status": "ok"}
    assert get("/customers/lookup?phone=2125550101")["registered"] is True
    assert get("/customers/lookup?phone=9999999999")["registered"] is False
    assert get("/customers/lookup?phone=12")["registered"] is False


def test_tool_uses_backend_when_configured(backend, monkeypatch):
    monkeypatch.setenv("API_BASE_URL", backend)
    assert asyncio.run(tools.is_registered("2125550101")) is True
    assert asyncio.run(tools.is_registered(UNREGISTERED)) is False


def test_tool_falls_back_to_csv_when_backend_down(monkeypatch):
    monkeypatch.setenv("API_BASE_URL", "http://127.0.0.1:9")
    assert asyncio.run(tools.is_registered("2125550101")) is True


def test_backend_case_creation(backend, tmp_path, monkeypatch):
    """Writes to a temp store, never to the real data/cases.jsonl."""
    import json
    cases = tmp_path / "cases.jsonl"
    monkeypatch.setenv("CASES_STORE_PATH", str(cases))
    real_store = ROOT / "data" / "cases.jsonl"
    before = real_store.read_text() if real_store.exists() else None
    req = urllib.request.Request(
        backend + "/cases", method="POST", headers={"Content-Type": "application/json"},
        data=json.dumps({"call_id": "c1", "phone_number": "2125550101", "reason": "e2e"}).encode(),
    )
    out = json.loads(urllib.request.urlopen(req, timeout=3).read())
    assert out["case_id"].startswith("CASE-")
    record = json.loads(cases.read_text().splitlines()[-1])
    assert record["case_id"] == out["case_id"] and record["phone_number"] == "+12125550101"
    assert (real_store.read_text() if real_store.exists() else None) == before


def test_backend_and_agent_share_registry_variable(backend, tmp_path, monkeypatch):
    """REGISTERED_NUMBERS_FILE drives both the agent's CSV check and the backend lookup."""
    import json
    registry = tmp_path / "numbers.csv"
    registry.write_text("phone_number\n4045550199\n")
    monkeypatch.setenv("REGISTERED_NUMBERS_FILE", str(registry))
    assert "+14045550199" in tools._load_registered_numbers()
    got = json.loads(urllib.request.urlopen(backend + "/customers/lookup?phone=4045550199", timeout=3).read())
    assert got["registered"] is True


def test_backend_csv_cache_picks_up_changes(backend, tmp_path, monkeypatch):
    import json
    registry = tmp_path / "numbers.csv"
    registry.write_text("phone_number\n4045550199\n")
    monkeypatch.setenv("REGISTERED_NUMBERS_FILE", str(registry))
    get = lambda n: json.loads(urllib.request.urlopen(f"{backend}/customers/lookup?phone={n}", timeout=3).read())
    assert get("4045550199")["registered"] and not get("4045550188")["registered"]
    registry.write_text("phone_number\n4045550199\n4045550188\n")
    assert get("4045550188")["registered"]


def test_backend_rejects_non_us_number_ending_in_registered_digits(backend):
    import json
    got = json.loads(urllib.request.urlopen(backend + "/customers/lookup?phone=%2B442125550101", timeout=3).read())
    assert got["registered"] is False


def test_backend_api_key_round_trip(backend, monkeypatch):
    """BACKEND_API_KEY is checked by the backend and sent by the agent: one value, both sides."""
    import urllib.error
    monkeypatch.setenv("BACKEND_API_KEY", "shared-secret")
    monkeypatch.setenv("API_BASE_URL", backend)
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(backend + "/customers/lookup?phone=2125550101", timeout=3)
    assert err.value.code == 401
    # True (not None) means the agent got an authorised answer from the backend, not the CSV fallback
    assert tools._lookup_backend("+12125550101") is True
    req = urllib.request.Request(backend + "/customers/lookup?phone=2125550101",
                                 headers={"Authorization": "Bearer wrong-secret"})
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req, timeout=3)
    assert err.value.code == 401


# ---------- agent: model factories, room options, agent object ----------
async def _build(provider):
    return agent.build_session(provider)


@pytest.mark.parametrize("provider,env,expect", [
    ("openai", {}, "gpt-realtime-2.1"),
    ("openai", {"OPENAI_REALTIME_MODEL": "gpt-realtime-2.1-mini"}, "gpt-realtime-2.1-mini"),
    ("openai-live", {}, "gpt-live-1"),
    ("gemini", {}, "gemini-3.8-live"),
    ("gemini", {"GEMINI_MODEL": "gemini-4-live"}, "gemini-4-live"),
    ("nova", {}, "amazon.nova-2-5-sonic"),
    ("nova", {"NOVA_VERSION": "2"}, "amazon.nova-2-sonic-v1:0"),
])
def test_session_factory(monkeypatch, provider, env, expect):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    session = asyncio.run(_build(provider))
    assert getattr(session.llm, "model", None) == expect


@pytest.mark.parametrize("provider", ["openai", "openai-live", "gemini", "nova"])
def test_session_carries_call_state_and_silence_timeout(monkeypatch, provider):
    monkeypatch.setenv("SILENCE_TIMEOUT_SECONDS", "7")
    state = CallState(provider=provider)
    async def build():
        return agent.build_session(provider, userdata=state)
    session = asyncio.run(build())
    assert session.userdata is state and session.options.user_away_timeout == 7


def test_bad_provider_and_nova_version(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "nope")
    with pytest.raises(RuntimeError):
        agent.provider()
    monkeypatch.setenv("NOVA_VERSION", "9")
    with pytest.raises(RuntimeError):
        asyncio.run(_build("nova"))


@pytest.mark.parametrize("provider", ["openai", "openai-live"])
def test_missing_openai_key(monkeypatch, provider):
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(RuntimeError):
        asyncio.run(_build(provider))


def test_room_options(monkeypatch):
    monkeypatch.setenv("SIP_ONLY", "true")
    o = agent.build_room_options("openai")
    assert o.participant_kinds == [rtc.ParticipantKind.PARTICIPANT_KIND_SIP]
    monkeypatch.setenv("SIP_ONLY", "false")
    # not given -> room_io falls back to its defaults, which accept browser (standard) participants
    from livekit.agents import utils
    assert not utils.is_given(agent.build_room_options("nova").participant_kinds)


def test_room_options_link_the_verified_caller():
    o = agent.build_room_options("nova", participant_identity="sip_+12125550101")
    assert o.participant_identity == "sip_+12125550101"


def test_agent_exposes_all_tools():
    a = agent.CallRoutingAgent(verified=True)
    names = {t.info.name for t in a.tools}
    assert names == {"get_registered_phone_numbers", "transfer_call"}
    assert "Row 6" in a.instructions and "Result: VERIFIED" in a.instructions
    assert "Result: UNVERIFIED" in agent.CallRoutingAgent(verified=False).instructions


# ---------- prompt ----------
def test_prompt_is_complete_and_mentions_every_tool_and_row():
    text = prompt.build_instructions(verified=False)
    for needle in ["get_registered_phone_numbers", "transfer_call", '"pts"', '"tso"', '"billing"',
                   "Row 1", "Row 2A", "Row 5", "Row 6", "invalid_final", "not_verified"]:
        assert needle in text
    assert "auto_verify_caller" not in text and "an PTS" not in text and "an TSO" not in text
    assert "Today is" not in text


def test_opening_line_follows_verification():
    assert prompt.VERIFIED_GREETING in prompt.opening_instructions(True)
    assert prompt.UNVERIFIED_GREETING in prompt.opening_instructions(False)


def test_direct_numbers_come_from_config(monkeypatch):
    text = prompt.build_instructions(verified=True)
    assert text.count("1-800-921-8101") >= 2 and "1-800-921-8103" in text
    monkeypatch.setenv("TSO_DIRECT_NUMBER", "1-800-555-0199")
    text = prompt.build_instructions(verified=True)
    assert "1-800-921-8102" not in text and text.count("1-800-555-0199") >= 3
    assert "1-800-555-0199" in prompt.max_duration_line()


# ---------- call control: silence, call limit, model failure, summary ----------
class FakeHandle:
    def __await__(self):
        return asyncio.sleep(0).__await__()


class FakeSession:
    def __init__(self):
        self.handlers, self.said, self.user_state = {}, [], "listening"
        self.history = types.SimpleNamespace(items=[])
        self.usage = types.SimpleNamespace(model_usage=[])

    def on(self, event, cb):
        self.handlers.setdefault(event, []).append(cb)

    def emit(self, event, **kw):
        for cb in self.handlers.get(event, []):
            cb(types.SimpleNamespace(**kw))

    def generate_reply(self, instructions, tool_choice=None, **kw):
        assert tool_choice == "none"
        self.said.append(instructions)
        return FakeHandle()


class FakeJob:
    def __init__(self, sip=None, participants=None):
        participants = participants if participants is not None else [sip_participant()]
        self.room = types.SimpleNamespace(name="call-test", remote_participants={p.identity: p for p in participants})
        self.api = types.SimpleNamespace(sip=sip or FakeSip())
        self.deleted = 0

    async def delete_room(self):
        self.deleted += 1


def controller(monkeypatch, sip=None, participants=None, **env):
    defaults = {"SILENCE_TIMEOUT_SECONDS": "0.05", "SILENCE_REPROMPTS": "1", "MAX_CALL_SECONDS": "60",
                "TRANSFER_TO_TSO": "+15550000002"}
    for k, v in {**defaults, **env}.items():
        monkeypatch.setenv(k, v)
    session, job = FakeSession(), FakeJob(sip, participants)
    c = call_control.CallController(session, job, CallState(provider="nova", room="call-test", verified=True))
    c.attach()
    return c, session, job


def test_silence_reprompts_then_hangs_up(monkeypatch):
    async def scenario():
        c, session, job = controller(monkeypatch)
        session.user_state = "away"
        session.emit("user_state_changed", old_state="listening", new_state="away")
        await asyncio.sleep(0.3)
        return c, session, job
    c, session, job = asyncio.run(scenario())
    assert session.said[0] == prompt.SILENCE_REPROMPT_INSTRUCTIONS
    assert prompt.SILENCE_GOODBYE_LINE in session.said[1] and len(session.said) == 2
    assert job.deleted == 1 and c.state.end_reason == "silence"


def test_caller_answering_the_reprompt_keeps_the_call(monkeypatch):
    async def scenario():
        c, session, job = controller(monkeypatch, SILENCE_TIMEOUT_SECONDS="0.2")
        session.user_state = "away"
        session.emit("user_state_changed", old_state="listening", new_state="away")
        await asyncio.sleep(0.05)
        session.user_state = "speaking"
        session.emit("user_state_changed", old_state="away", new_state="speaking")
        await asyncio.sleep(0.4)
        return c, session, job
    c, session, job = asyncio.run(scenario())
    assert session.said == [prompt.SILENCE_REPROMPT_INSTRUCTIONS]
    assert job.deleted == 0 and c.state.end_reason == "" and c.state.silence_prompts == 0


def test_no_silence_handling_during_a_transfer(monkeypatch):
    async def scenario():
        c, session, job = controller(monkeypatch)
        c.state.transferring = True
        session.emit("user_state_changed", old_state="listening", new_state="away")
        await asyncio.sleep(0.2)
        return session, job
    session, job = asyncio.run(scenario())
    assert session.said == [] and job.deleted == 0


def test_call_limit_transfers_to_tso(monkeypatch):
    async def scenario():
        sip = FakeSip()
        c, session, job = controller(monkeypatch, sip=sip, MAX_CALL_SECONDS="0.05")
        c.start()
        await asyncio.sleep(0.3)
        return c, session, job, sip
    c, session, job, sip = asyncio.run(scenario())
    assert prompt.max_duration_line() in session.said[0]
    assert sip.requests[0].transfer_to == "tel:+15550000002"
    assert c.state.end_reason == "max_duration" and c.state.route == "tso" and job.deleted == 0


def test_call_limit_hangs_up_if_transfer_fails(monkeypatch):
    async def scenario():
        exc = api.SipCallError("failed_precondition", "rejected", status=400)
        c, session, job = controller(monkeypatch, sip=FakeSip(exc), MAX_CALL_SECONDS="0.05")
        c.start()
        await asyncio.sleep(0.3)
        return c, job
    c, job = asyncio.run(scenario())
    assert c.state.transfer_result == "error" and job.deleted == 1


def test_model_failure_transfers_to_tso_without_speaking(monkeypatch):
    from livekit.agents.voice.events import CloseReason

    async def scenario():
        sip = FakeSip()
        c, session, job = controller(monkeypatch, sip=sip)
        session.emit("close", reason=CloseReason.ERROR, error=RuntimeError("model gone"))
        await c.finish()
        return c, session, sip
    c, session, sip = asyncio.run(scenario())
    assert session.said == [] and len(sip.requests) == 1
    assert c.state.end_reason == "model_error" and c.state.transfer_result == "transferred"


def test_normal_close_does_nothing(monkeypatch):
    from livekit.agents.voice.events import CloseReason

    async def scenario():
        sip = FakeSip()
        c, session, job = controller(monkeypatch, sip=sip)
        session.emit("close", reason=CloseReason.PARTICIPANT_DISCONNECTED, error=None)
        await asyncio.sleep(0.05)
        return job, sip
    job, sip = asyncio.run(scenario())
    assert not sip.requests and job.deleted == 0


def test_model_failure_after_transfer_is_ignored(monkeypatch):
    async def scenario():
        sip = FakeSip()
        c, session, job = controller(monkeypatch, sip=sip)
        c.state.end_reason = "transferred"
        await c.fallback("model_error")
        return sip
    assert not asyncio.run(scenario()).requests


def test_call_summary(monkeypatch, caplog):
    async def scenario():
        c, session, job = controller(monkeypatch)
        session.emit("agent_state_changed", old_state="listening", new_state="speaking")
        session.history.items = [
            types.SimpleNamespace(role="user", metrics={}),
            types.SimpleNamespace(role="assistant", metrics={"e2e_latency": 0.8}),
            types.SimpleNamespace(role="assistant", metrics={"e2e_latency": 1.2}),
        ]
        c.state.verified_by, c.state.route, c.state.transfer_result = "caller_id", "pts", "transferred"
        c.state.end_reason = "transferred"
        with caplog.at_level("INFO", logger="phone-assistant"):
            await c.finish()
    asyncio.run(scenario())
    import json
    line = next(r.getMessage() for r in caplog.records if "[call_summary]" in r.getMessage())
    data = json.loads(line.split("[call_summary] ", 1)[1])
    assert data["provider"] == "nova" and data["route"] == "pts" and data["end_reason"] == "transferred"
    assert data["replies_measured"] == 2 and data["e2e_latency_avg_s"] == 1.0 and data["e2e_latency_max_s"] == 1.2
    assert data["first_audio_s"] is not None
    assert not re.search(r"\d{10}", line), "summary must not contain phone numbers"


# ---------- worker CLI + telephony script ----------
def run(*args, env_extra=None):
    import os
    env = {**os.environ, **(env_extra or {})}
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, timeout=90, cwd=ROOT, env=env)


def test_worker_cli_boots():
    r = run("src/agent.py", "--help")
    assert r.returncode == 0 and "start" in r.stdout + r.stderr


def test_worker_rejects_bad_provider():
    r = run("src/agent.py", "start", env_extra={"MODEL_PROVIDER": "bogus"})
    assert r.returncode != 0 and "MODEL_PROVIDER" in r.stderr


def test_browser_token_dispatches_the_agent(monkeypatch, capsys):
    """Regression: an explicit agent_name disables auto-dispatch, so the token must request the agent."""
    import generate_token
    monkeypatch.setenv("MODEL_PROVIDER", "gemini")
    monkeypatch.delenv("AGENT_NAME", raising=False)
    claims = api.TokenVerifier("k", "s" * 32).verify(generate_token.generate_token())
    assert [a.agent_name for a in claims.room_config.agents] == ["call-routing-gemini"]
    assert claims.video.room.startswith("test-") and claims.video.room_join
    other = api.TokenVerifier("k", "s" * 32).verify(generate_token.generate_token())
    assert other.video.room != claims.video.room  # fresh room each run, so the dispatch applies
    monkeypatch.setenv("AGENT_NAME", "custom-agent")
    claims = api.TokenVerifier("k", "s" * 32).verify(generate_token.generate_token("r1", "u1"))
    assert [a.agent_name for a in claims.room_config.agents] == ["custom-agent"]
    assert claims.video.room == "r1" and claims.identity == "u1"


def test_telephony_script_requires_numbers():
    r = run("scripts/setup_telephony.py", "--help")
    assert r.returncode == 0 and "--providers" in r.stdout


# ---------- config consistency ----------
def test_env_example_covers_every_env_var_in_code():
    src = "\n".join(p.read_text(encoding="utf-8") for p in [*ROOT.glob("src/*.py"), ROOT / "scripts/setup_telephony.py"])
    used = set(re.findall(r'(?:getenv|environ\.get)\(\s*[f]?"([A-Z0-9_]+)"', src)) | set(re.findall(r'"(TRANSFER_[A-Z_]+|GEMINI_[A-Z_]+)"', src))
    declared = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", (ROOT / "env.example").read_text(), re.M))
    external = {"LOG_LEVEL"}  # present anyway
    missing = {u for u in used if u not in declared and not u.startswith(("SIP_PHONE_NUMBERS_",))} - external
    assert not missing, f"undocumented env vars: {sorted(missing)}"


def test_requirements_cover_plugins():
    req = (ROOT / "requirements.txt").read_text()
    for pkg in ("livekit-agents", "livekit-plugins-openai", "livekit-plugins-google", "livekit-plugins-aws", "python-dotenv"):
        assert pkg in req


# ---------- agent entrypoint wiring (fake job and session, no LiveKit server) ----------
class FakeEntrypointSession(FakeSession):
    def __init__(self, fail=False):
        super().__init__()
        self.fail, self.started_with = fail, None

    async def start(self, room, agent, room_options):
        if self.fail:
            raise RuntimeError("model connection refused")
        self.started_with = (agent, room_options)


class FakeJobContext(FakeJob):
    def __init__(self, caller, sip=None):
        super().__init__(sip, [caller])
        self.caller, self.shutdown_callbacks, self.waited_kind = caller, [], "unset"

    async def wait_for_participant(self, kind=None):
        self.waited_kind = kind
        return self.caller

    def add_shutdown_callback(self, cb):
        self.shutdown_callbacks.append(cb)


def run_entrypoint(monkeypatch, caller, fail=False, sip=None):
    created = {}

    def fake_build(name, userdata=None):
        created["session"] = FakeEntrypointSession(fail)
        created["state"] = userdata
        return created["session"]

    monkeypatch.setattr(agent, "build_session", fake_build)
    monkeypatch.setenv("MAX_CALL_SECONDS", "60")
    monkeypatch.setenv("TRANSFER_TO_TSO", "+15550000002")
    ctx = FakeJobContext(caller, sip)

    async def go():
        await agent.entrypoint(ctx)
        for cb in ctx.shutdown_callbacks:
            await cb()
    asyncio.run(go())
    return ctx, created["session"], created["state"]


def test_entrypoint_verifies_before_the_model_speaks(monkeypatch):
    monkeypatch.setenv("SIP_ONLY", "true")
    ctx, session, state = run_entrypoint(monkeypatch, sip_participant(phone="+12125550101"))
    assert ctx.waited_kind == [rtc.ParticipantKind.PARTICIPANT_KIND_SIP]
    assert state.verified and state.verified_by == "caller_id"
    started_agent, room_options = session.started_with
    assert "Result: VERIFIED" in started_agent.instructions
    assert room_options.participant_identity == "sip_+15551230000"
    # the very first thing said is the verified Row 1 line
    assert session.said == [prompt.opening_instructions(True)]


def test_entrypoint_unverified_caller_is_asked_for_number(monkeypatch):
    ctx, session, state = run_entrypoint(monkeypatch, sip_participant(phone="+19999999999"))
    assert not state.verified and state.caller_id_present
    assert session.said == [prompt.opening_instructions(False)]


def test_entrypoint_model_start_failure_transfers_to_tso(monkeypatch):
    sip = FakeSip()
    ctx, session, state = run_entrypoint(monkeypatch, sip_participant(phone="+12125550101"), fail=True, sip=sip)
    assert sip.requests[0].transfer_to == "tel:+15550000002"
    assert state.end_reason == "model_start_failed" and state.transfer_result == "transferred"
    assert session.said == []
