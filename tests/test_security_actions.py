"""Phase 4 foundations: security helpers, the action layer, connectors (features 13.x, 3.x, 8.x, 17.28)."""
import asyncio
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import actions
import security
from connectors import base, fake, build
from connectors.google_calendar import GoogleCalendar
from connectors.messaging import SmtpEmail, TwilioSms
from connectors.webhook import WebhookEvents, WebhookTickets
from tools import CallState


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------- security
def test_ssrf_guard_blocks_inward_addresses():
    ok = lambda h: ["93.184.216.34"]
    assert security.check_url("https://example.com/x", resolver=ok)
    for bad in ("http://example.com/x", "https://127.0.0.1/", "https://10.0.0.5/", "https://169.254.169.254/latest",
                "https://localhost/", "https://[::1]/", "https://user:pw@example.com/", "ftp://example.com", "https://db.internal/"):
        with pytest.raises(security.UnsafeUrl):
            security.check_url(bad, resolver=ok)
    with pytest.raises(security.UnsafeUrl):  # a public-looking name that resolves inward
        security.check_url("https://evil.example.com/", resolver=lambda h: ["192.168.1.9"])
    assert security.check_url("https://crm.corp/x", allow_hosts=("crm.corp",))


def test_signatures_reject_tampering_replay_and_empty_secret():
    ts, sig = security.sign("s3cret", b'{"a":1}', 1000)
    assert security.verify_signature("s3cret", b'{"a":1}', ts, sig, now=1010)
    assert not security.verify_signature("s3cret", b'{"a":2}', ts, sig, now=1010)
    assert not security.verify_signature("other", b'{"a":1}', ts, sig, now=1010)
    assert not security.verify_signature("s3cret", b'{"a":1}', ts, sig, now=1000 + 301)
    assert not security.verify_signature("", b"x", "1", "v1=x")
    assert not security.verify_signature("s3cret", b"x", "abc", sig)


def test_masking_cards_ssn_email_and_numbers():
    text = "card 4242 4242 4242 4242, ssn 123-45-6789, mail a.b@x.com, call 415 555 0134, room 12"
    out = security.mask_pii(text)
    assert "4242" not in out and "6789" not in out and "x.com" not in out and "0134" not in out
    assert "room 12" in out
    assert security.mask_pii(out) == out  # safe twice
    assert security.has_card_number("my card is 4111111111111111")
    assert not security.has_card_number("order 1234567890123")


def test_rate_limit_and_spam_filter():
    t = [0.0]
    f = security.SpamFilter(numbers=["+1 415 555 0100"], prefixes=["+1900"], max_calls=2, window_s=60, clock=lambda: t[0])
    assert f.blocked("+14155550100") == "blocklist"
    assert f.blocked("+19005551111") == "prefix"
    assert f.blocked("+12125550101") == "" and f.blocked("+12125550101") == ""
    assert f.blocked("+12125550101") == "too_many_calls"
    t[0] = 120
    assert f.blocked("+12125550101") == ""
    assert f.robocall_phrase("This is not a sales call, about your extended warranty")
    assert not f.robocall_phrase("I'd like to book a cleaning")


def test_vault_encrypts_and_rotates(tmp_path):
    key = security.TokenVault.new_key()
    v = security.TokenVault(tmp_path / "v.json", key)
    v.put("acme", "google", {"access_token": "tok-123"})
    assert "tok-123" not in (tmp_path / "v.json").read_text()
    assert v.get("acme", "google") == {"access_token": "tok-123"}
    assert v.get("acme", "none") is None
    new = security.TokenVault.new_key()
    assert v.rotate(new) == 1
    assert security.TokenVault(tmp_path / "v.json", new).get("acme", "google")["access_token"] == "tok-123"
    with pytest.raises(security.VaultError):
        security.TokenVault(tmp_path / "v.json", key).get("acme", "google")
    with pytest.raises(security.VaultError):
        security.TokenVault(tmp_path / "v.json", "")


