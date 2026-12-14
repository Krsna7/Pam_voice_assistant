---
tags: [design, portal]
---

# Portal

The business owner's and the agency's web app. Code: `src/portal_core.py` (logic), `backend/portal_api.py` (thin FastAPI shell, `/api/v1`), `portal/` (plain-JS single page with a fixture mode). Built and tested offline. **Not run with a real browser session, a real identity provider or real client data.**

Run: `uvicorn backend.portal_api:app --port 8090` from the repo root (needs `fastapi` and `uvicorn`; the worker's `.venv` does not have them). Open `http://localhost:8090/`. Add `?demo` to the address to try the page on sample data with no backend.

## Who can do what
| Role | Can |
|---|---|
| read_only | see calls and the dashboard |
| staff | + inbox, bookings (edit, cancel), see full numbers |
| manager | + edit the draft, flag calls, export CSV, alerts, knowledge review, audit log, usage |
| owner | + publish and roll back, retention, export or erase a caller, manage users |
| agency_admin | everything, across clients, only through "view as" |

Full phone numbers show only to roles with `numbers.see`. Everything else gets the last four digits.

## Tenant isolation
The tenant comes from the signed-in user, never from the request path or body. The only way across is the `X-View-As` header, which only an agency admin may send, and which writes an audit line ("view_as") that the client sees in its own audit log. Tests in `tests/test_portal.py` check that tenant A cannot read tenant B's calls, messages, bookings, knowledge queue, audit log or users, and that a header cannot widen a customer's view.

## Editing the profile (draft, publish, rollback)
Edits go to a **draft**; the live profile does not change. Every edit validates the whole draft through `BusinessProfile`, so a bad change is refused and nothing is saved. "Publish" shows the diff, writes a new version and replaces the live file atomically; "Restore" publishes an old version again. Version 0 is the file as it was before the portal. A customer may edit wording, hours, services, FAQs, guardrails, escalation, survey, booking rules and the labels and hours of a team. A customer may **not** edit phone numbers, team numbers, connectors, the money tier, the profile id or the tenant (the agency does that), so a mistake in the portal cannot send calls to the wrong place or turn on payments.

## Sign-in
API keys (`pk_...`, shown once, only a salted hash is kept) or single sign-on with an OpenID Connect ID token (`src/sso.py`: RS256 against the provider's JWKS, or HS256 with a shared secret; issuer, audience and expiry checked; `none` and other algorithms refused). `SSO_MAPPING_FILE` maps email domains or groups to a tenant and role. An unmapped person gets no tenant and is refused: a tenant is never guessed. SSO has been tested with generated keys only, not Okta, Entra ID or Google.

## Data it shows, and what each figure means
Every dashboard figure is returned with its definition (`observability.DEFINITIONS`). The value view uses the numbers the owner types in settings and says so: it is an estimate, not revenue. Billing is computed from metered minutes against a plan table (`portal_core.PLANS`, example prices: set your own); **no payment is collected**.

## Not built
Listen-in and takeover on live calls (the live-calls list needs the LiveKit API and is not wired in the page), recording playback, audio preview of voices, email delivery of the weekly report on a schedule (the function exists; nothing calls it on a timer), a billing provider, and a visual design pass. Transcripts are not stored unless the business sets `retention.transcripts_days` and the runtime stores them (it does not yet).

## Related
[Connectors](CONNECTORS.md) · [Profiles](PROFILES.md) · [Compliance](../05-operations/COMPLIANCE.md)
