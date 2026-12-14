---
tags: [build-record, status]
---

# Progress

Status of each build phase. Feature IDs refer to `notes/02-product/FEATURES.md`; the phase plan and exit gates are in `notes/03-plan/BUILD_PLAN.md`.
"Verified" means an offline test passes. Nothing here has been run against a live phone call or a real model provider yet.

Test suite: 624 offline tests, all passing (`python -m pytest -q`; the portal tests need `fastapi`, so run it in an environment that has the backend requirements), plus 40 scenarios in `evals/scenarios/` and `evals/redteam/`.

## Status at a glance
```mermaid
flowchart LR
    P0["0 Stabilise and test harness"] --> P1["1 Profile and call lifecycle"]
    P1 --> P2["2 Keypad, routing, handoff"]
    P2 --> P3["3 Conversation and knowledge"]
    P3 --> P4["4 Action layer and integrations"]
    P4 --> P5["5 Booking and scheduling"]
    P5 --> P6["6 Self-service and industry packs"]
    P6 --> P7["7 Outbound and proactive"]
    P7 --> P8["8 Quality, evals, observability"]
    P8 --> P9["9 Compliance and security"]
    P9 --> P10["10 Product layer"]
    P10 --> P11["11 Scale and reliability"]
    classDef done fill:#d9f2d9,stroke:#2e7d32,color:#000
    classDef next fill:#fff3cd,stroke:#b8860b,color:#000
    classDef todo fill:#f2f2f2,stroke:#999,color:#000
    class P0,P1,P2,P3,P4,P5,P6,P7,P8,P9,P10,P11 done
```
Green: built and verified offline (not live; parts of Phase 2 that need a live call are listed in its section). The UI track (U0 to U5) is built offline too; see [BUILD_PLAN](BUILD_PLAN.md). Nothing is checked on a live call, a real provider, a real client system or a real browser session.

## What "verified" covers
```mermaid
flowchart LR
    A["Code written"] --> B["Offline test passes"]
    B --> C["Scenario passes in evals/"]
    C --> D["Live call on each provider"]
    D --> E["Done"]
    classDef have fill:#d9f2d9,stroke:#2e7d32,color:#000
    classDef lack fill:#f2f2f2,stroke:#999,color:#000
    class A,B,C have
    class D,E lack
```
Everything marked built stops at the third box. The live-call step needs provider keys and a phone number; the checklist is in [E2E_TEST_PLAN](../06-testing/E2E_TEST_PLAN.md).

## Phase 0: stabilise what exists and build the test harness

| ID | What | Status |
|---|---|---|
| 1.9 | One transfer per call: overlapping or repeated transfer requests send a single REFER; a failed transfer can be retried | Built, verified offline |
| 1.10, 1.11 | Structured transfer results with a recorded reason (`transfer_detail`), and timeouts on LiveKit transfer and hang-up calls | Built, verified offline |
| 3.2 | International phone numbers: E.164 everywhere, `DEFAULT_COUNTRY_CODE` for callers who dial without a `+` | Built, verified offline |
| 1.12 | Recovery from a recoverable model error: a short filler, one retry, then a handoff after `MODEL_RECOVERY_MAX` | Built, verified offline with fakes |
| 9.9 / 3.13 | No hard-coded address or secret in `config/livekit.yaml` | Partly done: values moved to environment variables. Rotation and a secrets manager are not built |
| 7.6 | Offline scenario runner (`evals/runner.py`) | Built |
| – | Account status check in the backend (`REGISTERED_STATUSES`) | Built, verified offline |

Bug found and fixed on the way: the caller-ID reader searched `sip.phoneNumber` for any 10 digits, so a UK number `+44 2125550101` was verified as the US number 212-555-0101.

Not verified: `--node-ip` and `LIVEKIT_KEYS` in `docker-compose.yml` against livekit-server v1.8.4; live runs on the four model providers (they need keys).

## Phase 1: business profile and call lifecycle

