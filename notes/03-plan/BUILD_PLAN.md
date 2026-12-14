---
tags: [plan]
---

# Build plan: all features, ordered by dependency

Written for the product owner and whoever builds this. It orders the work in `FEATURES.md` (305 features) so that each phase stands on the one before it. The user interface is a **parallel track** (phases U0 to U5) built alongside the backend phases, not after them. There are **no dates**: a phase is finished when its exit gate is met, not when time passes. For each feature, `REUSE_MAP.md` says which open-source repo already has something to borrow, and which file. How real calls go, and whether the plan supports them, is in `CONVERSATION_SCENARIOS.md`. Industry detail is in `INDUSTRY_CATALOG.md`; the older `TODO.md` roadmap is superseded by this ordering for features.

Everything here is a proposed design. Nothing has been built or load-tested, and effort sizes are deliberately left out.

## 1. Principles

- **Build once, configure per client.** A capability is code. An industry is a profile, a capability set, connectors and an eval set. Client-specific code is a last resort.
- **One path for every action.** Anything that writes, books, pays or discloses data goes through the action layer (phase 4). No feature calls an external system directly from the prompt or a tool.
- **Code decides, the model speaks.** Hours, verification, limits, permissions and transfer targets are enforced in code. The model only chooses wording and when to call a tool.
- **Done means proven.** A feature is done when it has eval cases that pass on every supported provider, is configurable per profile, logs an outcome, and has a documented failure behavior (what the caller hears when it breaks).
- **Fail toward a human.** Any unrecoverable error ends in a handoff or a saved message, never silence.
- **Licensing.** Reuse code only from MIT, BSD and Apache repos. AIReceptionist is AGPL-3.0: take ideas, never code.
- **UI in parallel.** Every backend capability that has a manager-facing setting ships with its portal control, or is marked file-config only. The UI works against a versioned API and fixture data so neither side blocks the other.
- **Status ✅ features stay.** The 25 built features are kept under regression tests and are not re-planned here.

## 2. Target architecture

```mermaid
flowchart TB
  C[Carrier: Twilio / Telnyx] --> L[LiveKit SIP + agent worker]
  L --> R[Call runtime: session, CallController, router]
  R --> PR[Profile loader by dialed number]
  PR --> CE[Conversation engine: intents, slots, knowledge, guardrails]
  CE --> AL[Action layer: tiers, verification, confirm, idempotency, audit]
  AL --> CN[Connectors: calendar, CRM, ticketing, SMS, payments]
  R --> H[Handoff: transfer, message, callback]
  R --> O[Observability: transcripts, outcomes, cost, alerts]
  CE --> O
  AL --> O
  PR --> ADM[Admin and sandbox]
  O --> EV[Eval harness]
```

## 3. Phase dependencies

```mermaid
flowchart LR
  P0[0 Stabilise + harness] --> P1[1 Profile + lifecycle]
  P1 --> P2[2 Keypad, routing, handoff]
  P1 --> P3[3 Conversation + knowledge]
  P2 --> P3
  P3 --> P4[4 Action layer + framework]
  P4 --> P5[5 Booking]
  P5 --> P6[6 Industry packs]
  P4 --> P6
  P5 --> P7[7 Outbound]
  P0 -.-> P8[8 Quality + observability]
  P8 -.-> P6
  P3 -.-> P9[9 Compliance + security]
  P9 -.-> P7
  P1 --> P10[10 Product layer]
  P8 --> P10
  P8 --> P11[11 Scale + reliability]
  P0 -.-> U0[U0 Portal foundation]
  U0 --> U1[U1 Call visibility]
  U1 --> U2[U2 Inbox + alerts]
  U0 --> U3[U3 Self-serve config]
  U3 --> U4[U4 Bookings + analytics]
  U4 --> U5[U5 Agency + business ops]
  P2 -.-> U1
  P1 -.-> U3
  P5 -.-> U4
```
Solid arrows are hard dependencies. Dotted arrows mean the later phase can start but its exit gate needs the earlier one.

## 4. Phase summary

| Phase | Name | Features | M | S | C |
|---|---|---|---|---|---|
| 0 | Stabilise what exists and build the test harness | 3 | 1 | 2 | 0 |
| 1 | Business profile and call lifecycle | 22 | 7 | 13 | 2 |
| 2 | Keypad, routing and handoff | 18 | 4 | 9 | 5 |
| 3 | Conversation intelligence and knowledge | 37 | 18 | 18 | 1 |
| 4 | Action layer and integration framework | 30 | 11 | 15 | 4 |
| 5 | Booking and scheduling | 18 | 4 | 6 | 8 |
| 6 | Self-service and industry packs | 34 | 10 | 10 | 14 |
| 7 | Outbound and proactive | 19 | 0 | 1 | 18 |
| 8 | Quality, evals and observability | 19 | 6 | 12 | 1 |
| 9 | Compliance and security | 5 | 2 | 2 | 1 |
| 10 | Product layer | 8 | 1 | 2 | 5 |
| U0 | UI track: portal foundation | 5 | 3 | 2 | 0 |
| U1 | UI track: call visibility | 6 | 3 | 3 | 0 |
| U2 | UI track: inbox and alerts | 2 | 2 | 0 | 0 |
| U3 | UI track: self-serve configuration | 9 | 6 | 3 | 0 |
| U4 | UI track: bookings and analytics | 7 | 1 | 4 | 2 |
| U5 | UI track: agency and business operations | 6 | 2 | 2 | 2 |
| 11 | Scale and reliability | 6 | 1 | 2 | 3 |
| | **Total to build** | **254** | | | |

Already built (✅): 51. Partial items (◐) are included in their phase.

## 5. Phases

### Phase 0: Stabilise what exists and build the test harness

**Why here:** Everything later depends on a call path that cannot double-transfer or hang, and on a way to prove a change did not break it.

**Depends on:** nothing

**Status (2026-12-14):** built and verified offline; the all-provider live eval run and a secrets manager remain. See `PROGRESS.md`.

**Exit gate:** No second transfer can start while one runs (unit test). Every LiveKit call has a timeout. A scripted-call eval runs against all four model providers and fails the build on regression. The agent starts with no fixed IP in config. Phone-number parsing is no longer NANP-only (see hardening items).

**Build notes:**
- Items not in the catalog: replace NANP-only normalization in `src/tools.py` and `backend/main.py` with an international parser (E.164 plus region); remove `account_status` hard-coding; move Frontier-specific wording out of code (it becomes the telecom profile in phase 1).
- Add structured transfer outcomes first, then the guard, so the guard returns a typed result the model can speak to.

