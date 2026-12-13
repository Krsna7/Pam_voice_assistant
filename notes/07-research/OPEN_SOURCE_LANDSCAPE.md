---
tags: [research, open-source]
---

# Open-source voice agent platforms and IVR projects: field notes

Written for: the maintainers of this voice-agent project, to decide what to borrow and what to avoid.

Research date: 2026-12-12. I cloned each repo (shallow) and read its README, docs and the source files named below. I did not run any of them. Stars, licences and push dates come from the GitHub API on the same day. Statements marked **(not checked)** are things I could not confirm from the code.

## 1. At a glance

| Project | Kind | Language | Licence | Stars | Telephony path | IVR / DTMF | Transfer |
|---|---|---|---|---|---|---|---|
| [dograh-hq/dograh](https://github.com/dograh-hq/dograh) | Full platform with UI | Python (FastAPI, Pipecat fork) + Next.js | BSD-2 | 6.4k | Twilio, Vonage, Telnyx, Plivo, Vobiz, Cloudonix, Exotel, WhatsApp, Asterisk ARI | Workflow graph; DTMF only in the `dial` provider and Asterisk code | Phone/SIP target or another Dograh agent |
| [PatterAI/Patter](https://github.com/PatterAI/Patter) | SDK (Python and TypeScript) | Python, TS | MIT | 1.1k | Twilio, Telnyx, Plivo (media-stream webhooks) | `services/ivr.py` auto-navigates outbound IVRs | Built-in `transfer_call` tool |
| [bolna-ai/bolna](https://github.com/bolna-ai/bolna) | Orchestration library | Python | MIT | 852 | Twilio, Plivo (own telephony servers) | `input_handlers/dtmf.py`, graph agent | **(not checked)** |
| [kirklandsig/AIReceptionist](https://github.com/kirklandsig/AIReceptionist) | Single-purpose app | Python on LiveKit Agents | AGPL-3.0 | 188 | LiveKit SIP (Twilio or Telnyx trunk) | Config-driven DTMF menu plus keypad capture | `transfer_call` tool |
| [g-mr/SmartCall](https://github.com/g-mr/SmartCall) | Call-centre system | Java 21 / Spring Boot + Python agent | Apache-2.0 | 31 | Asterisk SIP + LiveKit | IVR designer is commercial-only | Transfer API to Asterisk queues |
| [vobiz-ai/Vobiz-Livekit-IVR-DTMF-Example](https://github.com/vobiz-ai/Vobiz-Livekit-IVR-DTMF-Example) | Example (1 file) | Python on LiveKit Agents | MIT | ~0 | LiveKit SIP (Vobiz trunk) | Multi-level menu, DTMF and speech | None (prints "connecting you") |
| [wiringai/mod_earshot](https://github.com/wiringai/mod_earshot) | FreeSWITCH module | C | MIT | 75 | FreeSWITCH owns the call | Agent-driven DTMF, hold, bridge | Agent commands over a control channel |
| [AgentLineHQ/AgentLine](https://github.com/AgentLineHQ/AgentLine) | Phone API for LLM agents | Python (FastAPI) | MIT | 66 | SignalWire, Twilio, Plivo, Telnyx | Sends DTMF to navigate IVRs | **(not checked)** |

Closest to this project: **AIReceptionist** (same LiveKit + OpenAI Realtime + SIP stack) and the **Vobiz IVR example** (same LiveKit Agents API). Biggest and most complete: **Dograh**.

## 2. Dograh

**What it is.** A self-hosted alternative to Vapi and Retell. A web UI builds conversation graphs, runs test calls in the browser, places campaigns of outbound calls, and stores transcripts, recordings and costs.

**Stack** (from `docker-compose.yaml`): Postgres with pgvector, Redis, MinIO, nginx, coturn (WebRTC TURN), a `cloudflared` quick tunnel, the API and the UI. The API is FastAPI in `api/`. The voice runtime is in `api/services/pipecat/` and builds on a vendored `pipecat/` directory.

**How a call flows.** Described in `docs/core-concepts/how-dograh-works.mdx`. The telephony provider streams audio to the API, then STT, the LLM with the active node's prompt, TTS, and audio back. Post-call work extracts data, fires webhooks and saves the run. The engine is `api/services/workflow/pipecat_engine.py` (2,651 lines).

**Conversation model.** A workflow is a directed graph. Node types: `startCall`, `agentNode`, `globalNode`, `endCall`, `trigger`, `webhook`, `qa`. An edge carries a natural-language condition that the LLM judges, plus an optional `transition_speech`. Every edit saves a new version. This is an LLM-judged graph, not a deterministic IVR tree.

**Telephony.** `api/services/telephony/` defines an abstract `TelephonyProvider` (`initiate_call`, `get_call_status`, `verify_webhook_signature`, `get_webhook_response`, ...). Provider packages live under `providers/`. Credentials are stored per organization in the database. Inbound and outbound share one configuration.

**Transfer.** `docs/voice-agent/tools/call-transfer.mdx`: works on Twilio, Telnyx, Cloudonix and Asterisk ARI, not on web calls. The destination can be static, chosen by ordered context rules, templated, or resolved by calling your HTTP endpoint at transfer time. The caller hears hold music while the target leg dials. An optional spoken introduction (Twilio and Cloudonix only, 25 words, 8 s preparation budget) briefs the receiving person. A second tool hands a live call to another Dograh agent with the conversation history.

**Operations.**
- Scaling (`docs/deployment/scaling.mdx`): N uvicorn processes behind nginx `least_conn`. Chosen over `uvicorn --workers` because long-lived WebSockets stick to one pre-fork worker. Budget 300–500 MB per worker.
- Campaigns (`api/services/campaign/`): orchestrator, retry, circuit breaker, rate limiter, concurrency limits, traffic split.
- Cross-worker state goes through Redis pub/sub (`WorkerSyncManager`).
- QA node: an LLM tags each call segment with labels such as `DEAD_AIR`, `ASSISTANT_IN_LOOP`, `USER_FRUSTRATED`, `USER_DETECTS_AI`.
- MCP server: coding agents can create and edit workflows.
- SDKs: Python and Node.

**Caveats.**
- The README says anonymous telemetry is on unless `ENABLE_TELEMETRY=false`.
- The quickstart opens a public `trycloudflare.com` tunnel to the API and leaves signup enabled. Close signup with `ENABLE_SIGNUP=false` after creating your account.
- It is a large system (about 2,150 files, 80 MB). It does not fit if you want to keep your hard rules (attempt caps, transfer gating) in code.
- DTMF input handling shows up only in `providers/dial/serializers.py` and `ari_manager.py`. The tool category list says `NATIVE # (future: dtmf_input)`. So a "press 1 for sales" menu is not a first-class feature.

**Good fit:** teams who want a UI, campaigns and reporting out of the box. **Poor fit:** a tight, auditable IVR with deterministic rules.

## 3. Patter

**What it is.** An SDK ("give your AI agent a phone number") with Python and TypeScript at feature parity. You call `Patter(carrier=Twilio(), ...)`, `phone.agent(...)`, `phone.serve(agent, tunnel=True)`.

**Modes.** Realtime engine (OpenAI Realtime, ElevenLabs ConvAI, xAI; Gemini Live and Ultravox exist under `providers/`), Pipeline (pick STT, LLM, TTS separately), and Hybrid. Provider lists in the README: LLM (OpenAI, Anthropic, Gemini, Groq, Cerebras), STT (Deepgram, AssemblyAI, Cartesia, Soniox, Speechmatics, Whisper, Fish), TTS (ElevenLabs, OpenAI, Cartesia, LMNT, Rime, Telnyx, Fish), carriers (Twilio, Telnyx, Plivo).

**Code layout** (`libraries/python/getpatter/`): `carriers/`, `telephony/`, `engines/`, `providers/`, `services/` (barge-in strategies, fallback provider, `ivr.py`, sentence chunker, compaction), `tools/` (tool executor, MCP client, circuit breaker, skills, consult), `audio/` (AEC, AGC, mixer, recorder), `dashboard/`, `evals/`, `observability/` (OpenTelemetry).

**IVR.** `services/ivr.py` is for the outbound direction: it hears an IVR, sends DTMF through `CallControl.send_dtmf`, detects loops with a TF-IDF cosine-similarity detector, and handles combined silence with a debounced timer. It needs the optional `getpatter[ivr]` extra.

**Production features.**
- LLM fallback chain: switches provider mid-call.
- Guardrails: applied to LLM output.
- Built-in `transfer_call` and `end_call` tools, reserved so user tools cannot shadow them.
- Webhook signature checks per carrier: Twilio HMAC-SHA1, Telnyx Ed25519, Plivo V3.
- `ssrf.py`: guards webhook tools against SSRF.
- `evals/`: assertions and an LLM judge, to test agents from a terminal.
- Test mode: simulate a whole call without a phone.
- Dashboard with cost and latency.

**Caveats.**
- It uses carrier media streams. It has no LiveKit/SIP-trunk path, so LiveKit's SIP REFER transfer isn't what its `transfer_call` uses.
- `stream_handler.py` is 9,005 lines, `server.py` 2,622, `client.py` 3,170. Hard to audit.
- Anonymous opt-out telemetry (`PATTER_TELEMETRY_DISABLED=1` or `DO_NOT_TRACK=1`).
- A "skills" layer targets AI coding agents (`npx skills add patterai/skills`).

**Good fit:** quick start across several carriers and engines with tool calling, evals and a dashboard. **Take from it:** the LLM fallback chain, the loop detector in `ivr.py`, SSRF guard, and the eval harness.

## 4. Bolna

**What it is.** The open-source orchestration core behind a hosted product. The README says the hosted APIs and UI are closed source, and it says "We are actively looking for maintainers."

**Architecture.** Voice conversations are orchestrated over WebSockets with ASR, LLM and TTS providers. `bolna/agent_manager/task_manager.py` is 11,258 lines and owns the call loop. Other parts: `interruption_manager.py`, `voicemail_handler.py`, `agent_types/` (simple, contextual, graph, knowledge base, extraction, summarisation, webhook), `s2s/` (OpenAI Realtime and Gemini Live), `lid/` (language ID: Sarvam, Soniox), `llms/` (OpenAI, Azure, Bedrock, Gemini, LiteLLM, with fallback and routing).

**IVR-relevant pieces.**
- `input_handlers/dtmf.py`: `DtmfAccumulator` collects digits and submits on `#` or after an inter-digit timeout (default 3 s, `DTMF_INTERDIGIT_TIMEOUT_S`), dropping any non-DTMF characters.
- `agent_types/graph_agent.py` and `GraphNode` / `GraphEdge` models: a graph with expression-evaluated edge conditions (`expression_evaluator.py`), not only LLM-judged ones.
- `voicemail_handler.py`: LLM-based voicemail detection with a check interval (default 7 s).

**Local setup.** Four containers: a Twilio or Plivo telephony web server, the Bolna server, ngrok and Redis. Agents are created over `/agent` REST endpoints and a `/chat/v1/{agent_id}` WebSocket (`local_setup/quickstart_server.py`).

**Caveats.**
- Telephony support documented in the README is Twilio and Plivo; Exotel and Vonage are "coming soon".
- Transfer is a **webhook**: the `transfer_call` tool POSTs to a `/process_transfer` backend (the URL comes from the tool config or `CALL_TRANSFER_WEBHOOK_URL`). That backend, not this repo, does the carrier work. The repo ships no SIP REFER code (see section 15).
- Maintainer search is a continuity risk.

**Take from it:** the DTMF accumulator and expression-based graph edges.

## 5. AIReceptionist (closest to this project)

**What it is.** A self-hosted AI receptionist on **LiveKit Agents + OpenAI Realtime + SIP**, configured with one YAML file per business. One process can serve several businesses, chosen by the dispatched job's metadata.

**Layout** (`documentation/architecture.md`): `agent.py` (2,740 lines), `config.py` (Pydantic v2, YAML with env-var interpolation), `lifecycle.py` (per-call metadata, close-event fan-out), `booking/` (Google Calendar), `messaging/` (file, email, webhook channels with retry), `email/` (SMTP and Resend), `intakes/`, `recording/` (LiveKit Egress, local or S3), `transcript/`, `retention/` (sweeper).

**Tools exposed to the model:** `lookup_faq`, `transfer_call`, `take_message`, `get_business_hours`, `check_availability`, `book_appointment`, `record_intake_answer`, `finalize_intake`, `await_keypad_entry`, `send_info_packet`, `end_call`.

**Patterns worth copying.**
- **Safety nets outside the model.** Silence timeout, an optional wall-clock silence fallback for trunks that send comfort noise, a max-duration cap and an "unproductive turns" counter all end the call without relying on the LLM. This is the same idea as your `CallController`.
- **DTMF in two modes.** With a keypad buffer armed (intake capture), digits accumulate: `#` or a fixed length submits, `*` clears. Otherwise a menu mode maps digits to actions (transfer, take_message, end_call, repeat_menu) from YAML, with debouncing and in-flight repeat suppression. Listener: the room's `sip_dtmf_received` event.
- **Durable-before-confirm.** `take_message` writes the file channel synchronously and sends email and webhook in the background, so a durable copy exists before the agent says "message saved". Failures land in a `.failures/` directory.
- **Consent preamble** spoken before the greeting and captured in the recording.
- **One consolidated staff email per call**, with an AI summary generated under a 20 s wall-clock cap that never blocks delivery.
- **Phone-number discovery**: reads `sip.phoneNumber`, falling back to `sip.fromUser`, `sip.from` and the `sip_<digits>` identity (compare your `caller_numbers`).

**Caveats.**
- **AGPL-3.0.** Copying code into a non-AGPL product is a licence problem; learn the patterns, don't paste the code.
- README banner: OpenAI sunset the Realtime Beta on 2026-06-03, and the GA API needs a standard `sk-` key. ChatGPT/Codex OAuth no longer authenticates Realtime, and the symptom is a connected call with silence.
- "Active development, expect breaking changes."
- OpenAI Realtime only.

## 6. SmartCall

**What it is.** A Java 21 / Spring Boot 3.5 AI call-centre system with Asterisk 22 for call control and LiveKit Agents (Python) for realtime audio. README text is Chinese with an English version (`README.en.md`).

**Modules:** `smart-voice-realtime` (embeddable Spring Boot starter), `smart-voice-asterisk`, `smart-voice-agent` (Python agent), `smart-demo`, plus `script/docker-compose.yml`.

**Claims** (`benchmark/README.md`, scripts included): SIP setup (INVITE to 200) about 10 ms, and 100 calls at 20 cps with zero failures. The "p50 777 ms" figure in the README is **not** a full reply latency: the benchmark file says it covers only SIP setup + ASR finalisation + first TTS packet, with a pre-generated first sentence, and excludes the LLM and RTP media. The SIP load test was run against a simulated Asterisk extension in Docker Desktop on Windows. I did not reproduce any of it.

**Scope.** The open-source edition is headless (config and API only). The admin UI, drag-and-drop IVR editor, batch outbound campaigns and agent workstation are in a paid edition. Features: barge-in with false-interruption recovery, optional echo cancellation, optional target-speaker extraction (registers the caller's voiceprint and ignores bystanders), per-call model and prompt overrides, tool calls, transfer to queues with the option to resume the AI afterwards.

**Take from it:** the published benchmark method and the transfer-then-resume idea. **Caveat:** small community (31 stars); IVR flow design is intentionally left to you.

## 7. Vobiz LiveKit IVR example

A single 300-line `agent.py` on LiveKit Agents (Deepgram STT, GPT-4o-mini, OpenAI TTS, Silero VAD, BVC Telephony noise cancellation).

**Design.** A two-level menu (Sales, Billing, Support with Hardware/Software sub-menu, 0 to repeat). Key and voice go through **one function**, `_handle_digit(digit, state, session, ctx)`. The `sip_dtmf_received` event calls it directly; a speech choice goes through an LLM tool `route_choice(digit)` that calls the same function. This keeps keypad and voice paths from diverging. It also has `send_dtmf(digits)` to press keys on an upstream IVR (150 ms between tones) and a commented-out `ivr_detection=True` option on `AgentSession`.

**Gaps.**
- Routing is a stub: it says "Connecting you to Sales" but does no SIP transfer.
- No DTMF debouncing or multi-digit input.
- No verification, no silence handling, no tests.
- It uses a mutable list (`session_ref`) to pass the session into the tools.

**Take from it:** the single router for key and voice. Use your existing `sip_transfer` for the missing last step.

## 8. mod_earshot

A C module for **FreeSWITCH** (1.10 and 1.11) that streams call audio to an agent over WebSocket and plays the agent's audio back, full duplex. It is not a platform; it is the audio bridge for people who already run FreeSWITCH.

**Features** (README, `FEATURES.md`): ten protocol adapters (`native`, `twilio`, `openai`, `deepgram`, `vapi`, `elevenlabs`, `gemini`, `pipecat`, `assemblyai`, `cartesia`), module-side VAD endpointing and barge-in (off by default), an opt-in agent command channel (`commands=play,hangup`) for transfer, hangup, DTMF, record, hold, bridge and setvar with argument validation, PCI masking (mutes audio and redacts DTMF during card entry), multi-stream fan-out and latency metrics. About 4,900 lines of C in `src/`.

**Its own guidance** (`docs/WHEN-TO-USE.md`): if you have no FreeSWITCH and the agent is OpenAI Realtime, point a SIP trunk straight at OpenAI; if it is a Pipecat pipeline, use Pipecat's SIP transport (1.17+); if you want someone else to run telephony, use a hosted platform. Use Earshot when FreeSWITCH already owns the call (IVR, queues, human agents, recording). Its facts were checked in November 2026 against the sources it cites; I did not re-check them.

**Relevance here:** only if you move your telephony core to FreeSWITCH. The PCI-masking and "way out when the agent fails" ideas apply to any stack.

## 9. AgentLine

A FastAPI "phone API for AI agents": REST and MCP tools to create agents, buy numbers, place outbound calls, read transcripts and SMS, and push live context into a call.

**Notable points.**
- Carriers are pluggable and can run side by side: SignalWire, Twilio, Plivo, Telnyx, or `module:Class`. `TELEPHONY_ROUTES` picks a carrier per country or number type, and failover tries the next carrier if buying a number fails.
- Voice runtime is pluggable: built-in (Deepgram + GPT-4o + Cartesia), LiveKit, Pipecat, or your own class.
- Real DTMF audio for outbound IVR navigation and voicemail.
- Semantic end-of-turn detection with fast barge-in.
- "Owner task mode": calls from a registered number capture instructions to run after hangup.
- Persistent WebSocket relay with ACK and replay.

**Caveat:** inbound IVR menus and transfers were not examined. **(not checked)**

## 10. Cross-cutting comparison

| Concern | Dograh | Patter | Bolna | AIReceptionist | Vobiz example |
|---|---|---|---|---|---|
| Deterministic rules in code | Mostly LLM-judged edges | Tool-level | Expression edges | Yes (idle caps, DTMF map) | Yes (digit router) |
| Silence / max-duration control | Not examined | Not examined | Interruption manager | Yes, several layers | None |
| Model-failure fallback | LLM fallback | LLM fallback chain | LLM fallback | Not examined | None |
| Caller verification | Pre-call data fetch | Dynamic variables from CRM | Not examined | Phone from SIP attrs (no allowlist) | None |
| Call summary / analytics | Run record, QA node | Dashboard, OTel | Usage rows | One email with AI summary | None |
| Tests | Large suite | Python and TS suites | Many unit tests | Many unit tests | None |

## 11. What this project could borrow

Ordered by value for a production IVR on the current LiveKit stack:

1. **DTMF input** (Vobiz, AIReceptionist, Bolna). Listen for `sip_dtmf_received`. Route through one function shared with the voice path. Add debounce, an inter-digit timeout and a `#` terminator for multi-digit entry. Today the agent is voice-only.
2. **Outbound-IVR loop detection** (Patter `services/ivr.py`). Only useful if you ever call into other IVRs.
3. **LLM or model fallback chain** (Patter, Bolna). You already fall back to a TSO transfer; a second model before that would cut transfers caused by provider errors.
4. **Durable-before-confirm and a failures directory** (AIReceptionist) for any side effect the agent promises, such as case creation via `POST /cases`.
5. **Call-end artifacts**: transcript, recording consent preamble, one summary per call (AIReceptionist). Check recording and consent rules for your jurisdictions before copying.
6. **Evals and test mode** (Patter): scripted conversations scored by assertions or an LLM judge, to catch prompt regressions across the four providers.
7. **QA tagging** (Dograh): the label set (`DEAD_AIR`, `ASSISTANT_IN_LOOP`, `HEARING_ISSUES`, ...) is a ready checklist for post-call review.
8. **Published latency benchmark** (SmartCall): script a load test so provider A/B comparisons rest on numbers.

## 12. What not to copy

- AIReceptionist code (AGPL-3.0).
- Dograh's LLM-judged graph edges for the verification and routing rows. Your tools enforce attempt caps and refuse transfers until verified, and that guarantee would be lost.
- Single-file megafiles (Bolna `task_manager.py`, Patter `stream_handler.py`) as a structure.
- Default telemetry or public tunnels from quickstarts in a production deployment.

## 13. Decision guide

| If you want... | Choose |
|---|---|
| A UI, campaigns and reporting without writing code | Dograh |
| One SDK across several carriers and engines | Patter |
| Phone numbers for LLM agents through REST or MCP | AgentLine |
| A tight, auditable IVR on LiveKit with your own rules | Keep this project; borrow the patterns above |
| Telephony inside an existing FreeSWITCH | mod_earshot |
| A Java/Asterisk call centre | SmartCall |

## 14. Method and limits

- Read: each README; Dograh `docs/` (concepts, telephony, transfer, scaling), `api/services/telephony`, `workflow`, `campaign` listings and `README`/`AGENTS.md` files; Patter `docs/concepts.mdx`, `docs/python-sdk` listing and `services/ivr.py`; Bolna `bolna/` listing, `input_handlers/dtmf.py`, voicemail and graph agent headers, `models.py` class list; AIReceptionist `documentation/architecture.md` and `function-tools-reference.md`; SmartCall README and benchmark table; Vobiz `agent.py` in full; mod_earshot README and `WHEN-TO-USE.md`; AgentLine README.
- Not read in full: the multi-thousand-line engines (`pipecat_engine.py`, `stream_handler.py`, `task_manager.py`, `agent.py` in AIReceptionist), provider-specific code and test suites. Behaviour claims about those files come from docs and headers.
- Nothing was installed or executed; no keys or numbers were used.

## 15. Deep dive: what the source code actually does

Added after a second, deeper read of the engine files. Line numbers refer to the cloned repos as of 2026-12-12.

### 15.1 Dograh: engine internals
- **Node transitions are LLM tool calls.** `_create_transition_func` (`pipecat_engine.py:472`) registers one function per edge. When the model calls it, the engine (1) runs variable extraction for the node being left, (2) queues the transition speech (text or a pre-recorded audio clip) with the user muted, (3) switches the node, (4) if the target is an end node, mutes the pipeline, waits for the closing speech to finish playing, then ends the call. So routing is model-chosen, not code-enforced.
- **Call ending is ordered and idempotent** (`_end_call`, line 1642). A `_call_disposed` flag stops double-ending. Order: close opening, cancel prewarm tasks, cancel speech playback, mute, flush greeting, cancel tools, invalidate any in-flight transfer, finish tool calls. The *status* ("user_hangup", "end_call", ...) is recorded mechanically and "is never generated by an LLM"; a separate *disposition* (business outcome) is extracted by an LLM only when none was recorded. This split is worth copying.
- **Transfer is a state machine** (`agent_transfer.py`): phases IDLE, ANNOUNCING, PREPARING, COMMITTING, OPENING, with a 20 s prepare timeout, 5 s activation timeout and a minimum 1.2 s hold. The target agent is prepared privately, then committed in one synchronous step.
- **Answer classification** (`answer_classification.py`): conservative multi-language regexes sort the other end into `CONVERSATION`, `VOICEMAIL`, `NO_MESSAGE`, `SCREENER`, `SCREENING_WAIT`, `IVR` and `UNKNOWN`, with a stated precedence. The file's own comment says to evaluate patterns per carrier before rollout. `api/voicemail_handling.md` describes the intended behavior: voicemail leaves a message and hangs up; a call screener gets a configured intro and the agent waits until a person actually answers.
- **Concurrency and campaigns.** `CallConcurrencyService` hands out per-organization call slots (limit in the DB, default from a constant) and raises `CallConcurrencyLimitError` when full. The campaign circuit breaker pauses a campaign on provider HTTP 401/402/403 or a high pipeline failure rate, using Redis sorted sets as sliding windows keyed by run ID so duplicates cannot skew the ratio.
- **LLM fallback** (`fallback_llm.py`): a "bounded race" between text LLM services, with per-condition rules.
- **Inbound routing key** is `(provider, account id, normalized number)`. No database constraint spans it, so a shared guard (`inbound_routing.py`) must be called by every write path. The module docstring says so.
- **Webhooks:** retried with exponential backoff up to 5 attempts on timeouts, 408, 425, 429 and 5xx; other responses stop delivery.
- **Tests:** about 400 Python test files under `api/tests`, including answer-supervisor, transfer and handoff suites.

### 15.2 Patter: security and call-control internals
- **`transfer_call` supports `cold` and `warm`** (`stream_handler.py:355`). Warm puts the caller on hold, dials the human, announces a summary to them, then bridges. An invalid `mode` is rejected rather than coerced, "so a hallucinated mode cannot trigger an unintended blind redirect".
- **Transfer destination policy.** The number is chosen by the model, so the handler validates E.164 first, then applies an allow-list of numbers or prefixes (`transfer_allowed_numbers`, `transfer_allowed_prefixes`), because a caller could steer the model by prompt injection toward a premium-rate number. A rejected transfer returns a structured `{"status": "rejected"}` to the model. This is the most relevant safeguard for this project: our `transfer_to_*` tools take no model-chosen number, so we already avoid the risk, but a future `transfer_to(number)` tool would need it.
- **SSRF guard** (`ssrf.py`) folds decimal, octal, hex and short IPv4 spellings and IPv4-mapped IPv6 before range checks, including the `169.254.169.254` cloud metadata address. Tool webhooks and the server share one implementation because the two had drifted apart.
- **Tool circuit breaker:** opens after 5 consecutive failures, 30 s cooldown, then a half-open probe; the model receives `{"error":..., "fallback": True}` so it can recover.
- **Barge-in strategies:** by default any VAD speech start cancels the agent. Opt-in strategies are consulted on each transcript while the barge-in is pending; if none confirm within a timeout, the agent resumes. Aimed at PSTN false positives from breath, cough and "uh-huh".
- **Outbound IVR navigation (`services/ivr.py`):** `TfidfLoopDetector` compares the newest transcript chunk with its immediate predecessor only. A code comment explains why: comparing against any earlier chunk made an ordinary two-question IVR (A, B, A, B) look like a loop. Needs `scikit-learn` and `numpy` via the `ivr` extra.
- **Evals:** scripted turns run through the real call loop, with fluent assertions (`expect(result).tool_called("book_table", args_subset=...)`) and an LLM judge.
- **Tests:** 73 test files, including `security/` (hardening, stream auth) and `soak/`.

### 15.3 Bolna: call loop internals
- `task_manager.py` has about 280 methods in one class. The call loop includes: end-of-conversation processing, hangup checks, LLM retry and health reporting, TTS fallbacks, transcriber fallbacks, history syncing after interruptions (what the caller actually heard versus what was generated), and a language-switch path.
- **Transfer de-duplication.** A code comment documents a real bug: during a transfer the bot's media leg can stay connected, the caller keeps saying "hello?", fresh LLM turns re-emit `transfer_call`, and the transfer fired repeatedly until the call dropped. The fix is a `has_transfer` flag plus recording the tool result in history ("Wait silently... do not transfer again"). Text chats refuse transfer once and tell the model not to retry. **Relevance:** our `sip_transfer` path should also be safe against a second tool call arriving while `state.transferring` is true.
- **Transfer is a webhook** to `/process_transfer`, with `transfer_start` / `transfer_end` events recorded. A "trunk" call type routes through a different backend path.
- **Interruption manager** keeps per-event records, talk-to-listen ratio, longest agent monologue, and a configurable minimum word count (default 3) plus an "accidental interruption phrases" list.
- **Voicemail detection** is a separate LLM call (default model `gpt-4.1-mini`, env `VOICEMAIL_DETECTION_LLM`) on the caller transcript, only inside a time window, rate-limited between interim checks, ignoring very short fragments. On a positive result it hangs up with reason `VOICEMAIL_DETECTED`. The prompt matches approximate phrasing and cut-off fragments.
- **DTMF:** the telephony input handler turns `dtmf` packets into digits; a `DtmfAccumulator` submits on `#` or after the inter-digit timeout. Digits go into a queue the task manager consumes when `dtmf_enabled`.

### 15.4 AIReceptionist: the most reusable patterns for this stack
- **DTMF is deterministic and does not go through the LLM** (`_dispatch_dtmf_event`, `agent.py:1061`). Order of checks: ignore events from participants other than the SIP caller; if a keypad capture is armed, feed the digit to it; look up the digit in the configured map (log `unmapped` otherwise); debounce repeats of the same digit; drop presses while another action is in flight; record a `pending` event; call `session.interrupt()`; speak a fixed acknowledgment; run the action; record `executed` or `failed`. Every outcome becomes a lifecycle record. Transfer failures fall back to taking a message.
- **One transfer function for tool and keypad paths** (`_execute_transfer`). It returns a structured `TransferResult` with distinct statuses: `transferred`, `intake_only_refused`, `department_not_found`, `sip_api_failed`. The SIP call has a timeout (`asyncio.wait_for`). Routing targets come from config, not from the model.
- **Realtime error recovery** (`_RealtimeRecovery`): on a recoverable realtime error it says a short filler ("One moment.") with `add_to_chat_ctx=False`, waits 0.8 s, and re-triggers `generate_reply()`. A per-call cap stops infinite loops and an in-flight flag collapses bursts of errors into one recovery. The comment explains the filler is kept out of context because a speech-to-speech model re-sends the whole context each turn and would re-bill it.
- **Tool contract check at startup of each call** (`_verify_tool_contract`) and an explicit refresh of the realtime tool registry after `session.start()`.
- **Process safety:** a generation watchdog thread makes stale local `dev` workers exit after a restart so they do not take later calls.
- **Tests:** about 16 test files covering DTMF, transfer, end-call, lifecycle, messages and config.

### 15.5 SmartCall: session state machine
- Java side `SessionPhase` is a CAS-based single-value state machine: `CONVERSING`, `TRANSFER_ANNOUNCING`, `TRANSFERRING`, `RESUMING`, `RECONNECTING`, `CLOSING`, `TERMINATED`. The doc comment says hangup and transfer are mutually exclusive by construction. During `TRANSFERRING` the model's terminate callbacks are ignored.
- `RealtimeIdleMonitor` only produces a heartbeat every 500 ms; all silence, prompting and hangup decisions run on one single-threaded control loop. This avoids races between timers and events.
- `RECONNECTING` keeps the phone leg and media stream up while the model connection is rebuilt. After a queue transfer ends, `RESUMING` rebuilds the media stream and the model connection so the AI can take the caller back.
- The Python agent (`smart-voice-agent/apps`, about 10,000 lines) wraps ASR/LLM/TTS adapters for Chinese vendors (Aliyun, DashScope, Doubao, DeepSeek) plus OpenAI-compatible endpoints, with echo cancellation, a candidate gate for interruptions, and AudioSocket I/O with Asterisk.
- 309 Java files in total.

### 15.6 AgentLine: deterministic safety net around the LLM
- `voice/ivr.py` documents two observed LLM failures when calling out: it treats a voicemail greeting as a menu and presses 0, and on a mailbox menu it keeps pressing a key that was never offered. The module classifies each utterance, extracts the keys actually spoken ("press 1", "dial 0", spelled-out digits), and corrects or skips the model's choice. Its voicemail regex deliberately avoids a bare "not available" so a live person saying "I'm not available Tuesday" stays live.
- `voice/turn_taking.py`: semantic end-of-turn. STT endpointing proposes an end; a lexical heuristic (trailing conjunction means incomplete, a question means complete) or an LLM estimates the probability the caller is done; the extra wait scales from 0 s (P at least 0.75) to 1.1 s, 0.25 or lower waits long, 0.55 s when no classifier is available. The reply is generated speculatively during that wait.
- Carrier and voice runtime are swappable behind small interfaces; `providers/router.py` handles per-country routing and failover when buying numbers. The built-in pipeline is a 1,640-line file.

### 15.7 mod_earshot: engineering details
- Media-bug callback must never block; all socket I/O is on a per-stream WebSocket thread; teardown converges on one path to avoid double-free.
- The command channel is not trusted just because it has an action allow-list. `es_cmdguard` rejects the `app::args` exec form, inline dialplan, `..` path traversal and `execute_on_` / `api_on_` variables. The per-action allow-list (`commands=play,hangup`) is off by default.
- PCI masking: during a masking window the caller's audio is muted and DTMF is redacted before reaching the agent.
- Unit tests cover codecs, protobuf, command guard, fuzzing, reconnect and timeouts, plus live and mTLS test directories. Memory budget is documented at roughly 3 to 3.4 MB per concurrent session.

## 16. Concrete lessons for this project (from the code, not the READMEs)
1. **Guard against a second transfer.** Bolna's duplicate-transfer loop and SmartCall's `TRANSFERRING` phase both address something this project can hit: `_transfer` in `src/tools.py` sets `state.transferring` but never refuses a call while it is already true, and `CallController` checks the flag only for silence and call-limit timers. A repeated tool call during the REFER would send a second REFER.
2. **Separate status from outcome.** Record "how the call ended" mechanically and never from the model (Dograh). `end_reason` here already does that; add an outcome field for the business result if you extend routing.
3. **Make DTMF deterministic.** Follow AIReceptionist's order of checks, and log every press with an outcome. Ignore DTMF events from non-SIP participants.
4. **Add recovery for transient model errors** before falling back to TSO: a short filler kept out of context, one retry, a per-call cap (AIReceptionist).
5. **Validate any model-chosen destination** with an allow-list (Patter). Not needed while targets are fixed in config.
6. **Run every timer through one control loop** or one lock (SmartCall) as the number of timers grows; `CallController` currently has silence, limit and fallback tasks that read shared flags.
7. **Test the failure modes the others documented:** repeated transfer, transfer during silence, model error during transfer, caller says "hello?" mid-transfer.
8. **Latency claims need scope.** SmartCall's headline number excludes the LLM; when you publish numbers for the four stacks, state what is included.

## 17. What I still did not read
- Dograh's frontend (`ui/`), most provider-specific telephony code, the vendored `pipecat/` fork, and the SDKs.
- Patter's TypeScript library, carrier adapters, dashboard, and most of the 9,000-line `stream_handler.py` outside the transfer, IVR and tool-injection sections.
- Bolna's providers (`transcriber/`, `synthesizer/`, `llms/`), and the `/process_transfer` backend, which is not in the repo.
- AIReceptionist's booking, messaging and email modules, and `config.py`.
- SmartCall's Java Asterisk module and its commercial-edition features (not in the repo).
- AgentLine's pipeline file beyond its header and the carrier routers.
- No repo was run, and none of the test suites were executed.

## Related
[REUSE_MAP](REUSE_MAP.md) (what to take from each) · [FEATURES](../02-product/FEATURES.md) · [BUILD_PLAN](../03-plan/BUILD_PLAN.md) · [RESEARCH_INDEX](RESEARCH_INDEX.md)
