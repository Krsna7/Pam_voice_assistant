---
tags: [design, integrations]
---

# Connectors

A connector is a small adapter between the call runtime and a client's system. The runtime talks to one interface per kind; the profile says which adapter to use. Code: `connectors/`. Built offline with fakes; **no connector has run against a real service yet.**

## The interfaces (`connectors/base.py`)
| Kind | What it does | Adapters built |
|---|---|---|
| `calendar` | busy times, create, move, cancel, get (one event id per booking key) | `fake`, `google` (REST, event id = hash of the key, a 409 counts as done) |
| `tickets` | create, get, update a case | `fake`, `webhook` |
| `contacts` | find or upsert a person by hashed caller key | `fake`, `webhook` |
| `lookup` | read-only status by kind (order, ticket, bill, outage) | `fake`, `webhook` |
| `sms` | send a text, once per key | `fake`, `twilio` |
| `email` | send an email, once per key | `fake`, `smtp` |
| `payments` | create a pay-by-link for an approved amount | `fake`, `stripe` (Checkout link) |
| events (outbound) | call events to the client's system, with retries | `webhook` |

Every adapter takes an idempotency `key`. A repeat with the same key must not create a second thing. Calls go through the action layer (`src/actions.py`), which adds tiers, verification, confirmation, a breaker, limits and audit before any adapter runs.

## Profile config
```yaml
connectors:
  calendar: {kind: google, calendars: {dr_lee: "<calendar id>"}, token_name: acme_google}
  tickets:  {kind: webhook, url_env: ACME_TICKETS_URL, secret_env: ACME_TICKETS_SECRET}
  sms:      {kind: twilio, sid_env: ACME_TWILIO_SID, token_env: ACME_TWILIO_TOKEN, from_env: ACME_SMS_FROM}
```
Rules the schema enforces: a secret is only ever named (`*_env`, `*_name`), never written in the file. Web addresses must be `https`. Webhook calls are signed (HMAC, 300 s window) and checked by the SSRF guard (`src/security.py`: no private, loopback, link-local or metadata addresses, also after redirects).

## Customer-owned accounts (feature 17.17)
Each client's keys are their own: separate environment variables per client (`ACME_*`), or OAuth tokens in the encrypted vault (`TOKEN_VAULT_KEY`, Fernet, rotation supported). Nothing is shared between clients and no key is held by the agency in a profile. Use `scripts/new_client.py` to get the variable names a client needs.

## Add a connector
1. Implement the Protocol in `connectors/<name>.py`; use `connectors/http.py` for web calls (SSRF guard, timeouts, retries).
2. Register the `kind` in `connectors/__init__.py` and in the profile validator (the connector checks in `BusinessProfile`, `src/business_profile.py`).
3. Add a fake-server test (see `tests/test_security_actions.py`) and an eval scenario. Then test against a sandbox account **with the client's consent** and note it in PROGRESS.
4. Never log message bodies, numbers or tokens.

## Not verified
Google Calendar (OAuth consent, quota, time zones), Twilio, Stripe, SMTP providers and webhook receivers have only been exercised against local fakes. Salesforce, Zendesk, HubSpot, ServiceNow and Microsoft 365 are not built; a client using them goes through the `webhook` adapter or a new adapter.

## Related
[Architecture](ARCHITECTURE.md) · [Profiles](PROFILES.md) · [Portal](PORTAL.md)