def test_oauth_state_is_signed_and_expires():
    s = security.oauth_state("k", "acme", now=1000)
    assert security.check_oauth_state("k", s, now=1100) == "acme"
    assert security.check_oauth_state("k", s, now=2000) == ""
    assert security.check_oauth_state("other", s, now=1100) == ""
    assert security.check_oauth_state("k", s[:-2] + "00", now=1100) == ""


# ------------------------------------------------------------- action layer
def make_layer(**kw):
    st = CallState(room="r1")
    st.tenant_id, st.verified = "acme", True
    calls = []

    async def book(args, env):
        calls.append(args)
        return {"id": "b1", "secret_field": "x", "when": args["when"]}

    async def cancel(args, env):
        calls.append(("cancel", args))
        return {}

    layer = actions.ActionLayer(st, None, **kw)
    layer.register(actions.ActionSpec("book", "write", book, read_back=lambda a: f"book {a['when']}", visible=("id", "when"),
                                      undo=lambda a, r: ("cancel", {"id": r["id"]}), daily_limit=2, connector="cal"))
    layer.register(actions.ActionSpec("cancel", "write", cancel, read_back=lambda a: f"cancel {a['id']}"))
    return st, layer, calls


def test_write_needs_a_matching_confirmation_then_runs_once():
    st, layer, calls = make_layer()
    a = {"when": "tue 2pm"}
    r = run(layer.run("book", a))
    assert r.status == "needs_confirmation" and "book tue 2pm" in r.for_model() and not calls
    bad = run(layer.run("book", {"when": "wed 3pm"}, confirm_token=r.token))  # details changed
    assert bad.status == "refused" and not calls
    r = run(layer.run("book", a))
    ok = run(layer.run("book", a, confirm_token=r.token))
    assert ok.status == "ok" and ok.data == {"id": "b1", "when": "tue 2pm"}  # 13.9: secret_field removed
    again = run(layer.run("book", a))
    assert again.status == "duplicate" and len(calls) == 1  # 13.4
    assert run(layer.run("book", a, confirm_token="deadbeef")).status in ("refused", "duplicate")


def test_confirmation_expires_and_is_single_use():
    st, layer, calls = make_layer()
    r = run(layer.run("book", {"when": "x"}, now=100.0))
    late = run(layer.run("book", {"when": "x"}, confirm_token=r.token, now=100.0 + actions.CONFIRM_TTL_S + 1))
    assert late.status == "refused" and not calls
    r = run(layer.run("book", {"when": "x"}, now=100.0))
    assert run(layer.run("book", {"when": "x"}, confirm_token=r.token, now=101.0)).status == "ok"
    assert run(layer.run("book", {"when": "x"}, confirm_token=r.token, now=102.0)).status != "ok" or len(calls) == 1


def test_tier_verification_and_transfer_gates():
    st, layer, calls = make_layer()
    st.verified = False
    assert run(layer.run("book", {"when": "x"})).status == "refused"  # 13.2
    st.verified = True
    layer.tiers_allowed["write"] = False
    assert "off for this business" in run(layer.run("book", {"when": "x"})).detail  # 13.1
    layer.tiers_allowed["write"] = True
    st.transferring = True
    assert run(layer.run("book", {"when": "x"})).status == "refused"
    assert not calls


def test_step_up_level_needs_pin_flag():
    st, layer, _ = make_layer()

    async def pay(args, env):
        return {"ok": True}

    layer.register(actions.ActionSpec("pay", "money", pay, verify="step_up"))
    layer.tiers_allowed["money"] = True
    assert run(layer.run("pay", {})).status == "refused"
    st.step_up_ok = True
    assert run(layer.run("pay", {})).status == "needs_confirmation"