| ID | What | Status |
|---|---|---|
| 10.1, 4.3, 2.7 | A business is one validated YAML profile, found by the dialed number, rendered into the prompt; the call flow is data | Built, verified offline |
| 18.2, 18.3, 18.38, 17.10 | Locations, service catalog, glossary, "transcripts may be wrong" rule | Built. Provider keyword boosting for speech-to-text is not |
| 1.19, 18.32, 17.1 | Hours, holidays, closure banners and next-open time computed in code; transfers to closed teams refused in code | Built, verified offline. After-hours "take a message" waits for Phase 4 |
| 17.5, 6.1, 6.2 | AI disclosure, then recording-consent line, then greeting, all from the profile | Built, verified offline |
| 20.2 | "Hold on" pauses the silence timers (fixes defect K10) | Built, verified offline with fake events |
| 20.5 | A spoken goodbye ends the call after the assistant finishes | Built, verified offline with fake events |
| 20.1, 20.3 | Protected opening; back-channel tolerance | Wired as session settings. **Needs live verification**: realtime models handle turn-taking on their side |
| 20.4, 20.6, 20.7, 20.8, 12.13, 1.22 | Dead-air answer, wrong number, style policy, recording and AI objections, slow mode, languages | Prompt rules only. The model's behaviour is not yet measured |
| 1.24 | Noise-cancellation model is a setting (`NOISE_MODEL`: `bvc`, `bvc_telephony`, `nc`, `off`); the default stays `bvc` | Built, verified offline. Which model sounds better, and whether it works on a self-hosted server, need live calls |
| 1.25 | Turn sensitivity per profile: OpenAI eagerness, Gemini start, end and pause settings, Nova turn detection; empty keeps the provider default | Built, verified offline that the settings reach the model arguments. Their effect is not measured |
| 17.9 | Filler line ("Let me check that.") when the caller-number lookup runs longer than `limits.filler_delay_s`, using the framework's `RunContext.with_filler` | Built for that one lookup, verified offline with a fake. Other slow steps (a calendar, later) will use the same helper |
| – | The silence handler ignores an "away" report while the agent is speaking or thinking | Built, verified offline |
| 17.7, 20.25 | Cached greeting audio, pre-recorded lines | Not built |

Exit gate check (`notes/03-plan/BUILD_PLAN.md`):
- A business is fully described by one profile: yes.
- A different dialed number loads a different profile with no code change: yes (tested through the entrypoint).
- After-hours, disclosure and consent lines play from the profile: the lines are built from the profile and tested; playing them needs a live call.
- The telecom flow runs as one profile with unchanged behaviour: every exact script line is kept (tested). Behaviour with a real model is not re-measured.

## Follow-ups from the second research pass (2026-12-13)

Found by comparing what we built with the reference repos and the framework; details and sources are in [BETTER_IMPLEMENTATIONS](../07-research/BETTER_IMPLEMENTATIONS.md). None is built.

| Item | Why | Phase |
|---|---|---|
| 1.24 live part: compare `bvc` with `bvc_telephony` on real calls, then pick the default; check noise cancellation on a self-hosted server (`env.example` says BVC needs LiveKit Cloud) | The setting exists; the choice needs ears. The `try/except` would not catch a refusal at runtime | 1 (live) |
| 1.25 live part: choose eagerness and sensitivity values per business | The fields exist and default to the provider's setting | 1 (live) |
| Echo counted as an interruption, and backchannel words | Cascaded pipelines only; our speech-to-speech models decide on their side. Check per provider first | 1 (live) |
| 20.26 `EndCallTool` next to the goodbye detector | Our detector is English only | 2 |
| 2.4 `GetDtmfTask` instead of Bolna's accumulator | Same framework | 2 |
| 17.2, 3.15 Google Calendar rules and encrypted tokens from the MIT Hiberius repo | Replaces an AGPL-only reference | 4 and 5 |

## Phase 2: keypad, routing and handoff (first slice)

Built and verified offline with fakes. Nothing has run on a live call, and no real keypad event has reached the code.

