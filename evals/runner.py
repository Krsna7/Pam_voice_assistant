"""Offline scenario runner (feature 7.6).

Drives the real tools and CallState with scripted caller behaviour and checks the END STATE, not the
wording. No model, no network, no keys: a fake LiveKit stands in for the SIP transfer.
Live-model runs are a separate step and need provider keys.

    python evals/runner.py            # run every scenario in evals/scenarios, exit 1 on any failure
    python evals/runner.py S-001      # run one
"""
from __future__ import annotations

import asyncio
import os
import sys
import types
from contextlib import contextmanager
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import tools  # noqa: E402
from livekit import rtc  # noqa: E402
from tools import CallState  # noqa: E402

SCENARIO_DIR = Path(__file__).resolve().parent / "scenarios"
TOOLS = {
    "get_registered_phone_numbers": tools.get_registered_phone_numbers,
    "transfer_call": tools.transfer_call,
    "service_info": tools.service_info,
    "take_message": tools.take_message,
    "answer_question": tools.answer_question,
    "business_hours": tools.business_hours,
    "transfer_to_pts": tools.transfer_to_pts,
    "transfer_to_tso": tools.transfer_to_tso,
    "transfer_to_billing": tools.transfer_to_billing,
}
import tempfile  # noqa: E402

_STORE = tempfile.mkdtemp(prefix="voice-agent-eval-")
DEFAULT_ENV = {
    "MESSAGES_DIR": _STORE + "/messages",
    "HANDOFFS_DIR": _STORE + "/handoffs",
    "REGISTERED_NUMBERS_FILE": "data/registered_numbers.sample.csv",
    "TRANSFER_TO_PTS": "+15550000001",
    "TRANSFER_TO_TSO": "+15550000002",
    "TRANSFER_TO_BILLING": "+15550000003",
    "TRANSFER_PLAYOUT_TIMEOUT": "0.2",
    "DEMO_DENTAL_FRONT_DESK": "+15550000009",
    "DEMO_DENTAL_ONCALL": "+15550000008",
}


class FakeSip:
    def __init__(self, error=None, delay=0.0):
        self.requests, self.error, self.delay = [], error, delay

    async def transfer_sip_participant(self, req):
        await asyncio.sleep(self.delay)
        self.requests.append(req)
        if self.error:
            raise self.error


class FakeCtx:
    def __init__(self, state):
        self.userdata = state

    async def wait_for_playout(self):
        return None


@contextmanager
def _env(values):
    old = {k: os.environ.get(k) for k in values}
    os.environ.update({k: str(v) for k, v in values.items()})
    for k in ("API_BASE_URL", "REGISTERED_PHONE_NUMBERS"):
        old.setdefault(k, os.environ.get(k))
        os.environ.pop(k, None)
    try:
        yield
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def load(only: str | None = None) -> list[dict]:
    out = []
    for path in sorted(SCENARIO_DIR.glob("*.yaml")):
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            if doc and (only is None or doc["id"] == only):
                doc["_file"] = path.name
                out.append(doc)
    return out


async def _run(sc: dict) -> list[str]:
    """Returns a list of failure messages (empty = pass)."""
    fails: list[str] = []
    sip = FakeSip(error=_sip_error(sc.get("sip_error")), delay=float(sc.get("sip_delay", 0)))
    participants = []
    if sc.get("sip_participant", True):
        attrs = {"sip.phoneNumber": sc["caller_id"]} if sc.get("caller_id") else {}
        participants.append(types.SimpleNamespace(
            identity="sip_caller", attributes=attrs, kind=rtc.ParticipantKind.PARTICIPANT_KIND_SIP))
    job = types.SimpleNamespace(
        room=types.SimpleNamespace(name="eval", remote_participants={p.identity: p for p in participants}),
        api=types.SimpleNamespace(sip=sip))
    tools.get_job_context = lambda: job  # type: ignore[assignment]

    state = CallState(provider="eval", room="eval")
    profile = None
    if sc.get("profile"):
        import business_profile as bp
        profile = bp.registry().by_id[sc["profile"]].model_copy(deep=True)
        for route, always in (sc.get("target_open") or {}).items():  # pin hours so the run is deterministic
            profile.transfer_targets[route].hours = bp.Hours(always_open=bool(always), weekly={})
        state.profile, state.tenant_id = profile, profile.tenant_id
        state.verification_required = profile.verification.required
        state.max_attempts = profile.limits.max_phone_attempts
    if participants and (profile is None or profile.verification.required):
        state.caller_id_present, state.verified = await tools.verify_caller_id(participants[0])
        state.verified_by = "caller_id" if state.verified else ""
    ctx = FakeCtx(state)

    for i, step in enumerate(sc.get("steps", []), 1):
        fn = TOOLS[step["tool"]]
        args = step.get("args", [])
        n = int(step.get("parallel", 1))
        results = await asyncio.gather(*[
            (fn._func(ctx, *args) if hasattr(fn, "_func") else fn(ctx, *args)) for _ in range(n)])
        want = step.get("expect")
        if "contains" in step:
            if step["contains"] not in results[0]:
                fails.append(f"step {i} {step['tool']}: {results[0]!r} lacks {step['contains']!r}")
        if want is not None:
            want_list = want if isinstance(want, list) else [want]
            if sorted(results) != sorted(want_list) if n > 1 else results[0] not in want_list:
                fails.append(f"step {i} {step['tool']}: got {results}, expected {want}")

    for key, want in (sc.get("expect") or {}).items():
        got = len(sip.requests) if key == "transfers" else getattr(state, key, "<no such field>")
        if got != want:
            fails.append(f"end state {key}: got {got!r}, expected {want!r}")
    return fails


def _sip_error(name):
    if not name:
        return None
    from livekit import api
    if name == "carrier_rejected":
        return api.SipCallError("failed_precondition", "rejected", status=400,
                                metadata={"sip_status_code": "603", "sip_transfer_reason": "STR_REJECTED"})
    return RuntimeError(name)


def run_scenario(sc: dict) -> list[str]:
    with _env({**DEFAULT_ENV, **(sc.get("env") or {})}):
        return asyncio.run(_run(sc))


def main(argv: list[str]) -> int:
    scenarios = load(argv[0] if argv else None)
    if not scenarios:
        print("no scenarios found")
        return 1
    failed = 0
    for sc in scenarios:
        fails = run_scenario(sc)
        failed += bool(fails)
        print(f"{'FAIL' if fails else 'ok  '} {sc['id']}  {sc.get('title', '')}")
        for f in fails:
            print(f"       - {f}")
    print(f"\n{len(scenarios) - failed}/{len(scenarios)} scenarios passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
