"""Phase 0 hardening: one transfer per call, timeouts on LiveKit calls, structured transfer detail,
account status, and config that carries no address or secret. Offline; no real service is contacted."""
import asyncio
import re
import types
from pathlib import Path

import pytest
from livekit import api

import call_control
import prompt
import tools
from tools import CallState

from test_e2e import (  # noqa: E402  (shared fakes)
    FakeJob,
    FakeRunCtx,
    FakeSession,
    FakeSip,
    call,
    controller,
    job_ctx,
    patch_ctx,  # noqa: F401  (pytest fixture, defined in test_e2e)
    sip_participant,
)

ROOT = Path(__file__).resolve().parent.parent


class SlowSip(FakeSip):
    """A LiveKit transfer API that takes `delay` seconds, so two requests can overlap."""

    def __init__(self, delay, **kw):
        super().__init__(**kw)
        self.delay = delay

    async def transfer_sip_participant(self, req):
        await asyncio.sleep(self.delay)
        await super().transfer_sip_participant(req)


# ---------- 1.9 one transfer per call ----------
def test_two_overlapping_transfer_requests_send_one_refer(monkeypatch, patch_ctx):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    sip = SlowSip(0.1)
    patch_ctx(job_ctx([sip_participant()], sip))
    ctx = FakeRunCtx()

    async def both():
        return await asyncio.gather(
            call(tools.transfer_to_pts, ctx=ctx), call(tools.transfer_to_pts, ctx=ctx)
        )

    results = asyncio.run(both())
    assert sorted(results) == ["already_in_progress", "transferred"]
    assert len(sip.requests) == 1


def test_different_transfer_tools_cannot_overlap_either(monkeypatch, patch_ctx):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    monkeypatch.setenv("TRANSFER_TO_BILLING", "+15550000003")
    sip = SlowSip(0.1)
    patch_ctx(job_ctx([sip_participant()], sip))
    ctx = FakeRunCtx()

    async def both():
        return await asyncio.gather(
            call(tools.transfer_to_pts, ctx=ctx), call(tools.transfer_to_billing, ctx=ctx)
        )

    assert sorted(asyncio.run(both())) == ["already_in_progress", "transferred"]
    assert len(sip.requests) == 1


def test_no_second_transfer_after_a_successful_one(monkeypatch, patch_ctx):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    sip = FakeSip()
    patch_ctx(job_ctx([sip_participant()], sip))
    ctx = FakeRunCtx()
    assert asyncio.run(call(tools.transfer_to_pts, ctx=ctx)) == "transferred"
    assert asyncio.run(call(tools.transfer_to_pts, ctx=ctx)) == "already_in_progress"
    assert len(sip.requests) == 1


def test_a_failed_transfer_can_be_retried(monkeypatch, patch_ctx):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    sip = FakeSip(api.SipCallError("failed_precondition", "rejected", status=400))
    patch_ctx(job_ctx([sip_participant()], sip))
    ctx = FakeRunCtx()
    assert asyncio.run(call(tools.transfer_to_pts, ctx=ctx)) == "error"
    sip.exc = None
    assert asyncio.run(call(tools.transfer_to_pts, ctx=ctx)) == "transferred"
    assert len(sip.requests) == 2


def test_fallback_does_not_send_a_second_refer_while_the_model_transfers(monkeypatch):
    async def scenario():
        sip = FakeSip()
        c, _session, _job = controller(monkeypatch, sip=sip)
        c.state.transferring = True  # the model's own transfer is running
        await c.fallback("model_error")
        return sip

    assert not asyncio.run(scenario()).requests


# ---------- 1.10 structured transfer detail ----------
@pytest.mark.parametrize(
    "setup,detail",
    [
        ("no_target", "no_target"),
        ("no_sip", "no_sip_participant"),
        ("rejected", "carrier_rejected"),
        ("unsupported", "unsupported_phone_number_type"),
        ("server_error", "server_error"),
    ],
)
def test_failed_transfer_records_the_reason(monkeypatch, patch_ctx, setup, detail):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    participants = [sip_participant()]
    exc = None
    if setup == "no_target":
        monkeypatch.delenv("TRANSFER_TO_PTS", raising=False)
        monkeypatch.delenv("TRANSFER_PTS_NUMBER", raising=False)
    elif setup == "no_sip":
        participants = []
    elif setup == "rejected":
        exc = api.SipCallError("failed_precondition", "rejected", status=400)
    elif setup == "unsupported":
        exc = api.ServerError("unimplemented", "We don't yet support transfers for this phone number type", status=501)
    elif setup == "server_error":
        exc = api.ServerError("internal", "boom", status=500)
    patch_ctx(job_ctx(participants, FakeSip(exc)))
    state = CallState(verified=True)
    asyncio.run(call(tools.transfer_to_pts, ctx=FakeRunCtx(state=state)))
    assert state.transfer_detail == detail