| ID | What | Status |
|---|---|---|
| 2.3, 3.10 | One router (`tools._transfer`) for spoken requests, keypad presses and escalations; the destination must be one of the profile's own transfer targets | Built, verified offline |
| 2.2, 2.5 | Keypad menu keys from the profile (`keypad.menu`); debounce, SIP caller only, ignored during a transfer; each press logged as an outcome, never a digit | Built, verified offline. Real `sip_dtmf_received` events are untested |
| 2.6 | Multi-level keypad menus: a menu value `menu:<id>` opens a sub-menu; `*` goes back, `#` repeats; the spoken line comes from the profile, so the model does not invent options; a refused transfer stays in the menu | Built, verified offline (`tests/test_menus.py`) |
| 2.4 | Phone-number entry on the keypad while the caller is being verified: ends with `#` or a quiet spell, `*` clears, uses one of the two attempts. **Our own small accumulator**, not the framework's `GetDtmfTask`: that task is beta and runs through the model, while verification must stay in code | Built, verified offline; off unless the profile sets `keypad.number_entry` (on for the telecom profile) |
| 1.18, 1.16 | `take_message`: written and synced to a local file before "saved" is said; a failed write is reported; content never logged. Callback number optional and checked | Built, verified offline. Nothing delivers the messages to staff yet (email or text: Phase 4, inbox: U2) |
| 14.1, 14.5 | Handoff record (reason code, short summary, verified or not) saved before each transfer; `X-Handoff-Reason` SIP header | Built, verified offline. Whether the carrier forwards the header, and whether the receiving person ever sees the record, are not verified |
| 14.4, 17.13 | Escalation in code: asked for a person, angry, two confused turns in a row, or a sensitive phrase from the profile. The verification gate is not weakened: the caller is asked to finish verifying, then connected. Closed target: the after-hours route, else the caller is told no one is available. At most 2 attempts per call | Built, verified offline. English phrases only; the rules err toward doing nothing |
| – | After-hours mode `message` in the profile | Built |
| 1.13 | Second-model fallback: `FALLBACK_PROVIDER` wraps the two realtime models in LiveKit's `RealtimeModelFallbackAdapter` (it keeps the chat context across a swap). If the two cannot be combined, the call uses the main model alone | Built, verified offline with the real classes. Never swapped on a live failure; the swap itself needs a live check |
| 17.3 | Overflow: a target's `overflow` route takes the call when the target is closed, and once more when the carrier refuses or times out the transfer. Applies to speech, keypad and escalation, since they share the router | Built, verified offline. A target that is busy or does not answer after a **blind** transfer cannot be seen from here; that needs the warm transfer below |
| 18.31 | Priority callers recognised from caller ID (profile `vip`); their request for a person goes to `vip.route`; the prompt is told. Verification is not skipped | Built, verified offline. Real caller-ID formats from a carrier untested |
| 20.26 | `end_call` tool: ends the call in any language after the closing line, refused during a transfer, a hold, or after a safety phrase. **Our own thin tool**, not the framework's `EndCallTool`: that tool deletes the room itself and cannot be vetoed by our guards; ours goes through the same guarded goodbye path as the spoken-goodbye detector. Default off (`limits.model_may_end_call`) until a live check; on in the dental demo | Built, verified offline |
| 14.2, 14.3 | Handoff record now carries a screen pop (verified, priority, overflow, FAQ hits and misses, safety events) and, if the profile asks, the last turns with digits and emails masked | Built, verified offline. Nothing shows the record to the person yet (inbox: U2) |
| 17.4 | Outage forwarding is a carrier setting: steps and a test are in `TELEPHONY.md` section 4 | Written, not tested with a carrier |
| 17.12 | Wording audit: a test over every scripted line and profile greeting rejects reflexive phrases and menu-style lists | Built |

Not built in Phase 2, and why: 1.14 warm transfer, 1.15 transfer-then-resume, 14.6 hand back and 1.17 hold music need a live call with a second phone (LiveKit has `WarmTransferTask` and `BackgroundAudioPlayer`; both need a live check first); 18.39 presence-aware transfer needs a presence source, which is a connector (Phase 4); 18.40 voicemail transcription needs recording and speech-to-text (Phase 4 and 9); 1.23 bystander-voice filtering needs live audio.

## Phase 3: first slice (answers from the business's own text, safety line)

Built and verified offline (`tests/test_phase3.py`, scenarios S-301 to S-304). Nothing has run on a live call.

