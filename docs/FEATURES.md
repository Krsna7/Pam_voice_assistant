# Feature catalog

Master list of every feature for the business voice assistant, built 2026-12-12 from this codebase and the eight open-source repos in `docs/OPEN_SOURCE_LANDSCAPE.md`.
Work items and priorities are in `TODO.md`; this file is the product view.

**Status:** ✅ built (seen in the code) · ◐ partial · ❌ not started
**Source:** *own* = we build it · otherwise the repo whose design to follow (AIReceptionist is AGPL: ideas only)
**Tier:** **M** must-have for launch · **S** should-have · **C** could-have / later

## 1. Call handling

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 1.1 | Inbound calls over SIP (Twilio, Telnyx) via LiveKit | ✅ | own | M |
| 1.2 | Browser test calls with dispatch token | ✅ | own | M |
| 1.3 | Several speech models behind one script (OpenAI Realtime, GPT-Live, Gemini Live, Nova) | ✅ | own | M |
| 1.4 | One agent name per provider for A/B phone numbers | ✅ | own | S |
| 1.5 | Silence check-in, then goodbye and hang up | ✅ | own | M |
| 1.6 | Maximum call length, then transfer to TSO | ✅ | own | M |
| 1.7 | Model failure at start or mid-call, then transfer to TSO | ✅ | own | M |
| 1.8 | Cold transfer by SIP REFER, after the hold message finishes | ✅ | own | M |
| 1.9 | Guard against a second transfer while one is running | ❌ | Bolna, SmartCall | M |
| 1.10 | Structured transfer results (transferred, refused, no target, carrier rejected, already running) | ◐ | AIReceptionist | M |
| 1.11 | Timeouts on every LiveKit API call | ❌ | AIReceptionist | M |
| 1.12 | Recovery from transient model errors (filler, one retry, cap) | ❌ | AIReceptionist | M |
| 1.13 | Second-model fallback before transferring | ❌ | Patter, Dograh | S |
| 1.14 | Warm transfer (hold, brief the human, bridge) | ❌ | Patter, Dograh | S |
| 1.15 | Transfer-then-resume (AI takes the caller back) | ❌ | SmartCall | C |
| 1.16 | Callback request when no human is available | ❌ | own | S |
| 1.17 | Queue and hold music while waiting | ❌ | Dograh | C |
| 1.18 | Voicemail and message taking, saved before confirming | ❌ | AIReceptionist | M |
| 1.19 | Business hours, holidays, after-hours routing | ❌ | AIReceptionist | M |
| 1.20 | Noise cancellation on phone audio | ✅ | own | M |
| 1.21 | Tunable barge-in and turn-taking for phone audio | ❌ | AgentLine, Patter, Bolna | S |
| 1.22 | Language detection and switching | ❌ | Bolna, Dograh | S |
| 1.23 | Echo cancellation and bystander-voice filtering | ❌ | SmartCall | C |

## 2. IVR and keypad

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 2.1 | Scripted menu: verify, then route to PTS, TSO or billing | ✅ | own | M |
| 2.2 | DTMF input (menu digits) | ❌ | AIReceptionist, Bolna, Vobiz | M |
| 2.3 | One router shared by keypad and speech, with the verification gate | ❌ | Vobiz (idea), own | M |
| 2.4 | Multi-digit keypad entry (account number, phone) with `#` and timeout | ❌ | Bolna, AIReceptionist | M |
| 2.5 | Debounce and in-flight guard; log every press with an outcome | ❌ | AIReceptionist | M |
| 2.6 | Multi-level menus (sub-menus, back, repeat) | ❌ | Vobiz | S |
| 2.7 | Menu defined in config instead of the prompt | ❌ | AIReceptionist | S |
| 2.8 | Send DTMF out to navigate another company's IVR | ❌ | Patter, AgentLine, Vobiz | C |
| 2.9 | IVR loop detection and silence recovery (outbound) | ❌ | Patter | C |