| # | Feature | Now | Tier |
|---|---|---|---|
| 1.9 | Guard against a second transfer while one is running | ✅ | M |
| 1.10 | Structured transfer results (transferred, refused, no target, carrier rejected, already running) | ✅ | M |
| 1.11 | Timeouts on every LiveKit API call | ✅ | M |
| 1.12 | Recovery from transient model errors (filler, one retry, cap) | ✅ | M |
| 9.9 | Local LiveKit server config without a fixed IP | ◐ | S |
| 3.13 | Secrets in a manager, key rotation | ◐ | S |
| 7.6 | Scripted-call evals across all four providers | ◐ | M |

### Phase 1: Business profile and call lifecycle

**Why here:** This is the spine. Every industry is a profile on top of one runtime, so the profile must exist before any industry feature.

**Depends on:** phase 0

**Status (2026-12-14):** built and verified offline, except cached greeting audio, pre-recorded lines, speech-vocabulary boosting and filler beyond the caller-number lookup. Behaviour with real models is not measured. See `PROGRESS.md`.

**Exit gate:** A business is fully described by one profile (number, name, greeting, voice, hours, holidays, locations, services, transfer targets, languages, glossary). Dialing a different number loads a different profile with no code change. After-hours, disclosure and recording-consent lines play from the profile. The existing telecom flow runs as one profile with unchanged behavior.

**Build notes:**
- **Better implementations (see `BETTER_IMPLEMENTATIONS.md`):** done offline: `with_filler` for the caller-number lookup (17.9), the `NOISE_MODEL` setting (1.24), per-profile turn sensitivity (1.25) and the silence guard. Still to do live: A/B `bvc` against `bvc_telephony` on calls, check noise cancellation on a self-hosted server, choose sensitivity values, check backchannel and echo handling per provider (section 5).
- Profile is data (YAML or JSON, validated by a schema), loaded by dialed number, rendered into the prompt. Start with files; move to a database only in phase 10.
- Multi-tenant here means isolation of config and data by tenant id from day one, even though the admin console comes later. Retrofitting tenant ids is expensive.
- Hours, holidays and locations are evaluated by code, never by the model.

| # | Feature | Now | Tier |
|---|---|---|---|
| 10.1 | Multi-tenant: many businesses, each with numbers, prompts, hours, targets | ◐ | C |
| 4.3 | Flow defined as data and rendered into the prompt | ✅ | S |
| 2.7 | Menu defined in config instead of the prompt | ✅ | S |
| 4.10 | Business-specific prompt wording, tested on real calls | ◐ | M |
| 18.2 | Multi-location: per-location hours, numbers and routing | ✅ | M |
| 18.3 | Service catalog: durations, prices, prerequisites, who can perform | ✅ | M |
| 18.38 | Pronunciation and glossary dictionary per business | ✅ | M |
| 17.10 | Custom speech vocabulary for the business (names, products, terms) and a "transcripts may contain errors" prompt rule | ◐ | S |
| 1.19 | Business hours, holidays, after-hours routing | ✅ | M |
| 18.32 | Closure, holiday and emergency-banner announcements | ✅ | S |
| 17.1 | After-hours mode: answer, book or take a message when the business is closed | ◐ | M |
| 17.5 | Identify as an automated assistant at the start of the call | ✅ | M |
| 6.1 | Recording consent line before the greeting | ✅ | M |
| 6.2 | AI disclosure where required | ✅ | M |
| 17.7 | Greeting audio cached and short; barge-in off for the first seconds | ◐ | M |
| 12.12 | Voice and persona choice, consistent tone, short spoken answers | ◐ | S |
| 12.13 | Accessibility: slower speech, simpler wording, longer silence tolerance | ◐ | S |
| 12.14 | Multiple languages in one call | ◐ | S |
| 1.22 | Language detection and switching | ◐ | S |
| 1.21 | Tunable barge-in and turn-taking for phone audio | ❌ | S |
| 17.11 | Graduated silence handling (filler, "still there?", offer a choice, then close) | ◐ | S |
| 17.12 | Wording audit: no reflexive "anything else?", no menu-style capability lists | ✅ | S |
| 17.9 | Filler line or pre-recorded clip while a slow tool runs | ◐ | S |
| 17.6 | Intent routing without numbered menus, with named-staff requests | ◐ | S |
| 20.1 | Protected opening: caller speech during the greeting is kept and answered, and a short "hello?" does not cancel or garble the greeting | ◐ | M |
| 20.2 | Hold and wait handling: "hold on", "one sec", "let me find it" pause the silence timers; the agent waits patiently, then resumes where it was | ✅ | M |
| 20.3 | Back-channel versus real interruption: "uh-huh", "yeah", "okay" do not stop the agent; a real interruption does | ◐ | S |
| 20.4 | Dead-air and connection-check recovery: "hello? are you there?" gets an immediate answer; long gaps are detected and repaired | ◐ | M |
| 20.5 | Abrupt goodbye and call-end detection: "that's all", "bye" mid-sentence, goodbye loops; the agent stops talking once the caller has said goodbye | ✅ | M |
| 20.6 | Wrong-number and wrong-business detection: the caller dialed the wrong place; say so kindly and end or redirect | ◐ | S |
| 20.7 | Conversation style policy: contractions, short turns, one question per turn, every turn ends with a question or clear cue, no repeated stock phrases, no reflexive "anything else?"; measured in evals | ◐ | M |
| 20.8 | Recording and AI objection handling: "don't record me", "I won't talk to a robot" are honored (continue without recording, or hand off) | ◐ | M |
| 20.25 | Hybrid pre-recorded key lines (greeting, disclosure, closings) with a cloned voice for the rest | ❌ | C |
| 1.24 | Selectable noise-cancellation model per call (the telephony model for phone callers, off, or a general one) and a startup check that it works on the server in use (self-hosted or LiveKit Cloud) | ◐ | S |
| 1.25 | Per-profile turn sensitivity for each speech model (OpenAI eagerness, Gemini activity detection, Nova turn detection) | ◐ | S |

### Phase 2: Keypad, routing and handoff

**Why here:** Routing and handoff are what the product does today. They need the profile (targets, hours) and must be solid before the assistant starts doing more on its own.

**Depends on:** phase 1