| ID | What | Status |
|---|---|---|
| 4.4, 11.14, 15.1 | `answer_question` tool over the profile's `faqs`: found by word overlap in code (`src/knowledge.py`), returns the business's own answer or `no_answer`; the prompt says to read back only that and to offer a message or a person on a miss. Counts `faq_hits` and `faq_misses` in the call summary; logs the entry id, never the question | Built, verified offline. Partial: no document or website ingestion with human review (18.44), no embeddings, no cited source spoken |
| 20.17 | Safety line: danger phrases (self-harm, violence or abuse, medical emergency) are caught in code from the caller's words and the profile's scripted line is spoken at once (default: call 911, or 988 for self-harm; set per country). Not gated by verification or hours; at most twice a call; optional `safety.route` also connects a person; the text is never logged | Built, verified offline. English phrases only; real speech untested, and wording of false positives and misses needs a live check |

## Phases 3 to 11 and the UI track (built offline, 2026-12-14)

Everything below passes offline tests and scenarios against fakes. **None of it has run on a live call, a real provider, a real client system or a real browser session.** Status markers in `FEATURES.md` use ◐ for this state. Where a "done" test needs a live call it is listed under "unverified".

### Phase 3: conversation intelligence
`src/dates.py` (relative dates in code, "next Friday" flagged as ambiguous, past dates for claims), `src/spoken.py` (digits, dates, times, money, emails, spelled words, two or three options at a time), `src/intake.py` (slot-by-slot forms with validation, conditional questions, read-back that skips sensitive fields, urgency rules, scoring), `src/tone.py` (rushed, anxious, confused, angry, slow, third party, venting, probing, complaint, repeat; the repair ladder), `src/callers.py` (hashed caller memory with expiry), `src/guardrails.py` (promises, advice, blocked terms, competitors, unapproved prices; injection detector; approved-offers list), `src/watch.py` (wires these into the live call: card number nudge, injection reminders, sensitive-topic disclaimers said exactly once, robocall phrase, tone hints, accessibility slow mode, output correction), `src/prompt_ext.py`, Spanish and French phrase sets, `src/ingest.py` (website or pasted text to FAQ candidates a person must approve). Tests: `test_spoken_dates.py`, `test_intake.py`, `test_watch_observability.py`, `test_redteam_languages.py`.
Unverified: how the real models follow the injected hints; Spanish and French wording (first pass, needs a native speaker); speech-vocabulary boosting, intent confidence and pre-recorded lines are not built.

### Phase 4: action layer and connectors
`src/actions.py` (tiers off by default for money, caller-ID or PIN or code verification per action, confirm tokens with a 120 s life, idempotency, per-connector circuit breaker, names-only audit, undo, daily limits per caller, minimal data to the model, business-rule refusals as `Declined`), `connectors/` (interfaces, fakes, Google Calendar, webhook with signing and retries, Twilio, SMTP, Stripe), `src/security.py` (SSRF guard, HMAC signing, PII masking, rate limiter, spam filter, Fernet token vault with rotation, audit of access). Tests: `test_security_actions.py`.
Unverified: every real adapter; OAuth consent flow (tokens are stored and refreshed by code that has only seen fakes).

### Phase 5: booking
`src/booking.py`: availability from hours, holidays, closures, buffers, notice, window, resource hours and capacity; book, series (all or nothing), reschedule, cancel, waitlist with SMS backfill, class registration; a caller sees only their own bookings. Tests: `test_phases_4_6.py`, scenarios S-401 to S-415.
Unverified: time zones and daylight-saving edges against a real calendar.

### Phase 6: self-service and industry packs
`src/selfservice.py` (lookups with field filtering, branching scripts), `src/stepup.py` (PIN, date of birth, texted code; three tries), `src/extras.py` (payment link only for an amount set by a lookup or an approved offer, links, summaries by text and email, account changes, consent log, closing recap built in code), `profiles/packs/` (ten fictional industry packs), `scripts/new_client.py`. Money actions stay off by default. Taking a card number by phone is deliberately not built: a caller who starts reading one is stopped and offered a link. Tests: `test_packs.py`, `test_phases_4_6.py`.

### Phase 7: outbound
`src/outbound.py` (campaigns, windows capped at 08:00 to 21:00 callee-local, retries, concurrency, per-minute rate, breaker pause, do-not-call list kept as hashes, voicemail and screener classification, reminder, no-show and new-lead generators), `src/outbound_call.py` (re-checks the do-not-call list and window when the call is answered), `src/ivr.py`, `scripts/outbound.py` (dry run by default). Tests: `test_outbound.py`.
Unverified: dialling through LiveKit, answer detection with real audio, keypad presses into a real IVR. Legal review comes first: see [COMPLIANCE](../05-operations/COMPLIANCE.md).

