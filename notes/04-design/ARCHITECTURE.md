---
tags: [design]
---

# Architecture

One runtime, many businesses. A call is answered by a LiveKit worker; which business it is, what it may do and what it says come from a profile. The speech model talks. Code decides.

## A call, step by step
1. A caller dials a number. The carrier's SIP trunk delivers it to LiveKit SIP, which puts the caller in a room and dispatches the worker (`src/agent.py`, `entrypoint`).
2. **Pick the business.** The dialed number (`sip.trunkPhoneNumber`) selects a profile from `profiles/`. An unknown number falls back to the profile marked `default: true`.
3. **Verify the caller, in code.** If the profile requires it, the caller ID (`sip.phoneNumber`) is checked against the backend or a CSV. The model has not spoken yet.
4. **Work out the business status**: open, or closed and why (hours, holiday, closure banner). Code computes it.
5. **Start the speech model** with instructions rendered from the profile (`src/prompt.py`), only the tools this business needs, and the verification result and status as facts.
6. **Say the opening**: AI disclosure, recording-consent line, then the greeting for the situation (normal, after hours, holiday, closure). The opening cannot be interrupted.
7. **Talk.** The model follows the profile's flow and calls tools. Tools enforce the rules.
8. **End**: a transfer (SIP REFER), a hang-up, or the caller leaving. One `[call_summary]` JSON line is logged, without phone numbers.

## Who decides what