def test_failure_timeout_and_circuit_breaker():
    actions.reset_breakers()
    st, layer, _ = make_layer()

    async def boom(args, env):
        raise RuntimeError("secret detail")

    async def slow(args, env):
        await asyncio.sleep(1)

    layer.register(actions.ActionSpec("look", "read", boom, connector="crm", timeout_s=0.2))
    layer.register(actions.ActionSpec("slow", "read", slow, connector="crm2", timeout_s=0.05))
    r = run(layer.run("look", {}))
    assert r.status == "failed" and "secret detail" not in r.for_model()
    for _ in range(2):
        run(layer.run("look", {}))
    assert run(layer.run("look", {})).status == "unavailable"  # breaker open
    assert run(layer.run("slow", {})).status == "failed"
    actions.reset_breakers()


def test_read_retries_then_succeeds():
    actions.reset_breakers()
    st, layer, _ = make_layer()
    n = {"c": 0}

    async def flaky(args, env):
        n["c"] += 1
        if n["c"] < 3:
            raise RuntimeError
        return {"v": 1}

    layer.register(actions.ActionSpec("flaky", "read", flaky, retries=2))
    assert run(layer.run("flaky", {})).status == "ok" and n["c"] == 3


def test_daily_limit_across_calls_and_undo(tmp_path):
    limits = actions.DailyLimits(tmp_path / "lim.json")
    st, layer, calls = make_layer(limits=limits, caller_key="abc")
    for i in range(2):
        a = {"when": f"t{i}"}
        t = run(layer.run("book", a)).token
        assert run(layer.run("book", a, confirm_token=t)).status == "ok"
    third = run(layer.run("book", {"when": "t3"}))
    assert third.status == "refused" and "limit" in third.detail  # 13.8
    st2, layer2, _ = make_layer(limits=limits, caller_key="abc")  # a second call, same caller
    assert run(layer2.run("book", {"when": "z"})).status == "refused"
    # undo (13.7)
    u = run(layer.undo_last())
    assert u.status == "needs_confirmation"
    assert run(layer.undo_last(u.token)).status == "ok"
    assert calls[-1][0] == "cancel"
    assert run(make_layer()[1].undo_last()).status == "refused"