### Phase 8: quality and observability
`src/observability.py` (outcome codes separate from end reasons, quality tags, per-call record, aggregates with definitions, alerts, provider comparison, review sampling, cost estimates from unverified prices, rollout decision), `src/promptlint.py`, `src/tracing.py`, `scripts/` (`report.py`, `lint_prompt.py`, `latency_benchmark.py`, `loadtest.py`, `acceptance_pack.py`, `capacity.py`), `evals/redteam/`, `evals/languages/`. 
Unverified: measured latency on real calls; the load test measures this repo's code with fakes, not the model, LiveKit or carrier.

### Phase 9: compliance and security
`src/retention.py` (purge per store, export and erase one caller, keeps do-not-call and consent proof), `src/security.py`, documents: [COMPLIANCE](../05-operations/COMPLIANCE.md), [EU_HOSTING](../05-operations/EU_HOSTING.md), [SECURITY_PACK](../05-operations/SECURITY_PACK.md). Not done: an independent pen test, MFA and key expiry, encryption at rest, a secrets manager, legal review, native-speaker review.

### Phase 10 and the UI track U0 to U5: product layer
`src/portal_core.py`, `backend/portal_api.py`, `src/sso.py`, `portal/` (see [PORTAL](../04-design/PORTAL.md)): sign-in with API keys or OpenID Connect, five roles, server-side tenant isolation, audited agency view-as, draft and publish with diff, versions and rollback, prompt preview, call log with filters, detail, flags that become eval skeletons, CSV export, missed and failed calls, message inbox with reply, bookings and waitlist, overview, value, quality and weekly report with definitions, integrations and number status, onboarding checklist, retention, caller export and erase, audit viewer, usage and computed invoices, agency console, template cloning, branding by domain. Tests: `test_portal.py`, `test_portal_ui.py`, `test_sso_ingest.py`. The page was exercised in a simulated DOM (every page rendered in demo mode, English and Spanish), not in a real browser.
Not built: listen-in and takeover, recording and transcript playback, audio preview, scheduled delivery of alerts and weekly reports (functions exist, nothing runs them on a timer), payment collection, key expiry and MFA.

### Phase 11: scale and reliability
`scripts/healthcheck.py`, `scripts/capacity.py`, runbooks and plans in [RELIABILITY](../05-operations/RELIABILITY.md). Carrier failover, a second region and backups are plans, not built or drilled.

### Decisions worth knowing
- Staged rollout (`shadow`) is only allowed when `verification.required` is false, so the verification rule cannot be bypassed by sending a share of calls to a person.
- The caller's number is held in memory for the call; only a salted hash is stored. Set `CALLER_KEY_SALT` once per deployment.
- A customer can edit wording and rules in the portal but not numbers, connectors, the money tier or the tenant.
- Voice only: chat and WhatsApp (16.5, 17.23) are out of scope by decision.

## Next
Live checks, in this order: one real inbound call on one provider; the rest of Phase 2 (warm transfer, hold music, fallback swap) with a second phone; a real calendar and SMS sandbox for a first client; then outbound only after legal review. Then the gaps listed in each section above. See `notes/03-plan/BUILD_PLAN.md` and [E2E_TEST_PLAN](../06-testing/E2E_TEST_PLAN.md).

## Related
[BUILD_PLAN](BUILD_PLAN.md) (phases and exit gates) · [FEATURES](../02-product/FEATURES.md) (the catalog) · [ARCHITECTURE](../04-design/ARCHITECTURE.md) · [PROFILES](../04-design/PROFILES.md) · [RUNBOOK](../05-operations/RUNBOOK.md) · [E2E_TEST_PLAN](../06-testing/E2E_TEST_PLAN.md) · [CONVERSATION_SCENARIOS](../06-testing/CONVERSATION_SCENARIOS.md) · [REUSE_MAP](../07-research/REUSE_MAP.md) · [decisions](../04-design/decisions/0001-profiles-are-yaml-data.md) · [PLAN_INDEX](PLAN_INDEX.md)