| Decision | Made by | Where |
|---|---|---|
| Which business this call is for | Code | `business_profile.ProfileRegistry.resolve` |
| Is the caller verified; max 2 spoken-number attempts | Code | `tools.verify_caller_id`, `get_registered_phone_numbers` |
| May the caller be transferred (verified, team open, no transfer already running) | Code | `tools._transfer` |
| Is the business open; when does it open next | Code | `business_profile.open_status`, `describe_next_open` |
| Price, duration and preparation for a service | Code | `tools.service_info` |
| Silence check-ins, hang-up, call-length limit, model-failure handoff | Code | `call_control.CallController` |
| What a keypad digit means (menu key or phone-number entry) | Code | `keypad.Keypad` |
| When the caller needs a person (asked, angry, confused twice, sensitive phrase) | Code | `escalation.classify` and `CallController.escalate` |
| Which numbers may be dialed | Code | `tools.transfer_allowed` (the profile's targets only) |
| "Hold on" pauses the timers; "bye" ends the call | Code | `CallController._on_transcript` |
| What to say, how to phrase it, which question to ask next | The model | prompt rendered from the profile |

The model is told the results of the code's decisions. It is never asked to work out hours or to remember a rule that matters.

## Modules

| File | Role |
|---|---|
| `src/agent.py` | Worker entrypoint, session factory per provider, profile choice, opening |
| `src/business_profile.py` | Profile schema, validation, loader, hours engine, dialed-number lookup |
| `src/prompt.py` | Renders the instructions and the opening line from a profile |
| `src/tools.py` | `CallState`, phone normalisation, verification, transfer, hours and service tools |
| `src/call_control.py` | Silence, hold, goodbye, escalation, call limit, model-error recovery, fallback transfer, call summary |
| `src/keypad.py` | Keypad presses: debounce, menu keys, phone-number entry |
| `src/escalation.py` | Reads what the caller says for a request for a person, anger, confusion, sensitive phrases |
| `src/messages.py` | Local stores for taken messages and handoff records |
| `backend/main.py` | Optional customer lookup and case API |
| `profiles/*.yaml` | One file per business |
| `evals/` | Offline scenario runner and scenarios |
| `tests/` | Offline test suite |

## Per-call state
`CallState` (in `tools.py`) is the session's userdata. It holds the profile, tenant id, verification result, attempts, route, transfer result and reason, hold and silence counters, keypad and message counters, the handoff reason and source, the escalation reason, and the end reason. Tools receive it through the run context. A tool that finds no state treats the call as unverified.

## Multi-tenant
Every call carries a `tenant_id` (default: the profile id). It is in the call summary. Each profile can point to its own caller registry file; a tenant with its own file never queries the shared backend. A customer data store keyed by tenant comes with the action layer (Phase 4).

## Diagrams

### A call, in order
```mermaid
sequenceDiagram
    autonumber
    participant C as Caller
    participant L as LiveKit SIP
    participant W as Worker (agent.py)
    participant P as Profile
    participant V as Verification
    participant M as Speech model
    participant T as Tools
    C->>L: dials a number
    L->>W: room created, worker dispatched
    W->>P: look up profile by dialed number
    P-->>W: profile (or the default)
    W->>V: check caller ID (code, model silent)
    V-->>W: verified or not
    W->>P: open or closed now?
    P-->>W: status and next opening
    W->>M: start with instructions, tools, facts
    M->>C: disclosure, consent, greeting
    loop the conversation
        C->>M: speaks
        M->>T: calls a tool when needed
        T-->>M: result decided by code
        M->>C: replies
    end
    T->>L: transfer (SIP REFER) or hang up
    W->>W: log the call summary
```

### Choosing the business and the opening line
```mermaid
flowchart TD
    A["Dialed number"] --> B{"Matches a profile's numbers?"}
    B -- yes --> C["That profile"]
    B -- no --> D["Profile marked default"]
    C --> E{"Verification required?"}
    D --> E
    E -- yes --> F["Check caller ID in code"]
    E -- no --> G["Skip verification"]
    F --> H{"Open now?"}
    G --> H
    H -- yes --> I["Greeting: verified or unverified"]
    H -- "no: closure" --> J["Closure greeting with the banner"]
    H -- "no: holiday" --> K["Holiday greeting with the name"]
    H -- "no: after hours" --> L["After-hours greeting with the next opening time"]
    I --> M["AI disclosure, consent line, then the greeting"]
    J --> M
    K --> M
    L --> M
```

### Can this caller be transferred?
This is the order of the checks in `tools._transfer`, the one router. A spoken request, a keypad press and an escalation all pass through it, so none can skip a check. Before the request, a handoff record (route, reason, short summary, verified or not) is saved, and the SIP request carries an `X-Handoff-Reason` header. The destination must also be one of the profile's own transfer targets (the allow-list).
```mermaid
flowchart TD
    A["Model calls transfer_call(route)"] --> B{"Route exists in the profile?"}
    B -- no --> X1["unknown_route"]
    B -- yes --> C{"Caller verified, or both attempts used, or profile does not verify?"}
    C -- no --> X2["not_verified"]
    C -- yes --> D{"Is that team open now?"}
    D -- no --> X3["target_closed"]
    D -- yes --> E{"Another transfer running or done?"}
    E -- yes --> X4["already_in_progress"]
    E -- no --> F["Wait for the announcement to finish"]
    F --> G["Send the SIP transfer, with a timeout"]
    G --> H{"Accepted?"}
    H -- yes --> OK["transferred, call ends"]
    H -- no --> X5["error, reason saved in transfer_detail, retry allowed"]
```

### Keypad, speech and escalation share one router
```mermaid
flowchart TD
    S["Spoken request: model calls transfer_call"] --> R["tools._transfer: the router"]
    K["Keypad menu key"] --> KC["Keypad: debounce, SIP caller only, not during a transfer"]
    KC --> CR["CallController.route"]
    CR --> R
    E["Caller asks for a person, is angry, confused twice, or says a sensitive phrase"] --> ES["CallController.escalate"]
    ES --> V{"Verified, or attempts used?"}
    V -- no --> W["Wait: tell the model to finish verification, then connect"]
    W --> ES
    V -- yes --> O{"Target open?"}
    O -- no --> AH["After-hours target if open, else tell the caller no one is available"]
    O -- yes --> CR
    AH --> CR
    R --> H["Save handoff record, then SIP transfer with reason header"]
```
A digit means a phone-number entry while the business still has to verify the caller and `keypad.number_entry` is on; otherwise it is a menu key.

### Silence, hold and goodbye
```mermaid
stateDiagram-v2
    [*] --> Talking
    Talking --> Quiet: caller silent for the timeout
    Quiet --> CheckIn: reprompt, "still there?"
    CheckIn --> Talking: caller speaks
    CheckIn --> Ended: still silent after the last reprompt
    Talking --> OnHold: caller says "hold on"
    OnHold --> Talking: caller speaks again
    OnHold --> Quiet: hold time runs out
    Talking --> Leaving: caller says "bye" or "that's all"
    Leaving --> Talking: caller keeps talking
    Leaving --> Ended: assistant finishes its closing
    Talking --> Ended: call-length limit, model fallback, transfer
    Ended --> [*]
```

### When the speech model misbehaves
```mermaid
flowchart TD
    A["Model error"] --> B{"Recoverable?"}
    B -- no --> C["Session closes"]
    C --> F["Fallback: transfer to the profile's fallback team"]
    B -- yes --> D{"Model already speaking or thinking, or the caller already got an answer?"}
    D -- yes --> E["Do nothing"]
    D -- no --> G{"Retries left?"}
    G -- yes --> H["Say a short filler and ask the model to answer again"]
    G -- no --> F
    F --> I{"Fallback team open?"}
    I -- yes --> J["Transfer"]
    I -- "no" --> K{"After-hours route open?"}
    K -- yes --> J
    K -- no --> L["Hang up"]
    J --> M{"Transfer worked?"}
    M -- no --> L
```

### Which file does what
```mermaid
flowchart LR
    Y["profiles/*.yaml"] --> BP["business_profile.py: schema, hours, lookup"]
    BP --> PR["prompt.py: instructions and opening"]
    BP --> TL["tools.py: state, verification, transfer, hours, services"]
    BP --> CC["call_control.py: silence, hold, goodbye, fallback, summary"]
    PR --> AG["agent.py: entrypoint and sessions"]
    TL --> AG
    CC --> AG
    AG --> LK["LiveKit and the speech model"]
    TL --> BE["backend/main.py: customer lookup and cases"]
    EV["evals/runner.py and tests/"] -.-> TL
    EV -.-> CC
    EV -.-> BP
```

## Audio path and its settings

Caller audio goes SIP trunk, LiveKit room, optional noise cancellation, then the speech model. Echo is not handled by us on phone calls: carriers and the caller's phone already cancel it.

| Setting | Where | Today | Planned |
|---|---|---|---|
| Noise cancellation | `NOISE_CANCELLATION` in `build_room_options` | `NOISE_MODEL`: `bvc` (default), `bvc_telephony`, `nc` or `off`; the choice is logged at start (1.24) | Pick the default after comparing on real calls. `env.example` says BVC needs LiveKit Cloud; not checked on a self-hosted server |
| Turn-taking | `turns` in the profile, passed as `turn_handling` | Interruption length and words, plus optional per-model sensitivity: OpenAI eagerness, Gemini start, end and pause, Nova turn detection (1.25). `agent.turn_options` turns them into model arguments; empty keeps the provider default | Choose values per business after live calls |
| Interruption of the greeting | `protect_opening` | Greeting cannot be interrupted; caller speech during it is kept | Unchanged |

## Planned changes from the second research pass

Sources and licences are in [BETTER_IMPLEMENTATIONS](../07-research/BETTER_IMPLEMENTATIONS.md); the rule is in [0005](decisions/0005-use-the-framework-before-our-own-code.md).
- **Ending a call.** Today code detects an English goodbye. Planned: the framework's `EndCallTool` lets the model end the call in any language, and our guard still refuses it during a transfer or a hold and still writes the summary (20.26). The decision table above does not change: code still decides whether the call may end.
- **Slow tools.** Built for the caller-number lookup: `tools.slow_step` wraps it in the framework's `RunContext.with_filler` and says one short line after `limits.filler_delay_s`. Later slow steps reuse it (17.9).
- **Keypad.** Digit entry uses `GetDtmfTask` (2.4).
- **Calendar.** A `Calendar` interface with a fake for tests and a Google implementation; availability rules from `freeBusy`, lead time, step, buffer and maximum days; tokens encrypted at rest (17.2, 3.15). Every booking still goes through the action layer (Phase 4).
- **Model failover.** A second speech model can be tried before a human handoff, through the framework's fallback adapter (1.13).

## What is not built yet
Warm transfer, transfer-then-resume, hold music, presence-aware and VIP routing, voicemail transcription (the rest of Phase 2), knowledge and conversation intelligence (3), the action layer and connectors (4), booking (5). See `notes/03-plan/BUILD_PLAN.md`.

## Related
[PROFILES](PROFILES.md) (the file that drives all of this) · [RUNBOOK](../05-operations/RUNBOOK.md) (running and debugging it) · [PROGRESS](../03-plan/PROGRESS.md) (what is built) · [BUILD_PLAN](../03-plan/BUILD_PLAN.md) (what comes next) · [0001](decisions/0001-profiles-are-yaml-data.md) · [0002](decisions/0002-code-decides-the-model-speaks.md) · [0003](decisions/0003-phone-numbers-are-e164.md) · [0004](decisions/0004-hold-and-goodbye-are-handled-in-code.md) · [DESIGN_INDEX](DESIGN_INDEX.md)