## 3. Identity and security

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 3.1 | Caller-ID verification before the model speaks | ✅ | own | M |
| 3.2 | NANP-only number rule shared by agent and backend | ✅ | own | M |
| 3.3 | Two spoken-number attempts, enforced in code | ✅ | own | M |
| 3.4 | No transfer until verified or attempts used | ✅ | own | M |
| 3.5 | Fail closed when call state is missing | ✅ | own | M |
| 3.6 | Backend API key with constant-time compare | ✅ | own | M |
| 3.7 | Step-up check for sensitive actions (PIN or SMS code) | ❌ | own | S |
| 3.8 | PII and card-data masking in logs and model input | ❌ | mod_earshot (idea) | S |
| 3.9 | Per-caller rate limit and spam-number blocking | ❌ | own | S |
| 3.10 | Allow-list for any model-chosen transfer number | ❌ | Patter | C |
| 3.11 | SSRF guard for tool webhooks | ❌ | Patter | C |
| 3.12 | Carrier webhook signature verification (if webhooks are added) | ❌ | Patter | C |
| 3.13 | Secrets in a manager, key rotation | ◐ | own | S |

## 4. Conversation and knowledge

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 4.1 | Fixed Row 1 to 6 script with exact wording | ✅ | own | M |
| 4.2 | Per-call result handed to the model (verified or not) | ✅ | own | M |
| 4.3 | Flow defined as data and rendered into the prompt | ❌ | Dograh, AIReceptionist | S |
| 4.4 | FAQ and knowledge-base lookup | ❌ | AIReceptionist, Dograh | S |
| 4.5 | Per-caller context loaded before the call (name, account, open cases) | ❌ | Patter, Dograh | S |
| 4.6 | Structured data capture with read-back confirmation | ❌ | AIReceptionist | S |
| 4.7 | Escalation on frustration or "I want a person" | ❌ | Dograh QA tags | S |
| 4.8 | Output guardrails (blocked terms, custom check) | ❌ | Patter | C |
| 4.9 | Appointment booking with calendar | ❌ | AIReceptionist | C |
| 4.10 | Business-specific prompt wording, tested on real calls | ◐ | own | M |

## 5. Outbound (only if the business needs it)

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 5.1 | Place a call and run the agent | ◐ (trunk script only) | Vobiz `make_call.py`, Dograh | C |
| 5.2 | Voicemail and screener detection | ❌ | Dograh, Bolna, AgentLine | C |
| 5.3 | Leave a configured voicemail message | ❌ | Dograh | C |
| 5.4 | Campaigns: lists, retries, scheduling | ❌ | Dograh | C |
| 5.5 | Concurrency limits and rate limiting | ❌ | Dograh | C |
| 5.6 | Circuit breaker on provider errors | ❌ | Dograh | C |
| 5.7 | Do-not-call list and opt-out handling | ❌ | Dograh dispositions | C |

## 6. Compliance and legal

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 6.1 | Recording consent line before the greeting | ❌ | AIReceptionist | M |
| 6.2 | AI disclosure where required | ❌ | own | M |
| 6.3 | Retention and deletion for recordings and transcripts | ❌ | AIReceptionist | M |
| 6.4 | No phone numbers in summary logs | ✅ | own | M |
| 6.5 | Audit log of data access | ❌ | own | S |
| 6.6 | Regional review (TCPA, HIPAA, GDPR as applicable) | ❌ | own (legal) | M |

