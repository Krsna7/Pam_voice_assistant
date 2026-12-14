import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import healthcheck  # noqa: E402
import capacity  # noqa: E402
import tracing  # noqa: E402


def test_healthcheck_blocks_without_keys_and_is_ready_with_them(monkeypatch, tmp_path):
    for k in ("OPENAI_API_KEY", "LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"):
        monkeypatch.delenv(k, raising=False)
    for env in ("MESSAGES_DIR", "CALLS_DIR", "AUDIT_DIR", "BOOKINGS_DIR", "PORTAL_DIR"):
        monkeypatch.setenv(env, str(tmp_path / env))
    monkeypatch.setenv("MODEL_PROVIDER", "openai")
    monkeypatch.setenv("DEFAULT_PROFILE", "demo_dental")
    res = healthcheck.checks()
    assert healthcheck.verdict(res) == 1
    failed = {r["check"] for r in res if not r["ok"] and r["level"] == "block"}
    assert {"model_provider_key", "livekit_settings"} <= failed
    blob = json.dumps(res)
    assert "sk-" not in blob
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("LIVEKIT_URL", "ws://localhost:7880")
    monkeypatch.setenv("LIVEKIT_API_KEY", "k")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "s")
    res = healthcheck.checks()
    assert all(r["ok"] for r in res if r["check"] in ("model_provider_key", "livekit_settings", "profiles_load") or r["check"].startswith("writable"))


def test_healthcheck_rejects_unknown_provider(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "nope")
    res = healthcheck.checks()
    assert any(r["check"] == "model_provider" and not r["ok"] for r in res)


def test_healthcheck_script_exit_code_and_json(tmp_path):
    env = {"PATH": "/usr/bin:/bin", "MODEL_PROVIDER": "openai", "DEFAULT_PROFILE": "demo_dental"}
    for e in ("MESSAGES_DIR", "CALLS_DIR", "AUDIT_DIR", "BOOKINGS_DIR", "PORTAL_DIR"):
        env[e] = str(tmp_path / e)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "healthcheck.py"), "--json"], capture_output=True, text=True, env=env, cwd=tmp_path)
    assert r.returncode == 1, r.stderr
    assert json.loads(r.stdout)["status"] == "blocked"


def test_capacity_math():
    p = capacity.plan(400, 3, peak_share=0.15, peak_hours=2, margin=0.3, calls_per_worker=10, cost_per_minute=0.2)
    assert p["peak_concurrent"] == 1.5 and p["planned_concurrent"] == 2 and p["workers"] == 2
    assert p["minutes_per_month"] == 36000 and p["model_cost_per_month"] == 7200.0
    big = capacity.plan(20000, 4, calls_per_worker=10)
    assert big["workers"] > p["workers"] and big["sip_trunk_channels"] == big["planned_concurrent"]
    with pytest.raises(ValueError):
        capacity.plan(0, 3)
    with pytest.raises(ValueError):
        capacity.plan(10, 3, peak_share=2)


def test_tracing_is_off_by_default_and_never_breaks():
    tracing.setup()
    with tracing.span("x", {"action": "a"}) as sp:
        sp.set("status", "ok")
    with pytest.raises(ValueError):
        with tracing.span("y"):
            raise ValueError("boom")  # errors pass through


def test_tracing_spans_carry_no_personal_data():
    pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exp = InMemorySpanExporter()
    assert tracing.setup(exporter=exp)
    try:
        with tracing.span("action.run", {"action": "book", "phone_number": "+15555550123", "caller_name": "Pat", "note": "card 4111 1111 1111 1111 ok", "n": 3}) as sp:
            sp.set("status", "ok")
            sp.set("email", "a@b.example")
        spans = exp.get_finished_spans()
        attrs = dict(spans[0].attributes)
        assert attrs["action"] == "book" and attrs["status"] == "ok" and attrs["n"] == 3
        assert "phone_number" not in attrs and "caller_name" not in attrs and "email" not in attrs
        assert "4111" not in attrs["note"]
        with pytest.raises(RuntimeError):
            with tracing.span("bad"):
                raise RuntimeError("secret detail +15555550123")
        assert dict(exp.get_finished_spans()[-1].attributes)["error.type"] == "RuntimeError"
    finally:
        tracing._tracer = None


def test_actions_emit_spans():
    pytest.importorskip("opentelemetry.sdk.trace")
    import asyncio
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    import actions

    exp = InMemorySpanExporter()
    tracing.setup(exporter=exp)
    try:
        layer = actions.ActionLayer.__new__(actions.ActionLayer)
        layer.specs = {}
        res = asyncio.run(layer.run("nothing", {}))
        assert res.status == "refused"
        assert exp.get_finished_spans()[0].name == "action.run" and dict(exp.get_finished_spans()[0].attributes)["status"] == "refused"
    finally:
        tracing._tracer = None