**Status (2026-12-14):** first slice built and verified offline: one router for speech, keypad and escalation, keypad menu and number entry, message taking, handoff records and reasons, the transfer allow-list, escalation rules. Also built offline: multi-level menus, second-model fallback, overflow, priority callers, end-call tool, screen pop and transcript in the handoff record. Not built: warm transfer, transfer-then-resume, hand back, hold music, presence-aware routing, voicemail transcription, bystander filtering (all need a live call, a connector or recording). See `PROGRESS.md`.

**Exit gate:** A keypad press and a spoken request go through one router with the verification gate. Message taking saves before the confirmation is spoken. Transfers are cold or warm per profile; the human receives a reason and summary and the caller is not asked to repeat. Escalation rules fire on request, anger, or two confused exchanges. A transfer target is only dialed if it is in the profile allow-list.

**Build notes:**
- **Better implementations (see `BETTER_IMPLEMENTATIONS.md`):** keypad entry (2.4) is our own small accumulator in code, not the framework's `GetDtmfTask` (that task needs the model and is beta; revisit after live tests); add `EndCallTool` so goodbye works in any language, keeping our code guard; save before the farewell (1.18).
- Build the router (2.3) before DTMF details; DTMF and speech both emit the same intents.
- Platform-outage fallback (17.4) needs a carrier-side forward rule; plan it with the carrier setup, not only in code.

| # | Feature | Now | Tier |
|---|---|---|---|
| 2.2 | DTMF input (menu digits) | ✅ | M |
| 2.3 | One router shared by keypad and speech, with the verification gate | ✅ | M |
| 2.4 | Multi-digit keypad entry (account number, phone) with `#` and timeout | ✅ | M |
| 2.5 | Debounce and in-flight guard; log every press with an outcome | ✅ | M |
| 2.6 | Multi-level menus (sub-menus, back, repeat) | ✅ | S |
| 1.18 | Voicemail and message taking, saved before confirming | ◐ | M |
| 1.16 | Callback request when no human is available | ◐ | S |
| 1.14 | Warm transfer (hold, brief the human, bridge) | ❌ | S |
| 1.13 | Second-model fallback before transferring | ◐ | S |
| 1.15 | Transfer-then-resume (AI takes the caller back) | ❌ | C |
| 1.17 | Queue and hold music while waiting | ❌ | C |
| 17.3 | Overflow handling when staff are busy | ◐ | S |
| 17.4 | Fallback routing during an AI or platform outage (call forwarding to a human number) | ◐ | M |
| 3.10 | Allow-list for any model-chosen transfer number | ✅ | C |
| 14.1 | Reason code and short summary passed to the human agent | ◐ | M |
| 14.2 | Screen pop: caller, verified status, what was already tried | ◐ | S |
| 14.3 | Transcript attached to the ticket or case | ◐ | S |
| 14.4 | Escalation rules: failed twice, frustrated, asked for a person, sensitive topic | ✅ | M |
| 14.5 | Caller is not asked to repeat information after transfer | ◐ | M |
| 14.6 | Human can hand the call back to the assistant | ❌ | C |
| 17.13 | Escalate after two confused exchanges; angry callers go to a human | ✅ | M |
| 18.31 | VIP and priority-caller routing | ◐ | S |
| 18.39 | Presence-aware transfer (only to staff who are available) | ❌ | S |
| 18.40 | Voicemail transcription and routing | ❌ | C |
| 1.23 | Echo cancellation and bystander-voice filtering | ❌ | C |
| 20.26 | Model-initiated end of call in any language, behind code guards (no end during a transfer or hold) | ◐ | S |

### Phase 3: Conversation intelligence and knowledge

**Why here:** Once routing is safe, make the assistant understand and answer. Answers must be grounded before any write action exists.

**Depends on:** phase 1 (profile and glossary), phase 2 (escalation)

**Status (2026-12-14):** built offline, not yet on live calls: FAQ answers and a scripted safety line, slot-by-slot intake with read-back, relative-date resolution, spoken numbers and dates, option presentation, repair ladder, tone hints, caller memory, output guardrails, prompt-injection defence, sensitive-topic disclaimers, Spanish and French phrase sets (first pass, needs a native speaker), knowledge ingestion with human review. Not built: intent confidence, speech-vocabulary boosting, hybrid pre-recorded lines. See `PROGRESS.md`.

**Exit gate:** Intent with confidence and a 'not sure' path. Slot filling asks only for missing fields. Numbers, dates, addresses and emails are read back and corrected. A question outside the knowledge base ends in a handoff, not a guess. Injection and guardrail tests pass.

**Build notes:**
- Knowledge ingestion (18.44) is a pipeline with human review of the extracted FAQs before they go live.
- Caller memory (12.8, 18.29) stores the minimum and needs the retention rules from phase 9 before it is switched on for real callers.