## 7. Observability and quality

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 7.1 | One summary line per call (provider, verification, route, latency, tokens) | ✅ | own | M |
| 7.2 | Transcripts and recordings, stored and searchable | ❌ | AIReceptionist, Dograh | M |
| 7.3 | Call outcome code, separate from end reason | ❌ | Dograh | S |
| 7.4 | Post-call quality tags (dead air, repeated question, frustrated caller) | ❌ | Dograh | S |
| 7.5 | One summary per call, capped by a timeout | ❌ | AIReceptionist | S |
| 7.6 | Scripted-call evals across all four providers | ❌ | Patter | M |
| 7.7 | Latency benchmark with stated scope | ❌ | SmartCall | S |
| 7.8 | Load test for concurrent calls | ❌ | SmartCall | S |
| 7.9 | Dashboard: volume, transfer rate, verification rate, fallbacks | ❌ | Dograh, Patter | S |
| 7.10 | Cost per call and per provider | ◐ (usage logged) | Patter | S |
| 7.11 | Alerts on fallbacks, failed transfers, error rate | ❌ | own | M |
| 7.12 | Provider comparison report for the A/B test | ❌ | own | M |
| 7.13 | Tracing (OpenTelemetry) | ❌ | Patter | C |

## 8. Integrations

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 8.1 | Customer lookup API with CSV fallback | ✅ | own | M |
| 8.2 | Real customer database behind the API | ❌ | own | M |
| 8.3 | Case creation from the call (`POST /cases` is unused today) | ◐ | own | S |
| 8.4 | Outbound webhooks for call events, with retries | ❌ | Dograh | S |
| 8.5 | CRM and ticketing (Salesforce, Zendesk, HubSpot, ServiceNow) | ❌ | own | S |
| 8.6 | SMS and email follow-ups | ❌ | AIReceptionist | S |
| 8.7 | Calendar and payments | ❌ | AIReceptionist | C |
| 8.8 | Public API and SDK to start calls and read results | ❌ | Dograh, AgentLine | C |
| 8.9 | MCP access for AI coding tools | ❌ | Dograh, AgentLine | C |
| 8.10 | Tool circuit breaker for external calls | ❌ | Patter | S |

## 9. Telephony and infrastructure

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 9.1 | Scripted trunk and dispatch-rule setup | ✅ | own | M |
| 9.2 | Twilio and Telnyx setup guide | ✅ | own | M |
| 9.3 | Docker image and LiveKit Cloud deploy | ✅ | own | M |
| 9.4 | Offline test suite | ✅ | own | M |
| 9.5 | Autoscaling and capacity planning | ❌ | Dograh (scaling notes) | S |
| 9.6 | Health checks and runbooks | ❌ | own | M |
| 9.7 | Second carrier and carrier failover | ❌ | AgentLine | C |
| 9.8 | Second region, backups, disaster recovery | ❌ | own | C |
| 9.9 | Local LiveKit server config without a fixed IP | ◐ | own | S |

## 10. Product layer

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 10.1 | Multi-tenant: many businesses, each with numbers, prompts, hours, targets | ❌ | AIReceptionist (idea) | C* |
| 10.2 | Admin console to edit flows, hours, targets, with versions and rollback | ❌ | Dograh | C* |
| 10.3 | Test sandbox (browser call and text chat on a draft config) | ◐ (browser call only) | Dograh | S |
| 10.4 | Roles and single sign-on | ❌ | Dograh | C* |
| 10.5 | Onboarding: connect a number, import data, go live | ❌ | own | C* |
| 10.6 | Billing and usage metering | ❌ | own | C* |

\* Becomes **M** if you serve many businesses. Skip entirely if it is one.

## Counts
| Status | Features |
|---|---|
| ✅ built | 25 |
| ◐ partial | 8 |
| ❌ not started | 73 |
| **Total** | **106** |

Must-have (M) not yet built: 1.9, 1.10, 1.11, 1.12, 1.18, 1.19, 2.2 to 2.5, 6.1, 6.2, 6.3, 6.6, 7.2, 7.6, 7.11, 7.12, 8.2, 9.6, 4.10.

## Notes
- Statuses reflect the code I read on 2026-12-12; I did not run the project or its tests, so "built" means present in the code, not verified in production.
- Source repos are design references. Only MIT, BSD-2 and Apache-2.0 code may be copied (with notices). Do not copy AIReceptionist code (AGPL-3.0).
- Features 1.9 and 1.10 and 1.11 are fixes to existing behavior as much as new features.
