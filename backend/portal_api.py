"""The portal API, version 1: a thin FastAPI shell over src/portal_core.py.

Run: uvicorn backend.portal_api:app --port 8090   (from the repo root; needs fastapi and uvicorn)

Every route takes the tenant from the signed-in user. The only way to see another tenant is `X-View-As` from an agency admin,
which is audited. The browser portal in portal/ is served from the same app at /.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import JSONResponse, PlainTextResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import portal_core as core  # noqa: E402
import sso  # noqa: E402

app = FastAPI(title="Voice assistant portal API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
_origins = [o.strip() for o in os.getenv("PORTAL_ALLOWED_ORIGINS", "").split(",") if o.strip()]
if _origins:
    app.add_middleware(CORSMiddleware, allow_origins=_origins, allow_headers=["Authorization", "X-View-As", "Content-Type"],
                       allow_methods=["GET", "POST", "PUT", "DELETE"])


@app.exception_handler(core.PortalError)
async def _portal_error(_req: Request, exc: core.PortalError):
    return JSONResponse({"error": exc.text}, status_code=exc.code)


def connectors_for(tenant: str):
    """The tenant's connectors (fakes unless configured). Overridden in tests."""
    import connectors as conn
    from security import TokenVault

    prof = core._tenant_profile(tenant)
    try:
        vault = TokenVault()
    except Exception:  # no vault key set: only connectors that need no stored token work
        vault = None
    return conn.build(prof.connectors, environ=os.environ, vault=vault, tenant=tenant)


def who(authorization: str = Header(default=""), x_view_as: str = Header(default="")) -> core.Principal:
    key = authorization[7:] if authorization.lower().startswith("bearer ") else ""
    me = core.Users().authenticate(key) if key else None
    if me is None:
        raise HTTPException(401, "sign in first")
    if x_view_as:
        return core.view_as(me, x_view_as)
    if me.role == "agency_admin":
        me.tenant = ""  # an agency admin has no tenant of their own: they must choose one
    return me


def tenant_user(p: core.Principal = Depends(who)) -> core.Principal:
    if not p.tenant:
        raise HTTPException(400, "choose a client first (X-View-As)")
    return p