| # | Feature | Now | Tier |
|---|---|---|---|
| 12.1 | Intent detection with confidence, and a "not sure" path | ❌ | M |
| 12.2 | Several requests in one call (finish one, then the next) | ◐ | S |
| 12.3 | Slot filling: ask only for what is missing | ◐ | M |
| 12.4 | Capture and read back: numbers, dates, addresses, emails, spelled names | ◐ | M |
| 12.5 | Handling corrections ("no, I said...") and repeats ("say that again", "slower") | ◐ | M |
| 12.6 | Clarifying questions and disambiguation | ◐ | S |
| 12.7 | Memory within the call (what was already asked and answered) | ◐ | M |
| 12.8 | Caller memory across calls (last issue, open cases, preferences) | ◐ | S |
| 12.9 | Proactive context: "I see an outage in your area" before the caller asks | ❌ | S |
| 12.10 | Sentiment and frustration detection with escalation | ◐ | S |
| 12.11 | Natural turn-taking, interruptions, back-channels | ◐ | S |
| 4.4 | FAQ and knowledge-base lookup | ◐ | S |
| 4.5 | Per-caller context loaded before the call (name, account, open cases) | ◐ | S |
| 4.6 | Structured data capture with read-back confirmation | ◐ | S |
| 4.7 | Escalation on frustration or "I want a person" | ◐ | S |
| 4.8 | Output guardrails (blocked terms, custom check) | ◐ | C |
| 18.44 | Per-business knowledge ingestion (documents, website) into FAQs | ◐ | M |
| 11.14 | Answers from a knowledge base with cited source | ◐ | M |
| 15.1 | Answers grounded in tools and the knowledge base; "I don't know" leads to a human | ◐ | M |
| 15.2 | Output guardrails (no promises, no legal or medical advice, no competitor talk) | ◐ | S |
| 15.3 | Prompt-injection defence for spoken and tool-returned text | ◐ | M |
| 15.4 | Policy checks on offers and prices from a single source of truth | ◐ | M |
| 18.30 | Sensitive-topic policy: no medical, legal or financial advice; scripted disclaimers | ◐ | M |
| 18.29 | Caller history recognition (welcome back, last visit) | ◐ | M |
| 18.4 | New vs existing customer branching | ◐ | M |
| 20.9 | Repair ladder when the agent does not understand: ask again, rephrase, ask to spell or use the keypad, then offer a person; never the same question three times | ◐ | M |
| 20.10 | Spoken style for numbers, dates, times and addresses: digits grouped naturally, dates said as people say them, only critical values read back, keypad offered for long IDs | ◐ | M |
| 20.11 | Relative date and time resolution in code ("next Friday", "a week from Tuesday", "tomorrow morning") with timezones, and the resolved day read back | ◐ | M |
| 20.12 | Spoken option presentation: two or three options at a time, ask which, never read a long list | ◐ | S |
| 20.13 | Digression stack: answer a side question or detour, then return to the step the caller left | ◐ | M |
| 20.14 | Multiple speakers on the line (interpreter, family member, bystander): identify who is the caller and who is only helping | ◐ | S |
| 20.15 | Venting and long-story handling: let the caller finish, summarize the ask back, then act | ◐ | S |
| 20.16 | Tone adaptation by caller state (rushed, anxious, confused, angry): pace, length and wording change | ◐ | S |
| 20.17 | Crisis and safety-of-life phrases (self-harm, violence, abuse, child safety, medical emergency) with a scripted response and immediate human or emergency handoff | ◐ | M |
| 20.18 | Probing the AI and small talk: "are you a robot?", jokes, tests, "how's your day"; honest, brief, back to the task | ◐ | S |
| 20.19 | Exception, negotiation and complaint-trigger requests ("make an exception", "I'll sue", "I'll report you"): no authority, take the request, escalate | ◐ | S |
| 20.20 | Closing recap: what was done, what happens next, how to reach the business; offer a text or email confirmation | ◐ | S |

### Phase 4: Action layer and integration framework

**Why here:** Every write, payment or lookup goes through one layer with permission tiers, verification levels, confirmation, idempotency, timeouts and an audit trail. Build it before any specific action so no feature bypasses it.

**Depends on:** phase 3

**Status (2026-12-14):** built offline against fakes: action layer (tiers, verification, confirmation tokens, idempotency, breaker, audit, undo, daily limits, data minimization), connector interfaces with fakes, Google Calendar, webhook, Twilio, SMTP and Stripe adapters. No adapter has touched a real service.

**Exit gate:** A tool declares its tier (read, write, money) and the verification it needs; the layer enforces both. Writes are confirmed aloud and are idempotent. Each action is audited. A connector interface exists with retries, timeouts and a circuit breaker; a fake connector passes the same tests as a real one. Step-up verification variants work.

**Build notes:**
- Define the connector interface first (list, get, create, update, cancel, with capability flags), then write connectors against it.
- Connector order after Google Calendar is set by the systems named in `INDUSTRY_CATALOG.md`; pick by what the first clients actually use.

| # | Feature | Now | Tier |
|---|---|---|---|
| 13.1 | Tool permission tiers: read-only, write, money-moving | ◐ | M |
| 13.2 | Verification level required per tool (caller ID, PIN, SMS code) | ◐ | M |
| 13.3 | Confirmation before every write ("shall I book Tuesday 2 pm?") | ◐ | M |
| 13.4 | Idempotent actions so a repeat tool call does not double-book or double-charge | ◐ | M |
| 13.5 | Tool timeouts, retries and circuit breaker | ◐ | M |
| 13.6 | Audit trail of every action with caller, tool, result | ◐ | M |
| 13.7 | Undo or cancel within the call | ◐ | S |
| 13.8 | Per-caller action limits (e.g. payments per day) | ◐ | S |
| 13.9 | Data minimization: the model sees only the fields it needs | ◐ | S |
| 8.2 | Real customer database behind the API | ❌ | M |
| 8.3 | Case creation from the call (`POST /cases` is unused today) | ◐ | S |
| 8.4 | Outbound webhooks for call events, with retries | ◐ | S |
| 8.5 | CRM and ticketing (Salesforce, Zendesk, HubSpot, ServiceNow) | ◐ | S |
| 8.6 | SMS and email follow-ups | ◐ | S |
| 8.8 | Public API and SDK to start calls and read results | ❌ | C |
| 8.9 | MCP access for AI coding tools | ❌ | C |
| 8.10 | Tool circuit breaker for external calls | ◐ | S |
| 17.28 | Business-system integrations library (booking, CRM, ticketing) with per-vendor connectors | ◐ | M |
| 3.15 | Encrypted storage of a client's calendar and CRM tokens, with a signed OAuth state and refresh | ◐ | M |
| 3.7 | Step-up check for sensitive actions (PIN or SMS code) | ◐ | S |
| 18.16 | Verification variants: date of birth, last 4, PIN, one-time code | ◐ | M |
| 18.17 | Consent capture logged with timestamp (treatment, marketing, recording) | ◐ | M |
| 18.18 | Caller acting on behalf of someone else (authorized-person rules) | ◐ | S |
| 18.41 | Recording pause during sensitive capture | ❌ | S |
| 3.8 | PII and card-data masking in logs and model input | ◐ | S |
| 3.9 | Per-caller rate limit and spam-number blocking | ◐ | S |
| 3.11 | SSRF guard for tool webhooks | ◐ | C |
| 3.12 | Carrier webhook signature verification (if webhooks are added) | ◐ | C |
| 17.14 | Spam and robocall filtering | ◐ | S |
| 20.21 | Privacy check before sensitive details on speaker or in public ("is it OK to talk about this now?") | ◐ | S |

### Phase 5: Booking and scheduling

**Why here:** Booking is the most shared capability (20 of 26 industries) and the main reason buyers pay. It rides on the action layer.

**Depends on:** phase 4

**Status (2026-12-14):** built offline: availability from hours, holidays, buffers and resources; book, move, cancel, series, waitlist with backfill, classes. Needs a real calendar to verify.