def test_summary_carries_transfer_detail(monkeypatch):
    c, _s, _j = controller(monkeypatch)
    c.state.transfer_detail = "timeout"
    assert c.summary()["transfer_detail"] == "timeout"


# ---------- 1.11 timeouts on LiveKit calls ----------
def test_transfer_gives_up_when_livekit_does_not_answer(monkeypatch, patch_ctx):
    monkeypatch.setenv("TRANSFER_TO_PTS", "+15550000001")
    monkeypatch.setenv("TRANSFER_API_TIMEOUT", "0.05")
    patch_ctx(job_ctx([sip_participant()], SlowSip(5)))
    state = CallState(verified=True)
    result = asyncio.run(call(tools.transfer_to_pts, ctx=FakeRunCtx(state=state)))
    assert result == "error" and state.transfer_detail == "timeout"
    assert not state.transferring and state.end_reason == ""  # the call can still be helped


def test_hang_up_gives_up_when_livekit_does_not_answer(monkeypatch):
    class HangingJob(FakeJob):
        async def delete_room(self):
            await asyncio.sleep(5)

    async def scenario():
        monkeypatch.setenv("HANGUP_API_TIMEOUT", "0.05")
        job = HangingJob()
        c = call_control.CallController(FakeSession(), job, CallState(verified=True))
        await asyncio.wait_for(c.hang_up("silence"), timeout=1)
        return c

    assert asyncio.run(scenario()).state.end_reason == "silence"


# ---------- prompt ----------
def test_prompt_tells_the_model_not_to_retry_a_running_transfer():
    text = prompt.build_instructions(True)
    assert "already_in_progress" in text and "do not call any transfer tool again" in text


