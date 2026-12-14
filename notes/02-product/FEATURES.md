---
tags: [plan, features]
---

# Feature catalog

Master list of every feature for the business voice assistant, built 2026-12-12 from this codebase and the eight open-source repos in `notes/07-research/OPEN_SOURCE_LANDSCAPE.md`.
Work items and priorities are in `TODO.md`; this file is the product view.

**Scope.** Today the product is a **call-routing IVR**: it verifies the caller and transfers them. Sections 1 to 10 cover that IVR and the product around it. Section 19 adds the business portal and agency console, built in parallel. Sections 11 to 16 describe what a **full voice assistant** adds: resolving requests on its own, handling a real conversation, taking safe actions, handing off with context, and staying accurate. Nothing in sections 11 to 16 exists yet except the partial items marked ◐.

**Status:** ✅ built (present in the code and passing offline tests; none has run on a live call yet; see `PROGRESS.md`) · ◐ partial, **or built and passing offline tests but not yet checked on a live call, a real provider or a real client system** (for Phases 3 to 11 and the portal this is the usual meaning: `PROGRESS.md` says which) · ❌ not started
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
| 1.9 | Guard against a second transfer while one is running | ✅ | Bolna, SmartCall | M |
| 1.10 | Structured transfer results (transferred, refused, no target, carrier rejected, already running) | ✅ | AIReceptionist | M |
| 1.11 | Timeouts on every LiveKit API call | ✅ | AIReceptionist | M |
| 1.12 | Recovery from transient model errors (filler, one retry, cap) | ✅ | AIReceptionist | M |
| 1.13 | Second-model fallback before transferring | ◐ | LiveKit fallback adapter, Patter, Dograh | S |
| 1.14 | Warm transfer (hold, brief the human, bridge) | ❌ | LiveKit WarmTransferTask, Patter, Dograh | S |
| 1.15 | Transfer-then-resume (AI takes the caller back) | ❌ | SmartCall | C |
| 1.16 | Callback request when no human is available | ◐ | own | S |
| 1.17 | Queue and hold music while waiting | ❌ | Dograh | C |
| 1.18 | Voicemail and message taking, saved before confirming | ◐ | AIReceptionist | M |
| 1.19 | Business hours, holidays, after-hours routing | ✅ | AIReceptionist | M |
| 1.20 | Noise cancellation on phone audio (today the general model; see 1.24) | ✅ | own, LiveKit noise-cancellation plugin | M |
| 1.24 | Selectable noise-cancellation model per call (the telephony model for phone callers, off, or a general one) and a startup check that it works on the server in use (self-hosted or LiveKit Cloud) | ◐ | own, LiveKit noise-cancellation plugin | S |
| 1.25 | Per-profile turn sensitivity for each speech model (OpenAI eagerness, Gemini activity detection, Nova turn detection) | ◐ | own, LiveKit realtime plugins | S |
| 1.21 | Tunable barge-in and turn-taking for phone audio | ❌ | LiveKit interruption detector, SmartCall, AgentLine, Patter, Bolna | S |
| 1.22 | Language detection and switching | ◐ | Bolna, Dograh | S |
| 1.23 | Echo cancellation and bystander-voice filtering | ❌ | SmartCall | C |