**Exit gate:** Google Calendar: availability, book, move, cancel, with read-back, per-provider and per-resource calendars, service durations and prerequisites. Bookings survive a retried tool call without duplicating. Waitlist backfill, recurring series and prep instructions work. SMS or email confirmation goes out after booking.

**Build notes:**
- **Better implementations (see `BETTER_IMPLEMENTATIONS.md`):** the MIT Hiberius repo has the Google Calendar rules (free/busy, lead time, step, buffer, max days) and encrypted token storage; use LiveKit's `Calendar` protocol and `FakeCalendar` for the interface. This replaces the AGPL AIReceptionist as the main reference.
- Demo and early clients: service account or per-client OAuth with the least scope that works. Production client calendars may need Google's app verification, so check current requirements early.
- Payments (11.4, 18.15): prefer pay-by-link by SMS first; capturing card numbers by voice brings the largest compliance burden, so it comes last and needs recording pause (18.41, phase 4).

| # | Feature | Now | Tier |
|---|---|---|---|
| 17.2 | Booking writeback: availability, book, move, cancel, with confirmation and clean structured data | ◐ | M |
| 4.9 | Appointment booking with calendar | ◐ | C |
| 8.7 | Calendar and payments | ◐ | C |
| 18.1 | Book with a specific provider, technician, room or resource | ◐ | M |
| 18.5 | Waitlist and cancellation backfill | ◐ | M |
| 18.6 | Recurring appointments and series | ◐ | C |
| 18.46 | Appointment-prep instructions read out after booking | ◐ | S |
| 18.34 | Class, event and tour registration | ◐ | S |
| 11.6 | Technician appointment: book, reschedule, cancel | ◐ | M |
| 18.26 | Property inquiry and showing scheduling | ◐ | C |
| 18.28 | Vehicle service scheduling with plate or VIN lookup | ◐ | C |
| 18.24 | Reservation with party size, special requests and dietary notes | ◐ | C |
| 18.15 | Secure payment: masked capture or pay-by-link notification | ◐ | C |
| 11.4 | Take a payment by phone (card or saved method) | ❌ | S |
| 11.5 | Send a payment or confirmation link by SMS | ◐ | S |
| 18.47 | Send a form or link after the call (notification only) | ◐ | S |
| 16.3 | SMS follow-up with summary and links | ◐ | S |
| 16.4 | Email summary of the call | ◐ | C |

### Phase 6: Self-service and industry packs

**Why here:** With the layers in place, each industry is a pack: a profile, a capability set, connectors and an eval set. Build packs in the order of the reuse ranking, so early packs make later ones cheaper.

**Depends on:** phases 1 to 5

**Status (2026-12-14):** built offline: lookups, scripts, step-up checks, payment and form links, summaries by text and email, account changes, consent log, ten industry packs and a client generator. Packs are fictional starter data. Taking a card number by phone is deliberately not built.

**Exit gate:** For each pack: a profile template, its scripted-call eval set passing, its connectors working against a test account, and its compliance flags reviewed. The first pack to pass is the template for the rest.

**Build notes:**
- **Better implementations (see `BETTER_IMPLEMENTATIONS.md`):** `ToolSearchToolset` only if a pack has about 15 or more tools; never as the only route to a gated tool.
- Pack order: dental, home services, insurance, telecom (existing flow), then real estate, legal, restaurants, auto, retail, the rest by ranking in `INDUSTRY_CATALOG.md`.
- Industries tagged H (hypothesis) need a discovery call with a real operator before their pack is built.

| # | Feature | Now | Tier |
|---|---|---|---|
| 11.1 | Outage and service-status check by account or address | ◐ | M |
| 11.2 | Guided troubleshooting (restart router, check lights, test again) with step tracking | ◐ | M |
| 11.3 | Billing questions: balance, due date, last payment, bill explanation | ◐ | M |
| 11.7 | Order, ticket and case status lookup | ◐ | M |
| 11.8 | Open a support ticket with captured details | ◐ | M |
| 11.9 | Plan and package information, simple upgrades or add-ons | ◐ | S |
| 11.10 | The $10 tech-support offer: explain, consent, enroll (Row 5 today only routes) | ◐ | S |
| 11.11 | Service activation, move or address change | ❌ | C |
| 11.12 | Cancellation and retention flow, with human handoff for save offers | ◐ | C |
| 11.13 | Account changes with confirmation (contact details, preferences) | ◐ | S |
| 11.15 | Containment tracking: which intents the assistant resolved vs handed off | ◐ | M |
| 18.7 | Emergency and urgent triage with immediate escalation | ◐ | M |
| 18.8 | Emergency-services redirect script, region-aware | ◐ | S |
| 18.9 | Structured intake with validation and conditional questions | ◐ | M |
| 18.10 | Lead qualification and scoring, routed to the right person | ◐ | M |
| 18.11 | Quote or estimate request with callback scheduling | ◐ | S |
| 18.12 | Dispatch: on-call paging and job creation in field-service software | ❌ | S |
| 18.13 | Order status lookup (read-only, verified) | ◐ | C |
| 18.14 | Returns, refunds and exchanges initiation | ◐ | C |
| 18.19 | Refill and renewal requests captured without advice | ◐ | C |
| 18.20 | Insurance and plan-acceptance questions, with coverage details captured | ◐ | C |
| 18.21 | Claim or incident first-notice intake | ◐ | C |
| 18.22 | Policy and account service requests (certificates, address changes) | ◐ | C |
| 18.23 | Matter intake with conflict-check data | ◐ | C |
| 18.25 | Takeout or delivery order with menu modifiers | ❌ | C |
| 18.27 | Maintenance request intake with priority rules | ◐ | C |
| 18.35 | Membership and subscription changes | ◐ | S |
| 18.36 | Outage and incident announcements | ◐ | S |
| 18.43 | Branching troubleshooting scripts for any product | ◐ | C |
| 18.45 | Consent-based offer and upsell flows | ◐ | M |
| 18.48 | After-hours on-call escalation for true emergencies only | ◐ | C |
| 17.25 | Vertical templates (dental, home services, insurance) that deploy per client in hours | ◐ | S |
| 20.22 | Repeat-contact and return-call recognition: "I already called about this", or a caller returning our missed call or voicemail | ◐ | S |
| 17.29 | Load tools on demand for packs with many tools (never the only route to a gated tool) | ◐ | C |

### Phase 7: Outbound and proactive

**Why here:** Outbound carries the heaviest legal risk, so it comes after inbound is stable and consent capture exists.

