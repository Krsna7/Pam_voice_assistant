---
tags: [build-record, status]
---

# Progress

Status of each build phase. Feature IDs refer to `notes/02-product/FEATURES.md`; the phase plan and exit gates are in `notes/03-plan/BUILD_PLAN.md`.
"Verified" means an offline test passes. Nothing here has been run against a live phone call or a real model provider yet.

Test suite: 389 offline tests, all passing (`python -m pytest -q`), plus 25 scenarios in `evals/scenarios/`.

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
    class P0,P1 done
    class P2 next
    class P3,P4,P5,P6,P7,P8,P9,P10,P11 todo
```
Green: built and verified offline. Yellow: next. Grey: not started. The UI track (U0 to U5) runs alongside and has not started; see [BUILD_PLAN](BUILD_PLAN.md).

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

Not built in Phase 2: 1.13 second-model fallback, 1.14 warm transfer, 1.15 transfer-then-resume, 1.17 hold music, 17.3 overflow, 17.4 outage forwarding (carrier setting), 14.2 screen pop, 14.3 transcript with the case, 14.6 hand back, 18.31 VIP, 18.39 presence, 18.40 voicemail transcription, 1.23, 20.26 end call in any language. The ones that need a live call or a person to test are warm transfer, hold music, the second-model fallback and 20.26.

## Phase 3: first slice (answers from the business's own text, safety line)

Built and verified offline (`tests/test_phase3.py`, scenarios S-301 to S-304). Nothing has run on a live call.

| ID | What | Status |
|---|---|---|
| 4.4, 11.14, 15.1 | `answer_question` tool over the profile's `faqs`: found by word overlap in code (`src/knowledge.py`), returns the business's own answer or `no_answer`; the prompt says to read back only that and to offer a message or a person on a miss. Counts `faq_hits` and `faq_misses` in the call summary; logs the entry id, never the question | Built, verified offline. Partial: no document or website ingestion with human review (18.44), no embeddings, no cited source spoken |
| 20.17 | Safety line: danger phrases (self-harm, violence or abuse, medical emergency) are caught in code from the caller's words and the profile's scripted line is spoken at once (default: call 911, or 988 for self-harm; set per country). Not gated by verification or hours; at most twice a call; optional `safety.route` also connects a person; the text is never logged | Built, verified offline. English phrases only; real speech untested, and wording of false positives and misses needs a live check |

Not built in Phase 3 yet: 12.x intent, slot filling and read-back, 20.9 repair ladder, 20.10 to 20.16, 20.18 to 20.20, 18.30 scripted disclaimers beyond the safety line, 15.2 to 15.4 guardrails and injection defence, 18.44 ingestion.

## Next
The rest of Phase 2 (list above), then the rest of Phase 3. See `notes/03-plan/BUILD_PLAN.md`.

## Related
[BUILD_PLAN](BUILD_PLAN.md) (phases and exit gates) · [FEATURES](../02-product/FEATURES.md) (the catalog) · [ARCHITECTURE](../04-design/ARCHITECTURE.md) · [PROFILES](../04-design/PROFILES.md) · [RUNBOOK](../05-operations/RUNBOOK.md) · [E2E_TEST_PLAN](../06-testing/E2E_TEST_PLAN.md) · [CONVERSATION_SCENARIOS](../06-testing/CONVERSATION_SCENARIOS.md) · [REUSE_MAP](../07-research/REUSE_MAP.md) · [decisions](../04-design/decisions/0001-profiles-are-yaml-data.md) · [PLAN_INDEX](PLAN_INDEX.md)
