"""Retention, export and erasure (Phase 9) and the Phase 8 scripts. Offline."""
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import booking
import callers
import messages
import observability as ob
import outbound
import retention
import security
from test_phases_4_6 import stack_profile

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 6, 1, tzinfo=timezone.utc)


def put(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def seed(tmp_path, monkeypatch, tenant="brightside"):
    for k, d in (("MESSAGES_DIR", "m"), ("HANDOFFS_DIR", "h"), ("INTAKES_DIR", "i"), ("CALLS_DIR", "c"), ("BOOKINGS_DIR", "b"), ("CALLERS_DIR", "k"), ("AUDIT_DIR", "a")):
        monkeypatch.setenv(k, str(tmp_path / d))
    old, new = (NOW - timedelta(days=400)).isoformat(), (NOW - timedelta(days=5)).isoformat()
    me = security.caller_key("+14155550134")
    put(messages._tenant_file(tmp_path / "m", tenant), [{"id": "m1", "ts": old, "callback_number": "+14155550134", "message": "x"},
                                                        {"id": "m2", "ts": new, "callback_number": "+14155550999", "message": "y"},
                                                        {"id": "m3", "ts": new, "callback_number": "+14155550134", "message": "z"}])
    put(messages._tenant_file(tmp_path / "h", tenant), [{"ts": old, "route": "a"}, {"ts": new, "route": "b"}])
    put(messages._tenant_file(tmp_path / "i", tenant), [{"id": "f1", "ts": new, "answers": {"phone": "+14155550134", "name": "Ann"}}, {"id": "f2", "ts": new, "answers": {"phone": "+14155550999"}}])
    put(messages._tenant_file(tmp_path / "c", tenant), [{"ts": old, "outcome": "x"}, {"ts": new, "outcome": "y"}])
    put(booking._file(tenant, "bookings"), [{"id": "b1", "ts": new, "caller": me, "status": "booked", "start": new}, {"id": "b2", "ts": new, "caller": "other", "status": "booked", "start": new}])
    callers.remember(tenant, "+14155550134", topic="cleaning", now=NOW)
    p = stack_profile(memory={"enabled": True}, retention={"messages_days": 90, "handoffs_days": 90, "calls_days": 365, "intakes_days": 365})
    return p


def test_purge_removes_only_what_is_past_retention(tmp_path, monkeypatch):
    p = seed(tmp_path, monkeypatch)
    dry = retention.purge(p, now=NOW, dry_run=True)
    assert dry["messages"] == 1 and dry["handoffs"] == 1 and dry["calls"] == 1 and dry["intakes"] == 0
    assert len(retention._read(messages._tenant_file(tmp_path / "m", "brightside"))) == 3  # a dry run deletes nothing
    done = retention.purge(p, now=NOW, dry_run=False)
    assert done["messages"] == 1
    assert [r["id"] for r in retention._read(messages._tenant_file(tmp_path / "m", "brightside"))] == ["m2", "m3"]


def test_zero_days_means_not_kept_at_all(tmp_path, monkeypatch):
    p = seed(tmp_path, monkeypatch)
    p2 = p.model_copy(update={"retention": p.retention.model_copy(update={"messages_days": 0})})
    retention.purge(p2, now=NOW, dry_run=False)
    assert retention._read(messages._tenant_file(tmp_path / "m", "brightside")) == []


def test_export_and_erase_one_caller_only(tmp_path, monkeypatch):
    p = seed(tmp_path, monkeypatch)
    t = p.tenant_id
    got = retention.export_caller(t, "+1 (415) 555-0134", actor="owner@acme")
    assert {"messages", "intakes", "bookings", "memory"} <= set(got) and len(got["messages"]) == 2
    gone = retention.erase_caller(t, "+14155550134", actor="owner@acme")
    assert gone["messages"] == 2 and gone["intakes"] == 1 and gone["bookings"] == 1 and gone["memory"] == 1
    assert [r["id"] for r in retention._read(messages._tenant_file(tmp_path / "m", t))] == ["m2"]  # someone else's stays
    assert retention.export_caller(t, "+14155550134") == {}
    log = (tmp_path / "a" / "access-brightside.jsonl").read_text()
    assert "erase_caller" in log and "export_caller" in log and "4155550134" not in log


def test_the_do_not_call_list_survives_erasure(tmp_path, monkeypatch):
    p = seed(tmp_path, monkeypatch)
    monkeypatch.setenv("OUTBOUND_DIR", str(tmp_path / "o"))
    dnc = outbound.Dnc()
    dnc.add("+14155550134")
    retention.erase_caller(p.tenant_id, "+14155550134")
    assert outbound.Dnc().contains("+14155550134")


def run_script(*args, env=None):
    import os
    e = {**os.environ, "DEFAULT_PROFILE": "", **(env or {})}
    return subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True, env=e, timeout=120)


def test_report_script_renders_with_definitions(tmp_path, monkeypatch):
    monkeypatch.setenv("CALLS_DIR", str(tmp_path))
    import report_helper
    assert "No calls" in report_helper.render([])
    text = report_helper.render(report_helper.records())
    assert "Transfer rate" in text and "What the numbers mean" in text and "containment:" in text and "1000 min" in text


def test_scripts_run(tmp_path):
    r = run_script("scripts/lint_prompt.py")
    assert r.returncode == 0 and "profiles/packs/dental.yaml" in r.stdout
    r = run_script("scripts/loadtest.py", "20", "5")
    assert r.returncode == 0 and "simulated calls" in r.stdout and "Scope" in r.stdout
    r = run_script("scripts/retention.py", env={"MESSAGES_DIR": str(tmp_path)})
    assert r.returncode == 0 and "would remove" in r.stdout
    out = tmp_path / "acc.md"
    r = run_script("scripts/acceptance_pack.py", "--out", str(out))
    assert r.returncode == 0 and "Part B" in out.read_text() and "Scenarios passed" in out.read_text()
    r = run_script("scripts/latency_benchmark.py", env={"CALLS_DIR": str(tmp_path)})
    assert r.returncode == 0 and "Scope" in r.stdout


def test_purge_and_erase_remove_update_rows_with_their_message(tmp_path, monkeypatch):
    import json
    from datetime import datetime, timedelta, timezone
    import business_profile as bp
    import messages
    import retention

    monkeypatch.setenv("MESSAGES_DIR", str(tmp_path))
    old = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat(timespec="seconds")
    path = messages._tenant_file(tmp_path, "t_x")
    rows = [{"id": "m1", "ts": old, "callback_number": "+15555550123", "message": "hi", "status": "new"},
            {"id": "m1", "status": "done", "updated_by": "staff@example.com"},
            {"id": "m2", "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "callback_number": "+15555550999", "message": "keep", "status": "new"},
            {"id": "m2", "assignee": "Dana"}]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))

    class P:
        tenant_id = "t_x"
        retention = bp.Retention(messages_days=90)
        memory = bp.Memory()

    out = retention.purge(P, dry_run=False)
    assert out["messages"] == 2
    left = [json.loads(l) for l in path.read_text().splitlines()]
    assert {r["id"] for r in left} == {"m2"} and len(left) == 2
    assert retention.erase_caller("t_x", "+15555550999")["messages"] == 2
    assert path.read_text() == ""