**Depends on:** phases 4 and 5 (consent, booking); phase 9 review for the target markets

**Status (2026-12-14):** built offline: campaign scheduler (windows, retries, concurrency, breaker), do-not-call list, voicemail and screener handling, reminder, no-show and new-lead generators, IVR key presses with loop detection. No outbound call has been placed; dialling, answer detection and keypad presses need a live check. Legal review required first (see `COMPLIANCE.md`).

**Exit gate:** A campaign runs with consent checks, calling-hour windows, do-not-call handling, concurrency limits and a circuit breaker. Voicemail detection leaves the configured message. Reminders and speed-to-lead book through the same booking layer.

**Build notes:**
- **Better implementations (see `BETTER_IMPLEMENTATIONS.md`):** use the framework's answering-machine detection; Dograh's patterns become a test corpus.
- Do not start outbound for a market until its calling rules are reviewed by counsel (see the compliance flags in `PORTFOLIO_AND_AGENCY_PLAN.md`).

| # | Feature | Now | Tier |
|---|---|---|---|
| 5.1 | Place a call and run the agent | ◐ | C |
| 5.2 | Voicemail and screener detection | ◐ | C |
| 5.3 | Leave a configured voicemail message | ◐ | C |
| 5.4 | Campaigns: lists, retries, scheduling | ◐ | C |
| 5.5 | Concurrency limits and rate limiting | ◐ | C |
| 5.6 | Circuit breaker on provider errors | ◐ | C |
| 5.7 | Do-not-call list and opt-out handling | ◐ | C |
| 2.8 | Send DTMF out to navigate another company's IVR | ◐ | C |
| 2.9 | IVR loop detection and silence recovery (outbound) | ◐ | C |
| 16.1 | Outbound notifications: outage, appointment reminder, payment due | ◐ | C |
| 16.2 | Callback the caller after an outage is resolved | ◐ | C |
| 16.5 | Chat or web widget using the same flows | ❌ | C |
| 16.6 | Post-call satisfaction survey | ◐ | C |
| 17.21 | Speed-to-lead: call a new lead within about 60 seconds and book | ◐ | C |
| 17.22 | Reminders, no-show follow-up and database reactivation | ◐ | C |
| 17.23 | Text and WhatsApp assistant sharing the same flows | ❌ | C |
| 18.37 | Arrival-window notifications (outbound) | ❌ | S |
| 18.42 | Opt-out and do-not-call capture | ◐ | C |
| 18.33 | Post-call survey by voice | ◐ | C |

### Phase 8: Quality, evals and observability

**Why here:** Starts in phase 0 with the harness and grows with every phase. These are the features that make the system sellable: proof, alerts and cost visibility.

**Depends on:** phase 0 harness; grows with every phase

**Status (2026-12-14):** built offline: outcome codes, quality tags, call records, aggregates, alerts, provider comparison, review sampling, cost estimates (prices unverified), latency benchmark, load test of this repo's own code, red-team and language sets, prompt lint, acceptance pack, tracing. Live model-graded evals and measured latency are not done.

**Exit gate:** Every intent and tool has regression cases on all providers. Red-team set exists. Latency has a budget with alerts. A buyer can run the acceptance pack. Managers see summaries, outcomes and cost per call.

**Build notes:**
- **Better implementations (see `BETTER_IMPLEMENTATIONS.md`):** add the framework's judges and simulated callers as the live, model-graded layer; keep `evals/runner.py` as the offline layer.
- Add eval cases in the same change as the feature; a feature without a case is not done.
- State the scope of every latency number (what is included and excluded) so it holds up when a buyer re-measures.

| # | Feature | Now | Tier |
|---|---|---|---|
| 7.2 | Transcripts and recordings, stored and searchable | ❌ | M |
| 7.3 | Call outcome code, separate from end reason | ◐ | S |
| 7.4 | Post-call quality tags (dead air, repeated question, frustrated caller) | ◐ | S |
| 7.5 | One summary per call, capped by a timeout | ❌ | S |
| 7.7 | Latency benchmark with stated scope | ◐ | S |
| 7.9 | Dashboard: volume, transfer rate, verification rate, fallbacks | ◐ | S |
| 7.10 | Cost per call and per provider | ◐ | S |
| 7.11 | Alerts on fallbacks, failed transfers, error rate | ◐ | M |
| 7.12 | Provider comparison report for the A/B test | ◐ | M |
| 15.5 | Red-team test set (confused, angry, adversarial callers) | ◐ | S |
| 15.6 | Regression evals for every intent and tool on all four providers | ◐ | M |
| 15.7 | Human review sampling of recorded calls | ◐ | S |
| 17.8 | Latency budget with monitoring (alert above about 1.8 s) | ◐ | M |
| 17.15 | Shadow mode and staged rollout (percentage of calls, or hours of the day) | ◐ | S |
| 17.16 | Acceptance test pack a buyer can run (scripted calls, routing accuracy, latency, outage drill) | ◐ | M |
| 17.18 | Cost per minute reporting and a monthly estimate at 1k, 5k and 10k minutes | ◐ | S |
| 17.20 | Call summaries and sentiment visible to managers | ◐ | S |
| 17.27 | Native-speaker test calls and a regression set per language | ◐ | C |
| 20.23 | Prompt quality lint: instruction collisions, a success-criteria section, one tool one job, overuse of fixed scripts | ✅ | S |
| 20.24 | Conversation metrics: talk ratio, interruptions, repeated questions, silence gaps, "can you hear me" count, turn length | ◐ | S |

### Phase 9: Compliance and security

**Why here:** Retention, audit, regional rules and a security pack. Some items must precede real callers (retention before memory, review before outbound), so this phase's gates are checked at those points rather than only at the end.

**Depends on:** runs alongside phases 3 to 7

**Status (2026-12-14):** built offline: PII masking, SSRF guard, webhook signing, rate limits and spam filter, encrypted token vault, retention and erase, audit log, compliance, EU hosting and security documents. Not done: an independent penetration test, MFA, encryption at rest, a secrets manager, native-speaker review, legal review.

**Exit gate:** Retention and deletion are enforced for recordings, transcripts and memory. Data access is logged. Each target market has a reviewed rule set. A security assessment pack and an EU hosting option exist.

**Build notes:**
- Legal review is outside this repo's work; the code deliverable is making each rule configurable per market and per tenant.