## 2. IVR and keypad

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 2.1 | Scripted menu: verify, then route to PTS, TSO or billing | ✅ | own | M |
| 2.2 | DTMF input (menu digits) | ✅ | AIReceptionist, Bolna, Vobiz | M |
| 2.3 | One router shared by keypad and speech, with the verification gate | ✅ | Vobiz (idea), own | M |
| 2.4 | Multi-digit keypad entry (account number, phone) with `#` and timeout | ✅ | own (the framework's `GetDtmfTask` needs the model and is beta), Bolna | M |
| 2.5 | Debounce and in-flight guard; log every press with an outcome | ✅ | AIReceptionist | M |
| 2.6 | Multi-level menus (sub-menus, back, repeat) | ✅ | LiveKit example, Vobiz | S |
| 2.7 | Menu defined in config instead of the prompt | ✅ | AIReceptionist | S |
| 2.8 | Send DTMF out to navigate another company's IVR | ◐ | Patter, AgentLine, Vobiz | C |
| 2.9 | IVR loop detection and silence recovery (outbound) | ◐ | Patter | C |

## 3. Identity and security

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 3.1 | Caller-ID verification before the model speaks | ✅ | own | M |
| 3.2 | Phone numbers compared in E.164 (any country) by agent and backend, with `DEFAULT_COUNTRY_CODE` | ✅ | own | M |
| 3.3 | Two spoken-number attempts, enforced in code | ✅ | own | M |
| 3.4 | No transfer until verified or attempts used | ✅ | own | M |
| 3.5 | Fail closed when call state is missing | ✅ | own | M |
| 3.6 | Backend API key with constant-time compare | ✅ | own | M |
| 3.7 | Step-up check for sensitive actions (PIN or SMS code) | ◐ | own | S |
| 3.8 | PII and card-data masking in logs and model input | ◐ | mod_earshot (idea) | S |
| 3.9 | Per-caller rate limit and spam-number blocking | ◐ | own | S |
| 3.10 | Allow-list for any model-chosen transfer number | ✅ | Patter | C |
| 3.11 | SSRF guard for tool webhooks | ◐ | Patter | C |
| 3.12 | Carrier webhook signature verification (if webhooks are added) | ◐ | Patter | C |
| 3.13 | Secrets in a manager, key rotation | ◐ | own | S |
| 3.14 | Per-country phone-number validation (a phone-number library) when non-US markets start | ❌ | own | C |
| 3.15 | Encrypted storage of a client's calendar and CRM tokens, with a signed OAuth state and refresh | ◐ | Hiberius (MIT) | M |

## 4. Conversation and knowledge

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 4.1 | Fixed Row 1 to 6 script with exact wording | ✅ | own | M |
| 4.2 | Per-call result handed to the model (verified or not) | ✅ | own | M |
| 4.3 | Flow defined as data and rendered into the prompt | ✅ | Dograh, AIReceptionist | S |
| 4.4 | FAQ and knowledge-base lookup | ◐ | AIReceptionist, Dograh | S |
| 4.5 | Per-caller context loaded before the call (name, account, open cases) | ◐ | Patter, Dograh | S |
| 4.6 | Structured data capture with read-back confirmation | ◐ | AIReceptionist | S |
| 4.7 | Escalation on frustration or "I want a person" | ◐ | Dograh QA tags | S |
| 4.8 | Output guardrails (blocked terms, custom check) | ◐ | Patter | C |
| 4.9 | Appointment booking with calendar | ◐ | AIReceptionist | C |
| 4.10 | Business-specific prompt wording, tested on real calls | ◐ | own | M |

## 5. Outbound (only if the business needs it)

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 5.1 | Place a call and run the agent | ◐ (trunk script only) | Vobiz `make_call.py`, Dograh | C |
| 5.2 | Voicemail and screener detection | ◐ | LiveKit answering-machine detection, Dograh (test corpus) | C |
| 5.3 | Leave a configured voicemail message | ◐ | Dograh | C |
| 5.4 | Campaigns: lists, retries, scheduling | ◐ | Dograh | C |
| 5.5 | Concurrency limits and rate limiting | ◐ | Dograh | C |
| 5.6 | Circuit breaker on provider errors | ◐ | Dograh | C |
| 5.7 | Do-not-call list and opt-out handling | ◐ | Dograh dispositions | C |

## 6. Compliance and legal

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 6.1 | Recording consent line before the greeting | ✅ | AIReceptionist | M |
| 6.2 | AI disclosure where required | ✅ | own | M |
| 6.3 | Retention and deletion for recordings and transcripts | ◐ | AIReceptionist | M |
| 6.4 | No phone numbers in summary logs | ✅ | own | M |
| 6.5 | Audit log of data access | ◐ | own | S |
| 6.6 | Regional review (TCPA, HIPAA, GDPR as applicable) | ◐ | own (legal) | M |

## 7. Observability and quality

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 7.1 | One summary line per call (provider, verification, route, latency, tokens) | ✅ | own | M |
| 7.2 | Transcripts and recordings, stored and searchable | ❌ | AIReceptionist, Dograh | M |
| 7.3 | Call outcome code, separate from end reason | ◐ | Dograh | S |
| 7.4 | Post-call quality tags (dead air, repeated question, frustrated caller) | ◐ | Dograh | S |
| 7.5 | One summary per call, capped by a timeout | ❌ | AIReceptionist | S |
| 7.6 | Scripted-call evals across all four providers | ◐ | LiveKit evals and simulation, own offline runner, Patter | M |
| 7.7 | Latency benchmark with stated scope | ◐ | SmartCall | S |
| 7.8 | Load test for concurrent calls | ◐ | SmartCall | S |
| 7.9 | Dashboard: volume, transfer rate, verification rate, fallbacks | ◐ | Dograh, Patter | S |
| 7.10 | Cost per call and per provider | ◐ (usage logged) | Patter | S |
| 7.11 | Alerts on fallbacks, failed transfers, error rate | ◐ | own | M |
| 7.12 | Provider comparison report for the A/B test | ◐ | own | M |
| 7.13 | Tracing (OpenTelemetry) | ◐ | Patter | C |

## 8. Integrations

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 8.1 | Customer lookup API with CSV fallback | ✅ | own | M |
| 8.2 | Real customer database behind the API | ❌ | own | M |
| 8.3 | Case creation from the call (`POST /cases` is unused today) | ◐ | own | S |
| 8.4 | Outbound webhooks for call events, with retries | ◐ | Dograh | S |
| 8.5 | CRM and ticketing (Salesforce, Zendesk, HubSpot, ServiceNow) | ◐ | own | S |
| 8.6 | SMS and email follow-ups | ◐ | AIReceptionist | S |
| 8.7 | Calendar and payments | ◐ | Hiberius (MIT), AIReceptionist (idea) | C |
| 8.8 | Public API and SDK to start calls and read results | ❌ | Dograh, AgentLine | C |
| 8.9 | MCP access for AI coding tools | ❌ | Dograh, AgentLine | C |
| 8.10 | Tool circuit breaker for external calls | ◐ | Patter | S |

## 9. Telephony and infrastructure

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 9.1 | Scripted trunk and dispatch-rule setup | ✅ | own | M |
| 9.2 | Twilio and Telnyx setup guide | ✅ | own | M |
| 9.3 | Docker image and LiveKit Cloud deploy | ✅ | own | M |
| 9.4 | Offline test suite | ✅ | own | M |
| 9.5 | Autoscaling and capacity planning | ◐ | Dograh (scaling notes) | S |
| 9.6 | Health checks and runbooks | ◐ | own | M |
| 9.7 | Second carrier and carrier failover | ◐ | AgentLine | C |
| 9.8 | Second region, backups, disaster recovery | ◐ | own | C |
| 9.9 | Local LiveKit server config without a fixed IP | ◐ | own | S |

## 10. Product layer

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 10.1 | Multi-tenant: many businesses, each with numbers, prompts, hours, targets | ◐ | AIReceptionist (idea) | C* |
| 10.2 | Admin console to edit flows, hours, targets, with versions and rollback | ◐ | Dograh | C* |
| 10.3 | Test sandbox (browser call and text chat on a draft config) | ◐ (browser call only) | Dograh | S |
| 10.4 | Roles and single sign-on | ◐ | Dograh | C* |
| 10.5 | Onboarding: connect a number, import data, go live | ◐ | own | C* |
| 10.6 | Billing and usage metering | ◐ | own | C* |

\* Becomes **M** if you serve many businesses. Skip entirely if it is one.

## 11. Self-service resolution (the assistant finishes the request itself)

Today the agent only routes. These are the tasks it would complete without a human. The examples are for a telecom / ISP business; keep only the ones your business needs. Each needs a backend tool and a verified caller.

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 11.1 | Outage and service-status check by account or address | ◐ | own | M |
| 11.2 | Guided troubleshooting (restart router, check lights, test again) with step tracking | ◐ | Dograh workflows, Bolna graph agent | M |
| 11.3 | Billing questions: balance, due date, last payment, bill explanation | ◐ | own | M |
| 11.4 | Take a payment by phone (card or saved method) | ❌ | mod_earshot (masking idea), own | S |
| 11.5 | Send a payment or confirmation link by SMS | ◐ | own | S |
| 11.6 | Technician appointment: book, reschedule, cancel | ◐ | AIReceptionist booking | M |
| 11.7 | Order, ticket and case status lookup | ◐ | own | M |
| 11.8 | Open a support ticket with captured details | ◐ (`POST /cases` unused) | AIReceptionist intakes | M |
| 11.9 | Plan and package information, simple upgrades or add-ons | ◐ | own | S |
| 11.10 | The $10 tech-support offer: explain, consent, enroll (Row 5 today only routes) | ◐ | own | S |
| 11.11 | Service activation, move or address change | ❌ | own | C |
| 11.12 | Cancellation and retention flow, with human handoff for save offers | ◐ | own | C |
| 11.13 | Account changes with confirmation (contact details, preferences) | ◐ | own | S |
| 11.14 | Answers from a knowledge base with cited source | ◐ | AIReceptionist, Dograh, Bolna | M |
| 11.15 | Containment tracking: which intents the assistant resolved vs handed off | ◐ | Dograh dispositions | M |

## 12. Dialog intelligence

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 12.1 | Intent detection with confidence, and a "not sure" path | ❌ | Dograh, Bolna | M |
| 12.2 | Several requests in one call (finish one, then the next) | ◐ | own | S |
| 12.3 | Slot filling: ask only for what is missing | ◐ | Bolna extraction agent, Dograh variable extraction | M |
| 12.4 | Capture and read back: numbers, dates, addresses, emails, spelled names | ◐ | AIReceptionist | M |
| 12.5 | Handling corrections ("no, I said...") and repeats ("say that again", "slower") | ◐ | own | M |
| 12.6 | Clarifying questions and disambiguation | ◐ | own | S |
| 12.7 | Memory within the call (what was already asked and answered) | ◐ (model context only) | Bolna history sync | M |
| 12.8 | Caller memory across calls (last issue, open cases, preferences) | ◐ | Patter dynamic variables, Dograh pre-call fetch | S |
| 12.9 | Proactive context: "I see an outage in your area" before the caller asks | ❌ | Dograh pre-call data fetch | S |
| 12.10 | Sentiment and frustration detection with escalation | ◐ | Dograh QA tags | S |
| 12.11 | Natural turn-taking, interruptions, back-channels | ◐ (model defaults) | AgentLine, Patter | S |
| 12.12 | Voice and persona choice, consistent tone, short spoken answers | ◐ | own | S |
| 12.13 | Accessibility: slower speech, simpler wording, longer silence tolerance | ◐ | own | S |
| 12.14 | Multiple languages in one call | ◐ | Bolna | S |

## 13. Actions and authorization

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 13.1 | Tool permission tiers: read-only, write, money-moving | ◐ | own | M |
| 13.2 | Verification level required per tool (caller ID, PIN, SMS code) | ◐ (one level today) | own | M |
| 13.3 | Confirmation before every write ("shall I book Tuesday 2 pm?") | ◐ | AIReceptionist | M |
| 13.4 | Idempotent actions so a repeat tool call does not double-book or double-charge | ◐ | Bolna (duplicate-transfer fix) | M |
| 13.5 | Tool timeouts, retries and circuit breaker | ◐ | Patter | M |
| 13.6 | Audit trail of every action with caller, tool, result | ◐ | own | M |
| 13.7 | Undo or cancel within the call | ◐ | own | S |
| 13.8 | Per-caller action limits (e.g. payments per day) | ◐ | own | S |
| 13.9 | Data minimization: the model sees only the fields it needs | ◐ | own | S |

## 14. Handoff to humans with context

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 14.1 | Reason code and short summary passed to the human agent | ◐ | Dograh transfer intro, Patter warm transfer | M |
| 14.2 | Screen pop: caller, verified status, what was already tried | ◐ | own | S |
| 14.3 | Transcript attached to the ticket or case | ◐ | AIReceptionist | S |
| 14.4 | Escalation rules: failed twice, frustrated, asked for a person, sensitive topic | ✅ | own | M |
| 14.5 | Caller is not asked to repeat information after transfer | ◐ | own | M |
| 14.6 | Human can hand the call back to the assistant | ❌ | SmartCall resume | C |

## 15. Trust, safety and answer quality

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 15.1 | Answers grounded in tools and the knowledge base; "I don't know" leads to a human | ◐ | own | M |
| 15.2 | Output guardrails (no promises, no legal or medical advice, no competitor talk) | ◐ | Patter, Dograh spoken-text guard | S |
| 15.3 | Prompt-injection defence for spoken and tool-returned text | ◐ | Patter (SSRF and allow-list ideas), own | M |
| 15.4 | Policy checks on offers and prices from a single source of truth | ◐ | own | M |
| 15.5 | Red-team test set (confused, angry, adversarial callers) | ◐ | Patter evals | S |
| 15.6 | Regression evals for every intent and tool on all four providers | ◐ | Patter evals | M |
| 15.7 | Human review sampling of recorded calls | ◐ | Dograh QA | S |

## 16. Proactive and multichannel

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 16.1 | Outbound notifications: outage, appointment reminder, payment due | ◐ | Dograh campaigns | C |
| 16.2 | Callback the caller after an outage is resolved | ◐ | own | C |
| 16.3 | SMS follow-up with summary and links | ◐ | AIReceptionist | S |
| 16.4 | Email summary of the call | ◐ | AIReceptionist | C |
| 16.5 | Chat or web widget using the same flows | ❌ | Dograh embed | C |
| 16.6 | Post-call satisfaction survey | ◐ | own | C |

## 17. Added from market research (see `BUSINESS_NEEDS.md`)

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 17.1 | After-hours mode: answer, book or take a message when the business is closed | ◐ | VoiceFleet, 3CX posting | M |
| 17.2 | Booking writeback: availability, book, move, cancel, with confirmation and clean structured data | ◐ | Hiberius (MIT), LiveKit Calendar protocol, UK dental posting, AI Weekly | M |
| 17.3 | Overflow handling when staff are busy | ◐ | 3CX posting | S |
| 17.4 | Fallback routing during an AI or platform outage (call forwarding to a human number) | ◐ (model failure transfers to TSO; platform outage not covered) | 3CX posting | M |
| 17.5 | Identify as an automated assistant at the start of the call | ✅ | 3CX, Dutch posting | M |
| 17.6 | Intent routing without numbered menus, with named-staff requests | ◐ (fixed Row 3 routing) | 3CX posting | S |
| 17.7 | Greeting audio cached and short; barge-in off for the first seconds | ◐ | Dograh data | M |
| 17.8 | Latency budget with monitoring (alert above about 1.8 s) | ◐ | Loquent, VoiceFleet | M |
| 17.9 | Filler line or pre-recorded clip while a slow tool runs | ◐ | LiveKit `RunContext.with_filler` | S |
| 17.10 | Custom speech vocabulary for the business (names, products, terms) and a "transcripts may contain errors" prompt rule | ◐ | Dograh data | S |
| 17.11 | Graduated silence handling (filler, "still there?", offer a choice, then close) | ◐ (one reprompt then hang up) | Dograh data | S |
| 17.12 | Wording audit: no reflexive "anything else?", no menu-style capability lists | ✅ | Loquent | S |
| 17.13 | Escalate after two confused exchanges; angry callers go to a human | ✅ | Loquent, forum summaries | M |
| 17.14 | Spam and robocall filtering | ◐ | VoiceFleet | S |
| 17.15 | Shadow mode and staged rollout (percentage of calls, or hours of the day) | ◐ | forum summaries, Dograh | S |
| 17.16 | Acceptance test pack a buyer can run (scripted calls, routing accuracy, latency, outage drill) | ◐ | 3CX posting | M |
| 17.17 | Customer-owned provider accounts and keys (no vendor-held subscriptions) | ◐ | 3CX posting | S |
| 17.18 | Cost per minute reporting and a monthly estimate at 1k, 5k and 10k minutes | ◐ | 3CX posting | S |
| 17.19 | Managers can update instructions, hours and routing without a developer | ◐ | 3CX posting | M |
| 17.20 | Call summaries and sentiment visible to managers | ◐ | 3CX posting | S |
| 17.21 | Speed-to-lead: call a new lead within about 60 seconds and book | ◐ | Dutch posting | C |
| 17.22 | Reminders, no-show follow-up and database reactivation | ◐ | Dutch posting | C |
| 17.23 | Text and WhatsApp assistant sharing the same flows | ❌ | clinic postings | C |
| 17.24 | EU data hosting option and a sub-processor agreement template | ◐ | Dutch posting | C |
| 17.25 | Vertical templates (dental, home services, insurance) that deploy per client in hours | ◐ | UK dental, Dutch, VoiceFleet | S |
| 17.26 | Security assessment pack (pen-test report, data-flow diagram, access controls) | ◐ | pen-test posting | S |
| 17.27 | Native-speaker test calls and a regression set per language | ◐ | tester posting | C |
| 17.28 | Business-system integrations library (booking, CRM, ticketing) with per-vendor connectors | ◐ | VoiceFleet, postings | M |
| 17.29 | Load tools on demand for packs with many tools (never the only route to a gated tool) | ◐ | LiveKit ToolSearchToolset | C |

## 18. Cross-industry capabilities (see `INDUSTRY_CATALOG.md`)

Reusable building blocks that industry packs combine. Tier is set by how many of the 26 industries use the capability.

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 18.1 | Book with a specific provider, technician, room or resource | ◐ | industry packs | M |
| 18.2 | Multi-location: per-location hours, numbers and routing | ✅ | industry packs | M |
| 18.3 | Service catalog: durations, prices, prerequisites, who can perform | ✅ | industry packs | M |
| 18.4 | New vs existing customer branching | ◐ | industry packs | M |
| 18.5 | Waitlist and cancellation backfill | ◐ | industry packs | M |
| 18.6 | Recurring appointments and series | ◐ | industry packs | C |
| 18.7 | Emergency and urgent triage with immediate escalation | ◐ | industry packs | M |
| 18.8 | Emergency-services redirect script, region-aware | ◐ | industry packs | S |
| 18.9 | Structured intake with validation and conditional questions | ◐ | industry packs | M |
| 18.10 | Lead qualification and scoring, routed to the right person | ◐ | industry packs | M |
| 18.11 | Quote or estimate request with callback scheduling | ◐ | industry packs | S |
| 18.12 | Dispatch: on-call paging and job creation in field-service software | ❌ | industry packs | S |
| 18.13 | Order status lookup (read-only, verified) | ◐ | industry packs | C |
| 18.14 | Returns, refunds and exchanges initiation | ◐ | industry packs | C |
| 18.15 | Secure payment: masked capture or pay-by-link notification | ◐ | industry packs | C |
| 18.16 | Verification variants: date of birth, last 4, PIN, one-time code | ◐ | industry packs | M |
| 18.17 | Consent capture logged with timestamp (treatment, marketing, recording) | ◐ | industry packs | M |
| 18.18 | Caller acting on behalf of someone else (authorized-person rules) | ◐ | industry packs | S |
| 18.19 | Refill and renewal requests captured without advice | ◐ | industry packs | C |
| 18.20 | Insurance and plan-acceptance questions, with coverage details captured | ◐ | industry packs | C |
| 18.21 | Claim or incident first-notice intake | ◐ | industry packs | C |
| 18.22 | Policy and account service requests (certificates, address changes) | ◐ | industry packs | C |
| 18.23 | Matter intake with conflict-check data | ◐ | industry packs | C |
| 18.24 | Reservation with party size, special requests and dietary notes | ◐ | industry packs | C |
| 18.25 | Takeout or delivery order with menu modifiers | ❌ | industry packs | C |
| 18.26 | Property inquiry and showing scheduling | ◐ | industry packs | C |
| 18.27 | Maintenance request intake with priority rules | ◐ | industry packs | C |
| 18.28 | Vehicle service scheduling with plate or VIN lookup | ◐ | industry packs | C |
| 18.29 | Caller history recognition (welcome back, last visit) | ◐ | industry packs | M |
| 18.30 | Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers | ◐ | industry packs | M |
| 18.31 | VIP and priority-caller routing | ◐ | industry packs | S |
| 18.32 | Closure, holiday and emergency-banner announcements | ✅ | industry packs | S |
| 18.33 | Post-call survey by voice | ◐ | industry packs | C |
| 18.34 | Class, event and tour registration | ◐ | industry packs | S |
| 18.35 | Membership and subscription changes | ◐ | industry packs | S |
| 18.36 | Outage and incident announcements | ◐ | industry packs | S |
| 18.37 | Arrival-window notifications (outbound) | ❌ | industry packs | S |
| 18.38 | Pronunciation and glossary dictionary per business | ✅ | industry packs | M |
| 18.39 | Presence-aware transfer (only to staff who are available) | ❌ | industry packs | S |
| 18.40 | Voicemail transcription and routing | ❌ | industry packs | C |
| 18.41 | Recording pause during sensitive capture | ❌ | industry packs | S |
| 18.42 | Opt-out and do-not-call capture | ◐ | industry packs | C |
| 18.43 | Branching troubleshooting scripts for any product | ◐ | industry packs | C |
| 18.44 | Per-business knowledge ingestion (documents, website) into FAQs | ◐ | industry packs | M |
| 18.45 | Consent-based offer and upsell flows | ◐ | industry packs | M |
| 18.46 | Appointment-prep instructions read out after booking | ◐ | industry packs | S |
| 18.47 | Send a form or link after the call (notification only) | ◐ | industry packs | S |
| 18.48 | After-hours on-call escalation for true emergencies only | ◐ | industry packs | C |

## 19. Business portal and agency console (built in parallel with the backend)

The screens a business owner, their staff and your agency use. They are the user-facing side of the capabilities above: 7.9 (dashboard), 7.2 and 7.5 (transcripts, summaries), 10.2 (admin and versions), 10.3 (sandbox), 10.4 to 10.6 (roles, onboarding, metering), 17.19 and 17.20 (manager control and summaries). Those rows stay as the backend capability; rows here are the screens over them. The UI is built alongside the backend in its own track (see `BUILD_PLAN.md`, UI track), starting with a read-only call and message viewer.

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 19.1 | Portal shell: sign-in, tenant isolation, responsive web app | ◐ | own | M |
| 19.2 | Roles: owner, manager, staff, read-only; agency admin across tenants | ◐ | own | M |
| 19.3 | Agency console: all clients with health, usage, alerts and recent failures | ◐ | own | M |
| 19.4 | Agency staff can open a client's portal view, with every access audited | ◐ | own | S |
| 19.5 | Call log: filter by date, outcome, location, caller and handoff status | ◐ | own | M |
| 19.6 | Call detail: transcript, recording player, summary, outcome, actions taken, timeline | ❌ | own | M |
| 19.7 | Live calls view, with optional listen-in and takeover | ◐ | own | C |
| 19.8 | Search across transcripts and summaries | ◐ | own | S |
| 19.9 | Flag a call as wrong or good, with a note that feeds eval cases | ◐ | own | S |
| 19.10 | Export calls, messages and bookings (CSV) | ◐ | own | S |
| 19.11 | Message and callback inbox: status, assignee, mark done, reply by SMS or email | ◐ | own | M |
| 19.12 | Alerts for urgent calls and messages by email, SMS or push, with per-user preferences | ◐ | own | M |
| 19.13 | Missed, failed and handed-off calls view with reasons | ◐ | own | M |
| 19.14 | Bookings made by the assistant: view, edit, cancel, reschedule | ◐ | own | S |
| 19.15 | Waitlist view and manual backfill | ◐ | own | C |
| 19.16 | Hours, holidays and closure banners editor | ◐ | own | M |
| 19.17 | Greeting, voice, persona and wording editor with audio preview | ◐ | own | S |
| 19.18 | Services, prices, durations and prerequisites editor | ◐ | own | M |
| 19.19 | Knowledge base and FAQ editor, with review of auto-ingested content before it goes live | ◐ | own | M |
| 19.20 | Routing, escalation rules and transfer-target editor | ◐ | own | M |
| 19.21 | Locations management with per-location settings | ◐ | own | S |
| 19.22 | Draft and publish with change diff, version history and rollback | ◐ | own | M |
| 19.23 | Overview dashboard: calls answered, after-hours calls, bookings, handoffs, minutes | ◐ | own | M |
| 19.24 | Value view: estimated revenue captured and cost per call or per booking | ◐ | own | S |
| 19.25 | Scheduled email report (weekly or monthly) and trends | ◐ | own | S |
| 19.26 | Quality view: tags, sentiment, review queue and sampled calls | ◐ | own | S |
| 19.27 | Integrations page: connect Google Calendar, CRM and ticketing, with connection health | ◐ | own | M |
| 19.28 | Phone numbers and routing setup status, with test-call button | ◐ | own | S |
| 19.29 | Billing: plan, usage, invoices | ◐ | own | C |
| 19.30 | Data controls: retention settings, export, delete a caller's data | ◐ | own | M |
| 19.31 | Audit log viewer: who changed what and when | ◐ | own | S |
| 19.32 | Template library: clone a profile for a new client | ◐ | own | M |
| 19.33 | Cross-client eval and alert overview for the agency | ◐ | own | S |
| 19.34 | White-label branding and custom domain | ◐ | own | C |
| 19.35 | Accessible, mobile-friendly UI; translated UI for non-English markets | ◐ | own | S |

## 20. Conversation craft (see `CONVERSATION_SCENARIOS.md`)

What makes calls feel like real conversation: opening, turn-taking, repair, speech style, safety language and closing. Added after a review of real-world call scenarios and Dograh's conversation design. Phases are in `BUILD_PLAN.md`.

| # | Feature | Status | Source | Tier |
|---|---|---|---|---|
| 20.1 | Protected opening: caller speech during the greeting is kept and answered, and a short "hello?" does not cancel or garble the greeting | ◐ | own, Dograh (idea) | M |
| 20.2 | Hold and wait handling: "hold on", "one sec", "let me find it" pause the silence timers; the agent waits patiently, then resumes where it was | ✅ | own, Dograh (idea) | M |
| 20.3 | Back-channel versus real interruption: "uh-huh", "yeah", "okay" do not stop the agent; a real interruption does | ◐ | own, Dograh (idea) | S |
| 20.4 | Dead-air and connection-check recovery: "hello? are you there?" gets an immediate answer; long gaps are detected and repaired | ◐ | own, Dograh (idea) | M |
| 20.5 | Abrupt goodbye and call-end detection: "that's all", "bye" mid-sentence, goodbye loops; the agent stops talking once the caller has said goodbye | ✅ | own, Dograh (idea) | M |
| 20.6 | Wrong-number and wrong-business detection: the caller dialed the wrong place; say so kindly and end or redirect | ◐ | own, Dograh (idea) | S |
| 20.7 | Conversation style policy: contractions, short turns, one question per turn, every turn ends with a question or clear cue, no repeated stock phrases, no reflexive "anything else?"; measured in evals | ◐ | own, Dograh (idea) | M |
| 20.8 | Recording and AI objection handling: "don't record me", "I won't talk to a robot" are honored (continue without recording, or hand off) | ◐ | own, Dograh (idea) | M |
| 20.9 | Repair ladder when the agent does not understand: ask again, rephrase, ask to spell or use the keypad, then offer a person; never the same question three times | ◐ | own, Dograh (idea) | M |
| 20.10 | Spoken style for numbers, dates, times and addresses: digits grouped naturally, dates said as people say them, only critical values read back, keypad offered for long IDs | ◐ | own, Dograh (idea) | M |
| 20.11 | Relative date and time resolution in code ("next Friday", "a week from Tuesday", "tomorrow morning") with timezones, and the resolved day read back | ◐ | own, Dograh (idea) | M |
| 20.12 | Spoken option presentation: two or three options at a time, ask which, never read a long list | ◐ | own, Dograh (idea) | S |
| 20.13 | Digression stack: answer a side question or detour, then return to the step the caller left | ◐ | own, Dograh (idea) | M |
| 20.14 | Multiple speakers on the line (interpreter, family member, bystander): identify who is the caller and who is only helping | ◐ | own, Dograh (idea) | S |
| 20.15 | Venting and long-story handling: let the caller finish, summarize the ask back, then act | ◐ | own, Dograh (idea) | S |
| 20.16 | Tone adaptation by caller state (rushed, anxious, confused, angry): pace, length and wording change | ◐ | own, Dograh (idea) | S |
| 20.17 | Crisis and safety-of-life phrases (self-harm, violence, abuse, child safety, medical emergency) with a scripted response and immediate human or emergency handoff | ◐ | own, Dograh (idea) | M |
| 20.18 | Probing the AI and small talk: "are you a robot?", jokes, tests, "how's your day"; honest, brief, back to the task | ◐ | own, Dograh (idea) | S |
| 20.19 | Exception, negotiation and complaint-trigger requests ("make an exception", "I'll sue", "I'll report you"): no authority, take the request, escalate | ◐ | own, Dograh (idea) | S |
| 20.20 | Closing recap: what was done, what happens next, how to reach the business; offer a text or email confirmation | ◐ | own, Dograh (idea) | S |
| 20.21 | Privacy check before sensitive details on speaker or in public ("is it OK to talk about this now?") | ◐ | own, Dograh (idea) | S |
| 20.22 | Repeat-contact and return-call recognition: "I already called about this", or a caller returning our missed call or voicemail | ◐ | own, Dograh (idea) | S |
| 20.23 | Prompt quality lint: instruction collisions, a success-criteria section, one tool one job, overuse of fixed scripts | ✅ | own, Dograh (idea) | S |
| 20.24 | Conversation metrics: talk ratio, interruptions, repeated questions, silence gaps, "can you hear me" count, turn length | ◐ | own, Dograh (idea) | S |
| 20.25 | Hybrid pre-recorded key lines (greeting, disclosure, closings) with a cloned voice for the rest | ❌ | own, Dograh (idea) | C |
| 20.26 | Model-initiated end of call in any language, behind code guards (no end during a transfer or hold) | ◐ | LiveKit EndCallTool | S |

## Counts
| Status | Features |
|---|---|
| ✅ built | 48 |
| ◐ partial | 36 |
| ❌ not started | 221 |
| **Total** | **305** |

Must-have (M) not yet built: filter the tables above for Tier = M and Status = ❌ or ◐. Sections 11 to 15 add the most must-haves.

## Notes
- Statuses were first set from the code read on 2026-12-12 and updated on 2026-12-13 for Phases 0 and 1 from `PROGRESS.md`. "Built" means present in the code and passing offline tests, not verified on a live call.
- Source cells name the better implementation found in the second research pass (`BETTER_IMPLEMENTATIONS.md`) where one exists.
- This file is hand-maintained. `BUILD_PLAN.md` is generated from it by `tools/plan.py` (see `tools/README.md`).
- Source repos are design references. Only MIT, BSD-2 and Apache-2.0 code may be copied (with notices). Do not copy AIReceptionist code (AGPL-3.0).
- Features 1.9 and 1.10 and 1.11 are fixes to existing behavior as much as new features.

## Related
[BUILD_PLAN](../03-plan/BUILD_PLAN.md) (when each feature is built) · [PROGRESS](../03-plan/PROGRESS.md) (what is built) · [INDUSTRY_CATALOG](INDUSTRY_CATALOG.md) · [BUSINESS_NEEDS](../01-business/BUSINESS_NEEDS.md) · [REUSE_MAP](../07-research/REUSE_MAP.md) · [CONVERSATION_SCENARIOS](../06-testing/CONVERSATION_SCENARIOS.md) · [PRODUCT_INDEX](PRODUCT_INDEX.md)
