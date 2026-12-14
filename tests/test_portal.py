"""Portal core and API: roles, tenant isolation, config drafts and rollback, inbox, calls, bookings, billing, agency."""
import asyncio
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

import booking  # noqa: E402
import business_profile as bp  # noqa: E402
import messages  # noqa: E402
import observability as ob  # noqa: E402
import portal_core as core  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Two clients (copies of the dental and law packs with new ids), a portal folder, and one user of each role."""
    prof_dir = tmp_path / "profiles"
    prof_dir.mkdir()
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import new_client
    new_client.make("dental", "acme_dental", "Acme Dental", "+15555550101", "", out_dir=prof_dir)
    new_client.make("law_office", "zed_law", "Zed Law", "+15555550102", "", out_dir=prof_dir)
    monkeypatch.setenv("PROFILES_DIR", str(prof_dir))
    monkeypatch.setenv("PORTAL_DIR", str(tmp_path / "portal"))
    monkeypatch.setenv("MESSAGES_DIR", str(tmp_path / "msgs"))
    monkeypatch.setenv("AUDIT_DIR", str(tmp_path / "audit"))
    for env, name in (("CALLS_DIR", "calls"), ("BOOKINGS_DIR", "bookings"), ("CALLERS_DIR", "callers"), ("INTAKES_DIR", "intakes"),
                      ("HANDOFFS_DIR", "handoffs")):
        monkeypatch.setenv(env, str(tmp_path / name))
    monkeypatch.setenv("ACME_DENTAL_FRONT_DESK", "+15555550111")
    bp.reset_registry()
    users = core.Users()
    keys = {}
    for who_, role, tenant in [("o1", "owner", "acme_dental"), ("m1", "manager", "acme_dental"), ("s1", "staff", "acme_dental"),
                               ("r1", "read_only", "acme_dental"), ("o2", "owner", "zed_law"), ("ag", "agency_admin", "*")]:
        keys[who_] = users.create(f"{who_}@example.com", role, tenant)[1]
    yield keys
    bp.reset_registry()


def put_call(tenant, room, outcome="message_taken", ts=None, **kw):
    rec = {"ts": (ts or datetime.now(timezone.utc)).isoformat(timespec="seconds"), "tenant": tenant, "room": room, "profile": tenant,
           "provider": "openai", "duration_s": 120, "outcome": outcome, "contained": outcome != "transferred", "tags": [], "summary": "a call",
           "cost": 0.4, "intents": [], "latency_avg_s": 1.0, **kw}
    ob.save_record(rec)


def put_message(tenant, text="please call back", number="+15555550999"):
    class S:
        tenant_id, room, verified = tenant, "r", False
    return messages.save_message(S, name="Pat", callback_number=number, text=text)


def client():
    from backend import portal_api
    return TestClient(portal_api.app)


def H(key, view_as=None):
    h = {"Authorization": "Bearer " + key}
    if view_as:
        h["X-View-As"] = view_as
    return h


def test_sign_in_needed_and_keys_are_hashed(world):
    c = client()
    assert c.get("/api/v1/overview").status_code == 401
    assert c.get("/api/v1/overview", headers=H("pk_wrong")).status_code == 401
    assert c.get("/api/v1/overview", headers=H(world["o1"])).status_code == 200
    raw = (Path(core._dir()) / "users.json").read_text()
    assert world["o1"] not in raw


def test_tenant_a_cannot_read_tenant_b(world):
    put_call("acme_dental", "a1")
    put_call("zed_law", "z1")
    put_message("zed_law", "secret law message")
    c = client()
    a = c.get("/api/v1/calls", headers=H(world["o1"])).json()
    assert [r["room"] for r in a] == ["a1"]
    b = c.get("/api/v1/calls", headers=H(world["o2"])).json()
    assert [r["room"] for r in b] == ["z1"]
    assert c.get("/api/v1/calls/z1", headers=H(world["o1"])).status_code == 404
    assert c.get("/api/v1/messages", headers=H(world["o1"])).json() == []
    assert len(c.get("/api/v1/messages", headers=H(world["o2"])).json()) == 1
    # a header cannot widen a customer's view
    assert c.get("/api/v1/calls", headers=H(world["o1"], "zed_law")).status_code == 403


def test_agency_view_as_is_audited_and_needs_a_choice(world):
    put_call("zed_law", "z1")
    c = client()
    assert c.get("/api/v1/calls", headers=H(world["ag"])).status_code == 400
    r = c.get("/api/v1/calls", headers=H(world["ag"], "zed_law"))
    assert r.status_code == 200 and r.json()[0]["room"] == "z1"
    log = c.get("/api/v1/audit", headers=H(world["o2"])).json()
    assert any(x["resource"] == "view_as" and "(agency)" in x["actor"] for x in log)
    assert c.get("/api/v1/calls", headers=H(world["ag"], "nobody")).status_code == 404


def test_roles(world):
    c = client()
    assert c.put("/api/v1/messages/x", json={"status": "done"}, headers=H(world["r1"])).status_code == 403
    assert c.get("/api/v1/messages", headers=H(world["r1"])).status_code == 403
    assert c.get("/api/v1/export/calls", headers=H(world["s1"])).status_code == 403
    assert c.get("/api/v1/export/calls", headers=H(world["m1"])).status_code == 200
    assert c.post("/api/v1/config-publish", json={}, headers=H(world["m1"])).status_code == 403
    assert c.post("/api/v1/data/erase-caller", json={"number": "+15555550999"}, headers=H(world["m1"])).status_code == 403
    assert c.get("/api/v1/agency/clients", headers=H(world["o1"])).status_code == 403
    assert c.get("/api/v1/agency/clients", headers=H(world["ag"])).status_code == 200


def test_numbers_are_masked_below_staff(world):
    put_message("acme_dental")
    p = core.Principal("u", "x", "read_only", "acme_dental", "acme_dental")
    p.role = "staff"
    assert core.list_messages(p)[0]["callback_number"] == "+15555550999"
    # a role that may read messages but not see numbers
    core.PERMS["tmp"] = {"messages.read"}
    p.role = "tmp"
    try:
        assert core.list_messages(p)[0]["callback_number"] == "•••• 0999"
    finally:
        del core.PERMS["tmp"]


def test_config_draft_diff_publish_rollback(world):
    c = client()
    h = H(world["o1"])
    live = c.get("/api/v1/config", headers=h).json()["draft"]
    old = live["greeting"]
    new = {**old, "verified": "Welcome back to Acme Dental, how can I help?"}
    assert c.put("/api/v1/config/greeting", json={"value": new}, headers=h).status_code == 200
    d = c.get("/api/v1/config-diff", headers=h).json()
    assert [x["path"] for x in d] == ["greeting.verified"]
    # drafts do not touch the live profile
    assert bp.registry().by_id["acme_dental"].greeting.verified == old["verified"]
    pub = c.post("/api/v1/config-publish", json={"note": "friendlier"}, headers=h).json()
    assert pub["version"] == 1
    assert bp.registry().by_id["acme_dental"].greeting.verified.startswith("Welcome back")
    assert c.post("/api/v1/config-publish", json={}, headers=h).status_code == 409  # nothing to publish
    vs = c.get("/api/v1/config-versions", headers=h).json()
    assert vs[0]["note"] == "friendlier" and vs[-1]["version"] == 0
    assert c.post("/api/v1/config-rollback/0", headers=h).status_code == 200
    assert bp.registry().by_id["acme_dental"].greeting.verified == old["verified"]


def test_config_edits_are_validated_and_limited(world):
    c = client()
    h = H(world["o1"])
    # customer cannot touch numbers, connectors, tenant or money actions
    for key in ("numbers", "connectors", "id", "actions", "tenant_id"):
        assert c.put(f"/api/v1/config/{key}", json={"value": []}, headers=h).status_code == 403, key
    # nor change a team's number
    cfg = c.get("/api/v1/config", headers=h).json()["draft"]
    teams = cfg["transfer_targets"]
    first = next(iter(teams))
    teams[first]["number_env"] = "SOMETHING_ELSE"
    assert c.put("/api/v1/config/transfer_targets", json={"value": teams}, headers=h).status_code == 403
    # a bad value is refused and nothing is saved
    r = c.put("/api/v1/config/faqs", json={"value": [{"id": "x"}]}, headers=h)
    assert r.status_code == 422 and "not valid" in r.json()["error"]
    assert c.get("/api/v1/config-diff", headers=h).json() == []
    # the agency can
    ag = H(world["ag"], "acme_dental")
    assert c.put("/api/v1/config/id", json={"value": "acme_dental"}, headers=ag).status_code == 200


def test_publish_is_audited_and_tenant_scoped(world):
    c = client()
    c.put("/api/v1/config/faqs", json={"value": [{"id": "a", "question": "q?", "answer": "an answer"}]}, headers=H(world["o1"]))
    c.post("/api/v1/config-publish", json={}, headers=H(world["o1"]))
    log = c.get("/api/v1/audit", headers=H(world["o1"])).json()
    assert any(x["resource"] == "config.publish" for x in log)
    assert not any(x["resource"] == "config.publish" for x in c.get("/api/v1/audit", headers=H(world["o2"])).json())
    # the other client's profile is untouched
    assert bp.registry().by_id["zed_law"].faqs != bp.registry().by_id["acme_dental"].faqs


def test_preview_prompt_from_draft(world):
    c = client()
    h = H(world["o1"])
    r = c.get("/api/v1/config-preview", headers=h).json()
    assert "Acme Dental" in r["instructions"] and "tools" in r and isinstance(r["lint"], list)


def test_calls_filters_flag_and_export(world):
    now = datetime.now(timezone.utc)
    put_call("acme_dental", "a1", "transferred", tags=["frustrated_caller"])
    put_call("acme_dental", "a2", "booked", summary="booked a cleaning")
    put_call("acme_dental", "a3", "no_outcome", ts=now - timedelta(days=30))
    c = client()
    h = H(world["m1"])
    assert {r["room"] for r in c.get("/api/v1/calls?handoff=yes", headers=h).json()} == {"a1"}
    assert {r["room"] for r in c.get("/api/v1/calls?q=cleaning", headers=h).json()} == {"a2"}
    assert {r["room"] for r in c.get("/api/v1/calls?tag=frustrated_caller", headers=h).json()} == {"a1"}
    detail = c.get("/api/v1/calls/a1", headers=h).json()
    assert detail["timeline"][-1]["step"] == "outcome"
    assert c.post("/api/v1/calls/a1/flag", json={"verdict": "wrong", "note": "call me on +1 555 555 0123"}, headers=h).status_code == 200
    assert c.post("/api/v1/calls/a1/flag", json={"verdict": "meh"}, headers=h).status_code == 400
    assert c.get("/api/v1/calls/a1", headers=h).json()["flag"]["verdict"] == "wrong"
    assert "0123" not in json.dumps(c.get("/api/v1/calls/a1", headers=h).json()["flag"])
    sc = yaml.safe_load(c.get("/api/v1/calls-flagged/scenarios", headers=h).text)
    assert sc["tags"][0] == "flagged"
    csv_text = c.get("/api/v1/export/calls", headers=h).text
    assert csv_text.splitlines()[0].startswith("time,outcome") and "a1" not in csv_text and len(csv_text.splitlines()) == 4
    missed = c.get("/api/v1/calls/missed", headers=h).json()
    assert [m["room"] for m in missed] == ["a3"]


def test_inbox_status_assign_and_reply(world):
    mid = put_message("acme_dental")
    c = client()
    h = H(world["s1"])
    assert c.put(f"/api/v1/messages/{mid}", json={"status": "in_progress", "assignee": "Dana"}, headers=h).status_code == 200
    m = c.get("/api/v1/messages?status=in_progress", headers=h).json()
    assert m[0]["assignee"] == "Dana" and m[0]["message"] == "please call back"
    assert c.put(f"/api/v1/messages/{mid}", json={"status": "bogus"}, headers=h).status_code == 400
    assert c.put("/api/v1/messages/nope", json={"status": "done"}, headers=h).status_code == 404
    from backend import portal_api
    from connectors.fake import FakeSms
    from connectors.base import Connectors
    sms = FakeSms()
    portal_api.connectors_for = lambda t: Connectors(sms=sms)
    assert c.post(f"/api/v1/messages/{mid}/reply", json={"text": "we will call at 3"}, headers=h).status_code == 200
    assert sms.sent and sms.sent[0][1] == "we will call at 3"
    # another tenant's message id is not reachable
    other = put_message("zed_law")
    assert c.put(f"/api/v1/messages/{other}", json={"status": "done"}, headers=h).status_code == 404


def test_bookings_cancel_and_move(world):
    from connectors.base import Connectors
    from connectors.fake import FakeCalendar
    cal = FakeCalendar()
    start = datetime.now(timezone.utc) + timedelta(days=2)
    eid = asyncio.run(cal.create(__import__("connectors.base", fromlist=["Event"]).Event(resource="r", start=start, end=start + timedelta(minutes=30), title="t", attendee="Pat", notes=""), "k1"))
    booking._write("acme_dental", "bookings", {"id": "b1", "event": eid, "tenant": "acme_dental", "caller": "xx", "name": "Pat", "service": "cleaning",
                                               "resource": "r", "start": start.isoformat(), "end": (start + timedelta(minutes=30)).isoformat(), "status": "booked"})
    from backend import portal_api
    portal_api.connectors_for = lambda t: Connectors(calendar=cal)
    c = client()
    h = H(world["s1"])
    rows = c.get("/api/v1/bookings", headers=h).json()
    assert rows[0]["id"] == "b1" and "caller" not in rows[0]
    new = (start + timedelta(hours=3)).isoformat()
    assert c.put("/api/v1/bookings/b1", json={"start": new}, headers=h).status_code == 200
    assert booking.bookings("acme_dental")["b1"]["start"] == new
    assert c.delete("/api/v1/bookings/b1", headers=h).status_code == 200
    assert c.delete("/api/v1/bookings/b1", headers=h).status_code == 404
    assert c.get("/api/v1/bookings", headers=h).json() == []
    assert c.get("/api/v1/bookings", headers=H(world["o2"])).json() == []


def test_analytics_value_quality_report(world):
    for i in range(3):
        put_call("acme_dental", f"b{i}", "booked")
    put_call("acme_dental", "m1", "message_taken", tags=["frustrated_caller"])
    c = client()
    h = H(world["o1"])
    o = c.get("/api/v1/overview", headers=h).json()
    assert o["calls"] == 4 and o["bookings"] == 3 and "containment" in o["definitions"]
    assert c.put("/api/v1/value", json={"per_booking": 80, "per_message": 10}, headers=h).status_code == 200
    v = c.get("/api/v1/value", headers=h).json()
    assert v["estimated_value"] == 250 and "estimate" in v["definition"].lower()
    q = c.get("/api/v1/quality", headers=h).json()
    assert q["frustrated"] == 1 and any(x["room"] == "m1" for x in q["review_queue"])
    r = c.get("/api/v1/report/weekly", headers=h).json()
    assert "4 calls" in r["body"] and "What the numbers mean" in r["body"]
    # read-only can see numbers but not change value settings
    assert c.get("/api/v1/overview", headers=H(world["r1"])).status_code == 200
    assert c.put("/api/v1/value", json={"per_booking": 1}, headers=H(world["r1"])).status_code == 403


def test_knowledge_ingest_review_publish(world):
    c = client()
    h = H(world["o1"])
    text = "Q: Do you take walk-ins?\nA: Yes, on weekday mornings.\n\nQ: Where do I park?\nA: Free parking is behind the building."
    assert c.post("/api/v1/knowledge/ingest", json={"text": text}, headers=h).json()["added"] == 2
    cands = c.get("/api/v1/knowledge/candidates", headers=h).json()
    assert {x["status"] for x in cands} == {"pending"}
    cid = cands[0]["id"]
    assert c.post(f"/api/v1/knowledge/candidates/{cid}", json={"decision": "approve", "edited": {"answer": "Yes, weekdays before noon."}}, headers=h).json()["approved"]
    assert any(d["path"].startswith("faqs.[" + cid) for d in c.get("/api/v1/config-diff", headers=h).json())
    # a page that points inward is refused
    r = c.post("/api/v1/knowledge/ingest", json={"url": "http://127.0.0.1/admin"}, headers=h)
    assert r.status_code == 400
    # nothing from the queue reaches another tenant
    assert c.get("/api/v1/knowledge/candidates", headers=H(world["o2"])).json() == []


def test_integrations_numbers_onboarding(world):
    c = client()
    h = H(world["o1"])
    ints = c.get("/api/v1/integrations", headers=h).json()
    assert ints and all(i["status"] == "sandbox" for i in ints)
    n = c.get("/api/v1/numbers", headers=h).json()
    assert n["numbers"][0]["routes_here"] is True and n["numbers"][0]["number"].startswith("+1")
    assert c.get("/api/v1/numbers", headers=H(world["r1"])).status_code == 403
    ob_ = c.get("/api/v1/onboarding", headers=h).json()
    assert ob_["ready"] is False and {s["id"]: s["done"] for s in ob_["steps"]}["test_call"] is False
    c.post("/api/v1/onboarding/test-call-done", headers=h)
    assert {s["id"]: s["done"] for s in c.get("/api/v1/onboarding", headers=h).json()["steps"]}["test_call"] is True


def test_data_controls_export_erase_and_retention(world):
    import callers
    assert callers.remember("acme_dental", "+15555550777", name="Pat", topic="cleaning")
    c = client()
    h = H(world["o1"])
    r = c.put("/api/v1/data/retention", json={"messages_days": 30, "calls_days": 0}, headers=h)
    assert r.status_code == 200 and r.json()["calls_days"] == 0
    assert c.get("/api/v1/config-diff", headers=h).json()
    assert "memory" in c.post("/api/v1/data/export-caller", json={"number": "+15555550777"}, headers=h).json()
    assert c.post("/api/v1/data/erase-caller", json={"number": "+15555550777"}, headers=h).json()["memory"] == 1
    assert callers.recall("acme_dental", "+15555550777") is None
    log = c.get("/api/v1/audit", headers=h).json()
    assert {"export_caller", "erase_caller"} <= {x["resource"] for x in log}


def test_billing_usage_and_invoice(world):
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    for i in range(5):
        put_call("acme_dental", f"c{i}", duration_s=6000)  # 100 minutes each
    c = client()
    h = H(world["o1"])
    u = c.get("/api/v1/billing/usage", headers=h).json()
    assert u["minutes"] == 500 and u["month"] == month
    inv = c.get("/api/v1/billing/invoice", headers=h).json()
    assert inv["total"] == 99 + 200 * 0.25 and "No payment is collected" in inv["note"]
    ag = H(world["ag"])
    assert c.put("/api/v1/agency/plan/acme_dental", json={"plan": "growth"}, headers=ag).status_code == 200
    assert c.get("/api/v1/billing/invoice", headers=h).json()["total"] == 299
    assert c.put("/api/v1/agency/plan/acme_dental", json={"plan": "bogus"}, headers=ag).status_code == 400
    assert c.put("/api/v1/agency/plan/acme_dental", json={"plan": "growth"}, headers=h).status_code == 403


def test_agency_console_clone_and_branding(world):
    put_call("acme_dental", "a1")
    core.record_eval_status("acme_dental", 40, 40)
    c = client()
    ag = H(world["ag"])
    rows = {r["tenant"]: r for r in c.get("/api/v1/agency/clients", headers=ag).json()}
    assert rows["acme_dental"]["calls"] == 1 and rows["acme_dental"]["eval"]["passed"] == 40 and "zed_law" in rows
    assert "dental" in {t["pack"] for t in c.get("/api/v1/agency/templates", headers=ag).json()}
    r = c.post("/api/v1/agency/clone", json={"pack": "fitness", "id": "new_gym", "name": "New Gym"}, headers=ag)
    assert r.status_code == 200 and "new_gym" in c.get("/api/v1/agency/clients", headers=ag).text
    assert c.post("/api/v1/agency/clone", json={"pack": "fitness", "id": "new_gym", "name": "New Gym"}, headers=ag).status_code == 400
    assert c.put("/api/v1/agency/branding/zed_law", json={"primary_color": "red"}, headers=ag).status_code == 400
    assert c.put("/api/v1/agency/branding/zed_law", json={"primary_color": "#112233", "domain": "voice.zedlaw.example", "logo_url": "http://x/y.png"}, headers=ag).status_code == 400
    ok = c.put("/api/v1/agency/branding/zed_law", json={"primary_color": "#112233", "domain": "voice.zedlaw.example", "product_name": "Zed Assistant"}, headers=ag)
    assert ok.json()["primary_color"] == "#112233"
    assert c.get("/api/v1/branding", headers={"host": "voice.zedlaw.example"}).json()["product_name"] == "Zed Assistant"
    assert c.get("/api/v1/me", headers=H(world["o2"])).json()["branding"]["primary_color"] == "#112233"


def test_user_management_is_per_tenant(world):
    c = client()
    h = H(world["o1"])
    r = c.post("/api/v1/users", json={"email": "new@example.com", "role": "staff"}, headers=h)
    assert r.status_code == 200 and r.json()["key"].startswith("pk_")
    assert c.get("/api/v1/overview", headers=H(r.json()["key"])).status_code == 200
    assert c.post("/api/v1/users", json={"email": "x@example.com", "role": "agency_admin"}, headers=h).status_code == 403
    assert {u["email"] for u in c.get("/api/v1/users", headers=h).json()} >= {"new@example.com", "o1@example.com"}
    assert "zed" not in json.dumps(c.get("/api/v1/users", headers=h).json())
    assert c.post("/api/v1/users", json={"email": "s@example.com", "role": "staff"}, headers=H(world["m1"])).status_code == 403


def test_sso_sign_in(world, monkeypatch, tmp_path):
    import sso
    mapping = tmp_path / "map.json"
    mapping.write_text(json.dumps({"domains": {"acme.example": {"tenant": "acme_dental", "role": "manager"}}}))
    monkeypatch.setenv("SSO_ISSUER", "https://idp.example")
    monkeypatch.setenv("SSO_AUDIENCE", "portal")
    monkeypatch.setenv("SSO_HS256_SECRET", "s3cret-s3cret-s3cret")
    monkeypatch.setenv("SSO_MAPPING_FILE", str(mapping))
    claims = {"sub": "1", "iss": "https://idp.example", "aud": "portal", "exp": datetime.now(timezone.utc).timestamp() + 600, "email": "jo@acme.example", "email_verified": True}
    c = client()
    r = c.post("/api/v1/auth/sso", json={"id_token": sso.make_hs256(claims, "s3cret-s3cret-s3cret")})
    assert r.status_code == 200 and r.json()["role"] == "manager"
    assert c.get("/api/v1/overview", headers=H(r.json()["key"])).status_code == 200
    bad = c.post("/api/v1/auth/sso", json={"id_token": sso.make_hs256({**claims, "aud": "other"}, "s3cret-s3cret-s3cret")})
    assert bad.status_code == 401
    unmapped = c.post("/api/v1/auth/sso", json={"id_token": sso.make_hs256({**claims, "email": "x@elsewhere.example"}, "s3cret-s3cret-s3cret")})
    assert unmapped.status_code == 403  # no tenant: never guessed


def test_alert_delivery_once_per_day(world):
    from connectors.base import Connectors
    from connectors.fake import FakeEmail
    for i in range(3):
        put_call("acme_dental", f"t{i}", "transferred", tags=["transfer_failed"], transfer_result="failed")
    em = FakeEmail()
    n1 = asyncio.run(core.deliver_alerts("acme_dental", Connectors(email=em)))
    n2 = asyncio.run(core.deliver_alerts("acme_dental", Connectors(email=em)))
    assert n1 >= 1 and n2 == 0
    assert all(to.endswith("@example.com") for to, *_ in em.sent)


def test_csv_export_defuses_spreadsheet_formulas(world):
    put_call("acme_dental", "f1", summary='=HYPERLINK("http://evil.example","click")')
    out = client().get("/api/v1/export/calls", headers=H(world["m1"])).text
    assert "'=HYPERLINK" in out and ",=HYPERLINK" not in out and '"=HYPERLINK' not in out


def test_stale_draft_is_refused(world):
    c = client()
    h = H(world["o1"])
    base = c.get("/api/v1/config", headers=h).json()["draft"]["greeting"]
    c.put("/api/v1/config/greeting", json={"value": {**base, "verified": "Draft."}}, headers=h)
    # live file changes behind the draft (an agency edit on disk)
    path = core._profile_file("acme_dental")
    path.write_text(path.read_text("utf-8") + "\n# edited by hand\n", "utf-8")
    r = c.post("/api/v1/config-publish", json={}, headers=h)
    assert r.status_code == 409 and "changed since" in r.json()["error"]
    assert c.delete("/api/v1/config/draft", headers=h).status_code == 200
    c.put("/api/v1/config/greeting", json={"value": {**base, "verified": "Draft two."}}, headers=h)
    assert c.post("/api/v1/config-publish", json={}, headers=h).status_code == 200