| # | Feature | Now | Tier |
|---|---|---|---|
| 6.3 | Retention and deletion for recordings and transcripts | ◐ | M |
| 6.5 | Audit log of data access | ◐ | S |
| 6.6 | Regional review (TCPA, HIPAA, GDPR as applicable) | ◐ | M |
| 17.24 | EU data hosting option and a sub-processor agreement template | ◐ | C |
| 17.26 | Security assessment pack (pen-test report, data-flow diagram, access controls) | ◐ | S |

### Phase 10: Product layer

**Why here:** Only needed once more than a few clients exist. Until then, profile files and a runbook are enough.

**Depends on:** phases 1 and 8

**Status (2026-12-14):** built offline: multi-tenant profiles, draft and publish with versions, roles, SSO (generated keys only), onboarding checklist, usage metering and computed invoices (no payment collection), template cloning.

**Exit gate:** A manager can change hours, instructions and routing without a developer, with versions and rollback. There is a test sandbox on a draft profile. Onboarding connects a number and goes live. Usage is metered. Customers can own their provider keys.

**Build notes:**
- Shadow mode and staged rollout (17.15) are listed in phase 8 but need this layer's draft/live split for non-developers.

| # | Feature | Now | Tier |
|---|---|---|---|
| 10.2 | Admin console to edit flows, hours, targets, with versions and rollback | ◐ | C |
| 10.3 | Test sandbox (browser call and text chat on a draft config) | ◐ | S |
| 10.4 | Roles and single sign-on | ◐ | C |
| 10.5 | Onboarding: connect a number, import data, go live | ◐ | C |
| 10.6 | Billing and usage metering | ◐ | C |
| 17.19 | Managers can update instructions, hours and routing without a developer | ◐ | M |
| 17.17 | Customer-owned provider accounts and keys (no vendor-held subscriptions) | ◐ | S |
| 3.14 | Per-country phone-number validation (a phone-number library) when non-US markets start | ❌ | C |

### Phase U0: UI track: portal foundation

**Why here:** The UI is built in parallel. It starts against an agreed read API and fixture data, so it does not wait for the backend to finish.

**Depends on:** phase 0 (API contract); tenant ids from phase 1

**Status (2026-12-14):** built and tested offline: sign-in (keys, SSO), roles, tenant isolation, responsive accessible page with English and Spanish. Checked in a simulated DOM, not in a real browser.

**Exit gate:** A signed-in user sees only their tenant. Roles limit what each can do. The agency console lists clients. The portal reads from a documented API, and a fixture server lets the UI run with no backend.

**Build notes:**
- Write the portal API contract first (calls, messages, bookings, profile, usage) and treat it as versioned. Both sides test against it.
- Every backend feature that has a setting either ships its portal control or is marked 'file-config only' in its row.

| # | Feature | Now | Tier |
|---|---|---|---|
| 19.1 | Portal shell: sign-in, tenant isolation, responsive web app | ◐ | M |
| 19.2 | Roles: owner, manager, staff, read-only; agency admin across tenants | ◐ | M |
| 19.3 | Agency console: all clients with health, usage, alerts and recent failures | ◐ | M |
| 19.4 | Agency staff can open a client's portal view, with every access audited | ◐ | S |
| 19.35 | Accessible, mobile-friendly UI; translated UI for non-English markets | ◐ | S |

### Phase U1: UI track: call visibility

**Why here:** Buyers judge the assistant by what they can see after a call, and the team needs it to review test calls. This is the first screen to ship.

**Depends on:** phase 2 outcomes and transcript storage (7.2, 7.3)

**Status (2026-12-14):** built offline: call log, detail with timeline, search, flag with notes feeding eval cases, CSV export, missed and failed view. Not built: transcript and recording playback, listen-in and takeover.

**Exit gate:** A manager can find any call, read the transcript, play the recording, see the summary, outcome and the actions taken, and flag it. Handed-off and failed calls are listed with reasons.

**Build notes:**
- Read-only first. The viewer needs stored transcripts, outcome codes and per-call action records, so those backend rows ship together with it.

| # | Feature | Now | Tier |
|---|---|---|---|
| 19.5 | Call log: filter by date, outcome, location, caller and handoff status | ◐ | M |
| 19.6 | Call detail: transcript, recording player, summary, outcome, actions taken, timeline | ❌ | M |
| 19.8 | Search across transcripts and summaries | ◐ | S |
| 19.9 | Flag a call as wrong or good, with a note that feeds eval cases | ◐ | S |
| 19.10 | Export calls, messages and bookings (CSV) | ◐ | S |
| 19.13 | Missed, failed and handed-off calls view with reasons | ◐ | M |

### Phase U2: UI track: inbox and alerts

**Why here:** Taken messages and callback requests are only useful if someone sees and closes them.

**Depends on:** phase 2 message and callback features; SMS and email from phase 4

**Status (2026-12-14):** built offline: message inbox with status, assignee and text reply, alert preferences and delivery. Delivery needs a scheduler and real SMS or email connectors.

**Exit gate:** Messages and callbacks appear with status and owner. Urgent items alert the right people on their chosen channel. Nothing is marked done without a person doing it.

| # | Feature | Now | Tier |
|---|---|---|---|
| 19.11 | Message and callback inbox: status, assignee, mark done, reply by SMS or email | ◐ | M |
| 19.12 | Alerts for urgent calls and messages by email, SMS or push, with per-user preferences | ◐ | M |

### Phase U3: UI track: self-serve configuration

**Why here:** Lets managers change hours, wording, services, FAQs and routing without a developer, safely.

**Depends on:** phase 1 profile schema; phase 4 for integrations

**Status (2026-12-14):** built offline: editors for the customer-editable profile sections, draft and publish with diff, version history and rollback, prompt preview, knowledge review. Not built: audio preview.

**Exit gate:** Every field of the profile that is meant for managers can be edited, previewed, published, diffed and rolled back. An invalid profile cannot be published. Calendar and CRM connections show their health.

**Build notes:**
- The profile schema drives the forms, so a new profile field does not need a hand-built screen.
- Publish validates the profile and runs the pack's eval set before it goes live.

