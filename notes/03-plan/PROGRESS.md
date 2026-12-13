---
tags: [build-record, status]
---

# Progress

Status of each build phase. Feature IDs refer to `notes/02-product/FEATURES.md`; the phase plan and exit gates are in `notes/03-plan/BUILD_PLAN.md`.
"Verified" means an offline test passes. Nothing here has been run against a live phone call or a real model provider yet.

Test suite: 239 offline tests, all passing (`python -m pytest -q`), plus 15 scenarios in `evals/scenarios/`.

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
| 17.9, 17.7, 20.25 | Filler during slow tools, cached greeting audio, pre-recorded lines | Not built |

Exit gate check (`notes/03-plan/BUILD_PLAN.md`):
- A business is fully described by one profile: yes.
- A different dialed number loads a different profile with no code change: yes (tested through the entrypoint).
- After-hours, disclosure and consent lines play from the profile: the lines are built from the profile and tested; playing them needs a live call.
- The telecom flow runs as one profile with unchanged behaviour: every exact script line is kept (tested). Behaviour with a real model is not re-measured.

## Follow-ups from the second research pass (2026-12-13)

Found by comparing what we built with the reference repos and the framework; details and sources are in [BETTER_IMPLEMENTATIONS](../07-research/BETTER_IMPLEMENTATIONS.md). None is built.

| Item | Why | Phase |
|---|---|---|
| 1.24 Noise model per call (`BVCTelephony` for phone callers) and a check that noise cancellation works on a self-hosted server | We use the general model for SIP audio. Whether the plugin works without LiveKit Cloud is unverified, and the current `try/except` would not catch a refusal at runtime | 1 (needs a live A/B) |
| 1.25 Turn sensitivity per profile | The OpenAI path defaults to semantic voice detection but we never set it | 1 |
| 17.9 Filler on the framework's `with_filler` | Nothing to port | 1 |
| Scenarios: silence timer while the agent talks; echo counted as interruption | Cases taken from Dograh and SmartCall | 1 |
| 20.26 `EndCallTool` next to the goodbye detector | Our detector is English only | 2 |
| 2.4 `GetDtmfTask` instead of Bolna's accumulator | Same framework | 2 |
| 17.2, 3.15 Google Calendar rules and encrypted tokens from the MIT Hiberius repo | Replaces an AGPL-only reference | 4 and 5 |

## Next
Phase 2: keypad, routing and handoff. See `notes/03-plan/BUILD_PLAN.md`.

## Related
[BUILD_PLAN](BUILD_PLAN.md) (phases and exit gates) · [FEATURES](../02-product/FEATURES.md) (the catalog) · [ARCHITECTURE](../04-design/ARCHITECTURE.md) · [PROFILES](../04-design/PROFILES.md) · [RUNBOOK](../05-operations/RUNBOOK.md) · [E2E_TEST_PLAN](../06-testing/E2E_TEST_PLAN.md) · [CONVERSATION_SCENARIOS](../06-testing/CONVERSATION_SCENARIOS.md) · [REUSE_MAP](../07-research/REUSE_MAP.md) · [decisions](../04-design/decisions/0001-profiles-are-yaml-data.md) · [PLAN_INDEX](PLAN_INDEX.md)