# ---------- backend: account status ----------
@pytest.fixture
def lookup(tmp_path, monkeypatch):
    import importlib
    import sys

    sys.path.insert(0, str(ROOT / "backend"))
    main = importlib.import_module("main")
    csv_file = tmp_path / "customers.csv"
    csv_file.write_text(
        "phone_number,customer_name,account_status\n"
        "2125550101,Active Person,active\n"
        "2125550102,Suspended Person,suspended\n"
        "2125550103,No Status Person,\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("REGISTERED_NUMBERS_FILE", str(csv_file))
    monkeypatch.delenv("BACKEND_API_KEY", raising=False)
    return main.customers_lookup


def test_active_account_is_registered(lookup):
    assert lookup(phone="2125550101", _=None).registered is True


def test_suspended_account_is_not_registered(lookup):
    result = lookup(phone="2125550102", _=None)
    assert result.registered is False and result.account_status == "suspended"


def test_blank_status_counts_as_active(lookup):
    assert lookup(phone="2125550103", _=None).registered is True


def test_registered_statuses_are_configurable(lookup, monkeypatch):
    monkeypatch.setenv("REGISTERED_STATUSES", "active, suspended")
    assert lookup(phone="2125550102", _=None).registered is True


# ---------- config carries no machine address and no secret ----------
def test_livekit_config_has_no_address_or_secret():
    text = (ROOT / "config" / "livekit.yaml").read_text()
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert "node_ip" not in code and "devsecret" not in code and "keys:" not in code
    assert not re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", code)


def test_compose_takes_address_and_keys_from_the_environment():
    text = (ROOT / "docker-compose.yml").read_text()
    assert "${NODE_IP" in text and "${LIVEKIT_KEYS" in text
    assert "devsecret" not in text


# ---------- 1.12 recovery from a recoverable model error ----------
class RecoverySession(FakeSession):
    """FakeSession whose generate_reply also accepts the plain retry (no instructions)."""

    def __init__(self):
        super().__init__()
        self.agent_state, self.retries = "listening", 0

    def generate_reply(self, instructions=None, tool_choice=None, **kw):
        if instructions is None:
            self.retries += 1
            return None
        return super().generate_reply(instructions, tool_choice, **kw)


def _recovery_controller(monkeypatch, **env):
    c, _, job = controller(monkeypatch, **env)
    session = RecoverySession()
    session.user_state = "listening"
    session.history = types.SimpleNamespace(items=[types.SimpleNamespace(role="user")])
    c.session = session
    c.attach()
    monkeypatch.setattr(call_control, "RECOVERY_SETTLE_SECONDS", 0.01)
    return c, session, job


def _model_error(session, recoverable=True, type_="realtime_model_error"):
    session.emit("error", error=types.SimpleNamespace(type=type_, recoverable=recoverable), source=None)


def test_recoverable_model_error_says_filler_then_retries(monkeypatch):
    async def go():
        c, session, _ = _recovery_controller(monkeypatch)
        _model_error(session)
        await asyncio.sleep(0.1)
        return c, session

    c, session = asyncio.run(go())
    assert session.retries == 1 and len(session.said) == 1
    assert prompt.RECOVERY_FILLER_LINE in session.said[0]
    assert c.state.model_recoveries == 1


def test_burst_of_errors_is_one_recovery(monkeypatch):
    async def go():
        c, session, _ = _recovery_controller(monkeypatch)
        for _ in range(4):
            _model_error(session)
        await asyncio.sleep(0.1)
        return session

    assert asyncio.run(go()).retries == 1


@pytest.mark.parametrize("setup", ["speaking", "thinking", "answered"])
def test_no_recovery_when_the_model_is_not_owing_a_reply(monkeypatch, setup):
    async def go():
        c, session, _ = _recovery_controller(monkeypatch)
        if setup == "answered":
            session.history.items.append(types.SimpleNamespace(role="assistant"))
        else:
            session.agent_state = setup
        _model_error(session)
        await asyncio.sleep(0.1)
        return c, session

    c, session = asyncio.run(go())
    assert session.retries == 0 and not session.said and c.state.model_recoveries == 0


@pytest.mark.parametrize("error", [
    dict(recoverable=False), dict(type_="tts_error"), dict(type_="stt_error"),
])
def test_unrelated_or_unrecoverable_errors_do_not_trigger_recovery(monkeypatch, error):
    async def go():
        c, session, _ = _recovery_controller(monkeypatch)
        _model_error(session, **error)
        await asyncio.sleep(0.1)
        return session

    assert asyncio.run(go()).retries == 0


def test_no_recovery_while_a_transfer_is_in_progress(monkeypatch):
    async def go():
        c, session, _ = _recovery_controller(monkeypatch)
        c.state.transferring = True
        _model_error(session)
        await asyncio.sleep(0.1)
        return session

    assert asyncio.run(go()).retries == 0


def test_repeated_errors_past_the_cap_hand_the_caller_to_a_human(monkeypatch):
    sip = FakeSip()

    async def go():
        c, session, job = _recovery_controller(monkeypatch, sip=sip, MODEL_RECOVERY_MAX="2")
        for _ in range(3):
            _model_error(session)
            await asyncio.sleep(0.1)
        return c, session

    c, session = asyncio.run(go())
    assert session.retries == 2 and c.state.model_recoveries == 2
    assert len(sip.requests) == 1  # the third error sends the caller to TSO
    assert c.state.end_reason


# ---------- international phone numbers ----------
@pytest.mark.parametrize("env_cc,raw,want", [
    ("44", "020 7946 0958", "+442079460958"),
    ("44", "+1 212 555 0101", "+12125550101"),
    ("44", "+44 20 7946 0958", "+442079460958"),
    ("1", "(212) 555-0101", "+12125550101"),
])
def test_default_country_code_applies_only_without_a_plus(monkeypatch, env_cc, raw, want):
    monkeypatch.setenv("DEFAULT_COUNTRY_CODE", env_cc)
    assert tools.normalize_phone_number(raw) == want
    import sys
    sys.path.insert(0, str(ROOT / "backend"))
    try:
        import importlib
        assert importlib.import_module("main")._normalize_phone(raw) == want
    finally:
        sys.path.remove(str(ROOT / "backend"))


def test_non_us_caller_is_verified_against_an_e164_registry(monkeypatch, tmp_path):
    registry = tmp_path / "r.csv"
    registry.write_text("phone_number\n+442079460958\n2125550101\n")
    monkeypatch.setenv("REGISTERED_NUMBERS_FILE", str(registry))
    monkeypatch.delenv("API_BASE_URL", raising=False)
    monkeypatch.delenv("REGISTERED_PHONE_NUMBERS", raising=False)
    assert asyncio.run(tools.is_registered("+44 20 7946 0958")) is True
    assert asyncio.run(tools.is_registered("+12125550101")) is True
    assert asyncio.run(tools.is_registered("+44 20 7946 0959")) is False