| # | Feature | Now | Tier |
|---|---|---|---|
| 19.16 | Hours, holidays and closure banners editor | ◐ | M |
| 19.17 | Greeting, voice, persona and wording editor with audio preview | ◐ | S |
| 19.18 | Services, prices, durations and prerequisites editor | ◐ | M |
| 19.19 | Knowledge base and FAQ editor, with review of auto-ingested content before it goes live | ◐ | M |
| 19.20 | Routing, escalation rules and transfer-target editor | ◐ | M |
| 19.21 | Locations management with per-location settings | ◐ | S |
| 19.22 | Draft and publish with change diff, version history and rollback | ◐ | M |
| 19.27 | Integrations page: connect Google Calendar, CRM and ticketing, with connection health | ◐ | M |
| 19.28 | Phone numbers and routing setup status, with test-call button | ◐ | S |

### Phase U4: UI track: bookings and analytics

**Why here:** Shows the value delivered, which is what keeps a client.

**Depends on:** phase 5 booking; phase 8 metrics and cost

**Status (2026-12-14):** built offline: bookings view with edit and cancel, waitlist, overview, value, quality and weekly report, each with its definition.

**Exit gate:** Bookings made by the assistant can be viewed and corrected. The overview, value view and scheduled report match the stored call and cost data, with each figure's definition stated on the page.

**Build notes:**
- Value estimates need inputs from the client (average booking value, staff cost); show them as estimates and label the assumptions.

| # | Feature | Now | Tier |
|---|---|---|---|
| 19.14 | Bookings made by the assistant: view, edit, cancel, reschedule | ◐ | S |
| 19.15 | Waitlist view and manual backfill | ◐ | C |
| 19.23 | Overview dashboard: calls answered, after-hours calls, bookings, handoffs, minutes | ◐ | M |
| 19.24 | Value view: estimated revenue captured and cost per call or per booking | ◐ | S |
| 19.25 | Scheduled email report (weekly or monthly) and trends | ◐ | S |
| 19.26 | Quality view: tags, sentiment, review queue and sampled calls | ◐ | S |
| 19.7 | Live calls view, with optional listen-in and takeover | ◐ | C |

### Phase U5: UI track: agency and business operations

**Why here:** Running many clients: templates, cross-client health, data controls, billing and branding.

**Depends on:** phases 8, 9 and 10

**Status (2026-12-14):** built offline: agency console, view-as with audit, templates, plan and branding per client, white-label by domain. No custom-domain hosting or billing provider.

**Exit gate:** A new client is created by cloning a template. The agency sees every client's alerts and eval status. Retention, export and deletion are available to the client. Changes are in an audit log.

| # | Feature | Now | Tier |
|---|---|---|---|
| 19.29 | Billing: plan, usage, invoices | ◐ | C |
| 19.30 | Data controls: retention settings, export, delete a caller's data | ◐ | M |
| 19.31 | Audit log viewer: who changed what and when | ◐ | S |
| 19.32 | Template library: clone a profile for a new client | ◐ | M |
| 19.33 | Cross-client eval and alert overview for the agency | ◐ | S |
| 19.34 | White-label branding and custom domain | ◐ | C |

### Phase 11: Scale and reliability

**Why here:** Capacity, failover and disaster recovery, sized by real traffic.

**Depends on:** phase 8 measurements

**Status (2026-12-14):** built offline: health-check script, capacity calculator, runbooks. Carrier failover, a second region and backups are documented plans only, not built or drilled. Load test covers this repo's code only.

**Exit gate:** Load test results are documented, autoscaling and health checks are in place, and runbooks exist for the failures seen in alerts.

**Build notes:**
- Second carrier and second region only if a client's requirements or the measured outage history justify them.

| # | Feature | Now | Tier |
|---|---|---|---|
| 9.5 | Autoscaling and capacity planning | ◐ | S |
| 9.6 | Health checks and runbooks | ◐ | M |
| 9.7 | Second carrier and carrier failover | ◐ | C |
| 9.8 | Second region, backups, disaster recovery | ◐ | C |
| 7.8 | Load test for concurrent calls | ◐ | S |
| 7.13 | Tracing (OpenTelemetry) | ◐ | C |

## 6. How an industry pack is assembled

1. Discovery with a real operator (required for industries tagged H).
2. Copy the closest existing profile template; set services, hours, locations, glossary, escalation rules and transfer targets.
3. Switch on the capabilities listed for the industry in `INDUSTRY_CATALOG.md`; anything not built yet becomes a ticket against the phase it belongs to.
4. Connect the client's systems through existing connectors; build a new connector only against the connector interface.
5. Write the pack's eval set (about 30 scripted calls covering the common call types, edge cases and an escalation case) and pass it on all providers.
6. Review the industry's compliance flags with counsel for each market served.
7. Run in shadow mode or on a small share of calls, then widen.

## 7. Cross-cutting rules for every phase

- Each feature is switchable per profile (default off for anything that writes or bills).
- Each tool has a timeout, a retry rule, and spoken failure wording.
- No phone numbers, card numbers or health details in logs; masking tests exist before the first real call (see 3.8).
- Every change adds or updates eval cases; the harness runs before merge.
- Wording changes are tested on the transcript set, since wording drives whether callers ask for a human.
- Provider-specific behavior stays behind the session builder, so a model change does not touch features.

## 8. Decisions needed before the matching phase starts

| Before phase | Decision |
|---|---|
| 1 | Profile format (YAML vs JSON) and where profiles live (repo, object store, database) |
| 1 | Which languages are required first (affects glossary, TTS voices, evals) |
| 4 | Whether one action layer serves both voice and later text channels |
| 5 | Calendar auth approach per delivery model (hosted vs client-owned accounts) |
| 5 | Payments: pay-by-link only, or card capture by voice |
| 6 | First pack order, confirmed against real leads |
| 7 | Whether outbound is offered at all in the first markets |
| 9 | Which markets launch first, which sets the compliance rules to implement |
| U0 | Web stack and sign-in provider (own auth or a hosted one); one portal for clients and agency, or two |
| U3 | Which profile fields managers may edit versus agency-only |
| 10 | Hosted-only vs handover: handover needs per-client deployment tooling |


## Related
[FEATURES](../02-product/FEATURES.md) · [PROGRESS](PROGRESS.md) · [ARCHITECTURE](../04-design/ARCHITECTURE.md) · [REUSE_MAP](../07-research/REUSE_MAP.md) · [CONVERSATION_SCENARIOS](../06-testing/CONVERSATION_SCENARIOS.md) · [E2E_TEST_PLAN](../06-testing/E2E_TEST_PLAN.md) · [INDUSTRY_CATALOG](../02-product/INDUSTRY_CATALOG.md) · [PLAN_INDEX](PLAN_INDEX.md)