def test_audit_has_names_never_values(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIT_DIR", str(tmp_path))
    st, layer, _ = make_layer()
    run(layer.run("book", {"when": "SECRET-VALUE-415-555-0134"}))
    text = (tmp_path / "actions-acme.jsonl").read_text()
    assert "SECRET" not in text and "415" not in text and '"when"' in text


# ------------------------------------------------------------- connectors
def tz(h=0):
    return timezone.utc


T0 = datetime(2026, 3, 3, 14, 0, tzinfo=timezone.utc)


def test_fake_calendar_contract_and_idempotency():
    cal = fake.FakeCalendar()
    ev = base.Event("Cleaning", T0, T0 + timedelta(minutes=30), resource="lee")
    a = run(cal.create(ev, "k1"))
    assert run(cal.create(ev, "k1")) == a and len(cal.events) == 1
    assert run(cal.busy("lee", T0 - timedelta(hours=1), T0 + timedelta(hours=1))) == [(T0, T0 + timedelta(minutes=30))]
    assert run(cal.busy("other", T0 - timedelta(hours=1), T0 + timedelta(hours=1))) == []
    run(cal.move(a, T0 + timedelta(hours=1), T0 + timedelta(hours=2)))
    assert run(cal.get(a)).start == T0 + timedelta(hours=1)
    run(cal.cancel(a))
    assert run(cal.get(a)) is None
    cal.fail_next()
    with pytest.raises(base.ConnectorError):
        run(cal.busy("lee", T0, T0))


def test_google_calendar_over_a_fake_transport():
    seen = []

    def transport(method, url, **kw):
        seen.append((method, url, kw["headers"]["Authorization"]))
        if url.endswith("/freeBusy"):
            return 200, {"calendars": {"primary": {"busy": [{"start": "2026-03-03T14:00:00Z", "end": "2026-03-03T14:30:00Z"}]}}}
        if method == "POST":
            return (409 if len([s for s in seen if s[0] == "POST" and "events" in s[1]]) > 1 else 200), {}
        return 200, {}

    g = GoogleCalendar(lambda: "tok", {}, transport=transport)
    assert run(g.busy("", T0, T0 + timedelta(hours=2))) == [(T0, T0 + timedelta(minutes=30))]
    ev = base.Event("x", T0, T0 + timedelta(minutes=30))
    a, b = run(g.create(ev, "k")), run(g.create(ev, "k"))
    assert a == b and len(a) == 40  # a 409 on the repeat is success
    assert all(s[2] == "Bearer tok" for s in seen)
    bad = GoogleCalendar(lambda: "t", {}, transport=lambda *a, **k: (500, {}))
    with pytest.raises(base.ConnectorError):
        run(bad.busy("", T0, T0))


def test_webhook_signed_request_reaches_a_local_receiver_and_blocks_others():
    got = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            got["ok"] = security.verify_signature("sec", body, self.headers["X-Timestamp"], self.headers["X-Signature"])
            got["op"] = json.loads(body)["op"]
            out = json.dumps({"id": "Z-1"}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{srv.server_port}/hook"
        t = WebhookTickets(url, "sec", allow_hosts=("127.0.0.1",), allow_http=True)
        assert run(t.create({"subject": "s"}, "k")) == "Z-1" and got == {"ok": True, "op": "ticket.create"}
        blocked = WebhookTickets(url, "sec")  # loopback is not allowed by default
        with pytest.raises(base.ConnectorError):
            run(blocked.create({}, "k"))
    finally:
        srv.shutdown()


def test_event_webhook_retries_with_backoff():
    n = {"c": 0}

    def transport(*a, **k):
        n["c"] += 1
        if n["c"] < 3:
            raise base.ConnectorError("down")
        return 200, {}

    waits = []

    async def sleep(s):
        waits.append(s)

    w = WebhookEvents("https://example.com/h", "s", transport=transport)
    assert run(w.send({"id": "e1"}, sleep=sleep)) is True and waits == [1, 2]
    dead = WebhookEvents("https://example.com/h", "s", transport=lambda *a, **k: (500, {}))
    assert run(dead.send({"id": "e"}, attempts=2, sleep=sleep)) is False


def test_sms_and_email_senders_are_idempotent():
    sent = []

    def transport(method, url, **kw):
        sent.append(url)
        return 201, {"sid": "SM1"}

    s = TwilioSms("AC1", "tok", "+15550001111", transport=transport)
    assert run(s.send("+15550002222", "hi", "k")) == run(s.send("+15550002222", "hi", "k")) and len(sent) == 1

    class Smtp:
        sent = []
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): pass
        def login(self, u, p): pass
        def send_message(self, m): Smtp.sent.append(m["To"])

    e = SmtpEmail("h", 587, "u", "p", "from@x.test", smtp_cls=Smtp)
    run(e.send("a@x.test", "s", "b", "k")); run(e.send("a@x.test", "s", "b", "k"))
    assert Smtp.sent == ["a@x.test"]


def test_build_from_config_uses_env_names_only():
    c = build({"calendar": {"kind": "fake"}, "sms": {"kind": "fake"}})
    assert isinstance(c.calendar, base.Calendar) and isinstance(c.sms, base.Sms)
    with pytest.raises(base.ConnectorError):
        build({"tickets": {"kind": "webhook", "url_env": "NOPE_URL", "secret_env": "NOPE_SEC"}}, environ={})
    t = build({"tickets": {"kind": "webhook", "url_env": "U", "secret_env": "S"}}, environ={"U": "https://x.example/h", "S": "z"})
    assert isinstance(t.tickets, WebhookTickets)
    with pytest.raises(base.ConnectorError):
        build({"calendar": {"kind": "nope"}})
