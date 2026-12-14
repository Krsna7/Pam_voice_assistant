---
tags: [operations, security]
---

# Security assessment pack

What a buyer's security team will ask for. **The independent penetration test has not been done and cannot be produced by this repo.** Commission one before selling to a regulated client, using the scope below.

## Data flow
```
Caller phone --PSTN--> Carrier (SIP) --> LiveKit SIP --> LiveKit room <--> Worker (agent.py)
                                                                            |-- speech model provider (audio and text)
                                                                            |-- connectors (client's calendar, CRM, SMS, payments) over HTTPS
                                                                            `-- data/ (messages, calls, bookings, audit)  <-- Portal API <-- Browser
```
Personal data: the caller's number (held in memory for the call; stored only as a salted hash), what they say (sent to the model provider; not stored by default), messages and intake answers (stored, per retention), booking details (stored and sent to the client's calendar).

## Access controls
- Portal: per-user API keys (hashed), roles, server-side tenant isolation, audited agency "view as", SSO option, every change audited.
- Worker: caller-ID verification before the model speaks; code decides hours, permissions, limits and transfer targets; transfer numbers only from an allow-list; action tiers with verification and confirmation; a circuit breaker per connector.
- Secrets: environment variables or the encrypted vault (`TOKEN_VAULT_KEY`); never in the repo or a profile; a rotation function exists; a secrets manager is **not** integrated.

## Threat model (summary)
| Threat | Mitigation | Test |
|---|---|---|
| Caller talks the model into a transfer, a booking or a refund | rules in code, confirmation tokens, tiers, limits | `evals/redteam/`, `tests/test_security_actions.py` |
| Prompt injection by spoken or tool-returned text | injection detector, tool text cleaned, reminders | `tests/test_redteam_languages.py` |
| Model makes an unapproved promise or price | output guardrails with correction, approved-offers list | `tests/test_phases_4_6.py` |
| Caller reads data that is not theirs | verification, ownership by hashed caller key, "not found" for both missing and not yours | `tests/test_phases_4_6.py` |
| SSRF through a webhook or the knowledge fetch | `security.check_url` (private ranges, metadata, redirects) | `tests/test_security_actions.py`, `tests/test_sso_ingest.py` |
| Forged webhook | HMAC signature with timestamp window | `tests/test_security_actions.py` |
| One tenant reads another's data in the portal | tenant from the signed-in user only | `tests/test_portal.py` |
| Stolen portal key | hashed at rest; revoke; SSO option; **no expiry or MFA on keys yet** | none |
| Toll fraud or robocall flood | spam filter, rate limits, concurrency cap, daily limits | `tests/test_watch_observability.py` |
| Data left after a client leaves | retention purge, export, erase | `tests/test_retention_scripts.py` |

## Pen-test scope to hand a tester
Portal API (`/api/v1`, all roles, tenant boundary, `X-View-As`), SSO token verification, the knowledge fetch (SSRF), webhook signing, the worker's tool surface through spoken input (injection, social engineering), SIP and LiveKit exposure, the container image and its dependencies, and secret handling. Out of scope unless agreed: the carrier, LiveKit Cloud and the model providers' own infrastructure.

## Known gaps
No MFA or key expiry; no rate limit on the portal API itself; no encryption at rest in this code; no dependency or container scan in CI; no automated secret scan (the `.gitignore` is the only guard). Treat these as the first hardening tasks.

## Related
[Compliance](COMPLIANCE.md) · [Portal](../04-design/PORTAL.md)