def _dt(v: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(v) if v else None
    except ValueError:
        raise HTTPException(400, "dates look like 2026-03-02T00:00:00+00:00")


# ---- sign-in
@app.get("/api/v1/health")
def health():
    return {"ok": True}


@app.get("/api/v1/me")
def me(p: core.Principal = Depends(who)):
    return {"email": p.email, "role": p.role, "tenant": p.tenant, "impersonating": p.impersonating,
            "permissions": sorted(core.PERMS[p.role]), "branding": core.branding(p.tenant) if p.tenant else None}


class SsoIn(BaseModel):
    id_token: str


@app.post("/api/v1/auth/sso")
def sso_login(body: SsoIn):
    """Exchange an identity provider's ID token for a portal session key (shown once)."""
    issuer, audience = os.getenv("SSO_ISSUER", ""), os.getenv("SSO_AUDIENCE", "")
    if not (issuer and audience):
        raise HTTPException(404, "single sign-on is not set up")
    jwks = None
    if os.getenv("SSO_JWKS_FILE"):
        jwks = json.loads(Path(os.environ["SSO_JWKS_FILE"]).read_text("utf-8"))
    elif os.getenv("SSO_JWKS_URL"):
        from connectors.http import request_json

        _, jwks = request_json("GET", os.environ["SSO_JWKS_URL"])
    try:
        claims = sso.verify_id_token(body.id_token, jwks=jwks, secret=os.getenv("SSO_HS256_SECRET", ""), issuer=issuer, audience=audience)
    except sso.SsoError as exc:
        raise HTTPException(401, f"sign-in refused: {exc}")
    mapping = {}
    if os.getenv("SSO_MAPPING_FILE"):
        mapping = json.loads(Path(os.environ["SSO_MAPPING_FILE"]).read_text("utf-8"))
    role, tenant = sso.map_claims(claims, mapping)
    user = core.Users().sso_login(claims.get("email", ""), role, tenant)
    key = core.Users().issue_session(user.user)
    core.audit(user, "sso_login")
    return {"key": key, "role": user.role, "tenant": user.tenant}


# ---- overview and analytics
@app.get("/api/v1/overview")
def overview(days: int = Query(7, ge=1, le=90), p: core.Principal = Depends(tenant_user)):
    return core.overview(p, days)


@app.get("/api/v1/value")
def value(days: int = Query(30, ge=1, le=365), p: core.Principal = Depends(tenant_user)):
    return core.value_view(p, days)


class ValueIn(BaseModel):
    per_booking: float = 0
    per_lead: float = 0
    per_message: float = 0


@app.put("/api/v1/value")
def set_value(b: ValueIn, p: core.Principal = Depends(tenant_user)):
    return core.set_value_settings(p, b.per_booking, b.per_lead, b.per_message)


@app.get("/api/v1/quality")
def quality(days: int = Query(14, ge=1, le=90), p: core.Principal = Depends(tenant_user)):
    return core.quality_view(p, days)


@app.get("/api/v1/report/weekly")
def weekly(p: core.Principal = Depends(tenant_user)):
    return core.weekly_report(p)


@app.get("/api/v1/alerts")
def alerts(p: core.Principal = Depends(tenant_user)):
    return core.current_alerts(p)


@app.get("/api/v1/alerts/prefs")
def get_prefs(p: core.Principal = Depends(tenant_user)):
    return core.alert_prefs(p)


@app.put("/api/v1/alerts/prefs")
def put_prefs(b: dict, p: core.Principal = Depends(tenant_user)):
    return core.set_alert_prefs(p, b)


# ---- calls
@app.get("/api/v1/calls")
def calls(outcome: str = "", handoff: str = "", tag: str = "", q: str = "", since: str | None = None, until: str | None = None,
          limit: int = Query(100, ge=1, le=500), p: core.Principal = Depends(tenant_user)):
    return core.list_calls(p, since=_dt(since), until=_dt(until), outcome=outcome, handoff=handoff, tag=tag, q=q, limit=limit)


@app.get("/api/v1/calls/missed")
def missed(p: core.Principal = Depends(tenant_user)):
    return core.missed_calls(p)


@app.get("/api/v1/calls/{room}")
def call(room: str, p: core.Principal = Depends(tenant_user)):
    return core.get_call(p, room)


class FlagIn(BaseModel):
    verdict: str
    note: str = ""


@app.post("/api/v1/calls/{room}/flag")
def flag(room: str, b: FlagIn, p: core.Principal = Depends(tenant_user)):
    return core.flag_call(p, room, b.verdict, b.note)


@app.get("/api/v1/export/{kind}", response_class=PlainTextResponse)
def export(kind: str, p: core.Principal = Depends(tenant_user)):
    return PlainTextResponse(core.export_csv(p, kind), media_type="text/csv")


@app.get("/api/v1/calls-flagged/scenarios", response_class=PlainTextResponse)
def flagged(p: core.Principal = Depends(tenant_user)):
    return PlainTextResponse(core.flagged_to_scenarios(p), media_type="text/yaml")


# ---- inbox
@app.get("/api/v1/messages")
def messages_(status: str = "", p: core.Principal = Depends(tenant_user)):
    return core.list_messages(p, status)


class MsgIn(BaseModel):
    status: str = ""
    assignee: str = ""


@app.put("/api/v1/messages/{mid}")
def message_update(mid: str, b: MsgIn, p: core.Principal = Depends(tenant_user)):
    return core.update_message(p, mid, status=b.status, assignee=b.assignee)


class ReplyIn(BaseModel):
    text: str


@app.post("/api/v1/messages/{mid}/reply")
async def message_reply(mid: str, b: ReplyIn, p: core.Principal = Depends(tenant_user)):
    return await core.reply_to_message(p, mid, b.text, connectors_for(p.tenant))


# ---- bookings
@app.get("/api/v1/bookings")
def bookings(past: bool = False, p: core.Principal = Depends(tenant_user)):
    return core.list_bookings(p, past)


@app.delete("/api/v1/bookings/{bid}")
async def booking_cancel(bid: str, p: core.Principal = Depends(tenant_user)):
    return await core.cancel_booking(p, bid, connectors_for(p.tenant))


class MoveIn(BaseModel):
    start: str


@app.put("/api/v1/bookings/{bid}")
async def booking_move(bid: str, b: MoveIn, p: core.Principal = Depends(tenant_user)):
    return await core.move_booking(p, bid, b.start, connectors_for(p.tenant))


@app.get("/api/v1/waitlist")
def waitlist(p: core.Principal = Depends(tenant_user)):
    return core.list_waitlist(p)


# ---- settings: draft, diff, publish, versions
@app.get("/api/v1/config")
def config(p: core.Principal = Depends(tenant_user)):
    return {"draft": core.draft(p), "editable": sorted(core.CUSTOMER_EDITABLE) if not p.can("config.agency") else "all"}


@app.put("/api/v1/config/{section}")
def config_set(section: str, body: dict, p: core.Principal = Depends(tenant_user)):
    core.set_section(p, section, body.get("value"))
    return {"ok": True}


@app.delete("/api/v1/config/draft")
def config_discard(p: core.Principal = Depends(tenant_user)):
    core.discard_draft(p)
    return {"ok": True}


@app.get("/api/v1/config-diff")
def config_diff(p: core.Principal = Depends(tenant_user)):
    return core.diff(p)


class PublishIn(BaseModel):
    note: str = ""


@app.post("/api/v1/config-publish")
def config_publish(b: PublishIn, p: core.Principal = Depends(tenant_user)):
    return core.publish(p, b.note)


@app.get("/api/v1/config-versions")
def config_versions(p: core.Principal = Depends(tenant_user)):
    return core.versions(p)


@app.post("/api/v1/config-rollback/{version}")
def config_rollback(version: int, p: core.Principal = Depends(tenant_user)):
    return core.rollback(p, version)


@app.get("/api/v1/config-preview")
def config_preview(p: core.Principal = Depends(tenant_user)):
    return core.preview_prompt(p)


@app.post("/api/v1/import/{kind}")
async def import_(kind: str, request: Request, p: core.Principal = Depends(tenant_user)):
    return {"imported": core.import_csv(p, kind, (await request.body()).decode("utf-8", "replace"))}


# ---- knowledge
class IngestIn(BaseModel):
    text: str = ""
    url: str = ""


@app.post("/api/v1/knowledge/ingest")
def knowledge_ingest(b: IngestIn, p: core.Principal = Depends(tenant_user)):
    return {"added": core.ingest_url(p, b.url) if b.url else core.ingest_text(p, b.text)}


@app.get("/api/v1/knowledge/candidates")
def knowledge_list(p: core.Principal = Depends(tenant_user)):
    return core.candidates(p)


class ReviewIn(BaseModel):
    decision: str
    edited: dict | None = None


@app.post("/api/v1/knowledge/candidates/{cid}")
def knowledge_review(cid: str, b: ReviewIn, p: core.Principal = Depends(tenant_user)):
    return core.review_candidate(p, cid, b.decision, b.edited)


# ---- integrations, numbers, onboarding
@app.get("/api/v1/integrations")
def integrations(p: core.Principal = Depends(tenant_user)):
    return core.integrations(p)


@app.get("/api/v1/numbers")
def numbers(p: core.Principal = Depends(tenant_user)):
    return core.numbers_status(p)


@app.get("/api/v1/onboarding")
def onboarding(p: core.Principal = Depends(tenant_user)):
    return core.onboarding(p)


@app.post("/api/v1/onboarding/test-call-done")
def test_call_done(p: core.Principal = Depends(tenant_user)):
    core.mark_test_call(p)
    return {"ok": True}


# ---- data controls, audit, billing
@app.get("/api/v1/data/retention")
def retention_get(p: core.Principal = Depends(tenant_user)):
    return core.retention_settings(p)


@app.put("/api/v1/data/retention")
def retention_put(body: dict, p: core.Principal = Depends(tenant_user)):
    return core.set_retention(p, body)


class NumberIn(BaseModel):
    number: str


@app.post("/api/v1/data/export-caller")
def data_export(b: NumberIn, p: core.Principal = Depends(tenant_user)):
    return core.export_caller_data(p, b.number)


@app.post("/api/v1/data/erase-caller")
def data_erase(b: NumberIn, p: core.Principal = Depends(tenant_user)):
    return core.erase_caller_data(p, b.number)


@app.get("/api/v1/audit")
def audit_(p: core.Principal = Depends(tenant_user)):
    return core.audit_log(p)


@app.get("/api/v1/billing/usage")
def usage(month: str = "", p: core.Principal = Depends(tenant_user)):
    return core.usage(p, month)


@app.get("/api/v1/billing/invoice")
def invoice(month: str = "", p: core.Principal = Depends(tenant_user)):
    return core.invoice(p, month)


@app.get("/api/v1/users")
def users(p: core.Principal = Depends(tenant_user)):
    p.need("users.manage")
    return core.Users().for_tenant(p.tenant)


class UserIn(BaseModel):
    email: str
    role: str
    name: str = ""


@app.post("/api/v1/users")
def user_create(b: UserIn, p: core.Principal = Depends(tenant_user)):
    p.need("users.manage")
    if b.role == "agency_admin":
        raise HTTPException(403, "agency admins are made by the agency")
    uid, key = core.Users().create(b.email, b.role, p.tenant, b.name)
    core.audit(p, "users.create", f"{b.role}")
    return {"id": uid, "key": key, "note": "Shown once. Give it to the user; only a hash is kept."}


# ---- agency
@app.get("/api/v1/agency/clients")
def agency_clients(days: int = 7, p: core.Principal = Depends(who)):
    return core.agency_overview(p, days)


@app.get("/api/v1/agency/templates")
def agency_templates(p: core.Principal = Depends(who)):
    return core.templates(p)


class CloneIn(BaseModel):
    pack: str
    id: str
    name: str
    number: str = ""
    timezone: str = ""


@app.post("/api/v1/agency/clone")
def agency_clone(b: CloneIn, p: core.Principal = Depends(who)):
    return core.clone_template(p, b.pack, b.id, b.name, b.number, b.timezone)


@app.put("/api/v1/agency/plan/{tenant}")
def agency_plan(tenant: str, body: dict, p: core.Principal = Depends(who)):
    return {"plan": core.set_plan(p, tenant, str(body.get("plan", "")))}


@app.put("/api/v1/agency/branding/{tenant}")
def agency_branding(tenant: str, body: dict, p: core.Principal = Depends(who)):
    return core.set_branding(p, tenant, body)


@app.get("/api/v1/branding")
def branding_public(request: Request):
    """Public: the white-label look for the domain the portal was opened on (no data)."""
    found = core.branding_for_host(request.headers.get("host", ""))
    return found or {"product_name": "Voice Assistant", "primary_color": "#1f5eff", "logo_url": ""}


_static = ROOT / "portal"
if (_static / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(_static), html=True), name="portal")
