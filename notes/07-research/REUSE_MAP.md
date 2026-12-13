---
tags: [research, open-source]
---

# Reuse map: where each feature already exists in open source

Written for the developer who builds the phases in `BUILD_PLAN.md`. Before starting a feature, look it up here: it says which open-source repo has something prebuilt, the file to open, and whether you may copy it or only borrow the idea. Features with nothing prebuilt are listed at the end, so you know to build them from scratch.

## 0. Read this first

**Update 2026-12-13: check the LiveKit Agents framework first.** Our own framework (Apache-2.0) ships, in the same release we require, several things I had listed as "build from scratch" or "pattern from another repo": duplicate-tool-call guards, warm transfer, DTMF input, answering-machine detection, outbound IVR handling, card/date-of-birth/address/email capture tasks, simulated-caller evals and LLM judges, filler speech, STT keyterms, hold music, and a realtime-model fallback adapter, plus working example agents for front desk booking, healthcare, hotel, restaurant, bank card verification and surveys. Section 2A lists them. Where a row in section 3 conflicts with section 2A, section 2A wins.

**Update 2026-12-13 (second pass): see [BETTER_IMPLEMENTATIONS](BETTER_IMPLEMENTATIONS.md).** It lists nine features where a better implementation than the row below exists (Google Calendar via the MIT Hiberius repo, filler, end-call, keypad capture, voicemail detection, evals, backchannel, spoken-text guard, tool search). Where it conflicts with a row in section 3, it wins.

**How reliable this map is.** I cloned the eight repos on 2026-12-12 (shallow) and located every path below by listing the files. Nothing was run or tested. For each row, the **Read** column says how much I know:
- **R** = I read this code or its documentation in the earlier deep dive (`OPEN_SOURCE_LANDSCAPE.md`, section 15), so the description of what it does is based on the source.
- **L** = I located the file by directory listing; its purpose is inferred from the file name, folder and tests. Open it and check before relying on it.

**Licences** (taken from each repo's `LICENSE` file on the same day):

| Repo | Licence | What we may do |
|---|---|---|
| Dograh | BSD-2-Clause | Copy and adapt; keep the copyright notice |
| Patter | MIT | Copy and adapt; keep the notice |
| Bolna | MIT | Copy and adapt; keep the notice |
| SmartCall | Apache-2.0 | Copy and adapt; keep notices and state changes; a patent grant applies |
| Vobiz IVR example | MIT | Copy and adapt |
| mod_earshot | MIT | Copy and adapt (it is C, so mostly ideas) |
| AgentLine | MIT | Copy and adapt |
| **LiveKit Agents** (framework and `examples/`) | Apache-2.0 (`LICENSE`); its `MODEL_LICENSE` lets LiveKit's own models be used only together with LiveKit Agents, which is our case | Copy and adapt with notices; use as a dependency |
| **AIReceptionist** | **AGPL-3.0** | **Ideas only. Never copy code.** Running modified AGPL code as a hosted service obliges us to publish our source to every user. Its own docs index calls it MIT, but its `LICENSE` file and README say AGPL-3.0; trust the licence file. |

Also check each repo's **dependencies** and any vendored code (Dograh vendors a `pipecat/` fork) before copying files that import them. I have not audited those.

**Modes used in the tables**
- **Adapt**: copy the file or function into our code, change it to fit, keep the licence notice (permissive repos only).
- **Pattern**: do not copy; re-implement the design in our stack. Used when the code is tied to the repo's own runtime, or when the licence forbids copying.
- **Idea**: the design is useful but the licence is AGPL; write our own from the description only. Ideally one person reads it and another writes the code.
- **Test idea**: use their tests as a list of cases to cover.

**Why most rows are "Pattern", not "Adapt".** This project uses **LiveKit Agents** with a speech-to-speech model. Dograh runs on a Pipecat fork, Patter, Bolna and AgentLine run their own audio pipelines, and SmartCall's runtime is Java. Their pipeline code cannot be dropped into our agent. What ports well is **self-contained logic**: classifiers, state machines, guards, accumulators, price tables, assertion helpers, UI components. Rows marked **Adapt** are mostly of that kind. I did not check whether LiveKit Agents already ships some of these itself (turn detection, noise cancellation, recording); check its docs before porting anything in sections 4 and 5.

## 1. Get the reference code (do this before starting)

The clones I used live in a temporary folder that can be cleared. Re-clone into a stable folder outside this repo, and note the commit you read. Never commit them into this repo.

| Repo | Commit I read | Clone |
|---|---|---|
| **LiveKit Agents** (framework, plugins, examples) | f709a41 (version 1.9.2) | `git clone https://github.com/livekit/agents` |
| Dograh | b78ad73 | `git clone https://github.com/dograh-hq/dograh` |
| Patter | f018751 | `git clone https://github.com/PatterAI/Patter` |
| Bolna | e8bbd24 | `git clone https://github.com/bolna-ai/bolna` |
| AIReceptionist | 9ad68a0 | `git clone https://github.com/kirklandsig/AIReceptionist` |
| SmartCall | 57cbd73 | `git clone https://github.com/g-mr/SmartCall` |
| Vobiz IVR example | 3c1e272 | `git clone https://github.com/vobiz-ai/Vobiz-Livekit-IVR-DTMF-Example` |
| mod_earshot | d1f2748 | `git clone https://github.com/wiringai/mod_earshot` |
| AgentLine | 9ed61a7 | `git clone https://github.com/AgentLineHQ/AgentLine` |

Paths in this file are relative to each repo's root. For LiveKit Agents the framework code is under `livekit-agents/livekit/agents/` and the examples under `examples/`. Clone note: this repo uses Git LFS; without `git-lfs` installed, clone with `GIT_LFS_SKIP_SMUDGE=1` and, if the working tree looks incomplete, reset with the LFS filter disabled. Per-repo path prefixes: Patter's Python SDK is under `libraries/python/getpatter/`, AIReceptionist's code under `receptionist/`, Bolna's under `bolna/`, AgentLine's under `agentline/`, SmartCall's Python agent under `smart-voice-agent/apps/` and its Java realtime code under `smart-voice-realtime/src/main/java/com/qidiangk/smart/voice/realtime/`.

## 2. What each repo is best for

| Repo | Look here first for | Skip |
|---|---|---|
| **AIReceptionist** (AGPL; ideas only) | The closest design to ours: config-driven business profile, Google Calendar booking, structured intake, message dispatch with retries, recording and transcript capture, retention sweeper, DTMF handling order, realtime-error recovery, multi-business config | Its code, entirely |
| **Dograh** (BSD-2) | Operations: campaigns and circuit breaker, call concurrency, answer classification, dispositions and QA, webhooks, multi-tenant organizations, and a full web UI (overview, reports, usage, billing, knowledge files, recordings, superadmin, impersonation) | Its Pipecat-based call engine |
| **Patter** (MIT) | Safety and quality: transfer allow-list, warm transfer, SSRF guard, tool circuit breaker, barge-in strategies, evals harness, pricing tables, metrics, dashboard (Python backend plus a React app), scheduler, log sanitising | Its own audio pipeline and provider adapters |
| **Bolna** (MIT) | Language detection and switching, voicemail detection, interruption manager, DTMF accumulator, duplicate-transfer fix, knowledge-base agent, extraction agent, graph (branching) agent, TTS clip and response caching | Its telephony servers |
| **AgentLine** (MIT) | Outbound IVR key correction, semantic turn-taking, webhook dispatcher, event bus, provider routing and failover | Its voice runtime |
| **SmartCall** (Apache-2.0) | Session state machine (transfer, resume, reconnect), interruption candidate gate, bystander voice lock, PCM archive, benchmark scripts | The Java and Asterisk stack |
| **Vobiz example** (MIT) | A small LiveKit multi-level DTMF and speech menu; outbound `make_call.py` | Nothing; it is one file |
| **mod_earshot** (MIT) | Security ideas: command guard, PCI masking window | The C module itself |

## 2A. The LiveKit Agents framework and its examples (check these first)

**What I verified.** The released wheel `livekit-agents 1.9.2` (PyPI, uploaded 2026-12-10, the minimum version in our `requirements.txt`) contains the files marked **in 1.9.2**. I downloaded the wheel and listed it; I did not install or run it. Items marked **main only** exist in the GitHub repo but not in that wheel, so they need a newer release (a `2.0.0` beta also exists on PyPI) or a pin to a commit. Descriptions come from file names, docstrings and the example READMEs, not from running code. Apache-2.0 means we may copy and adapt with notices, and most of these we can simply import.

| # | Feature | What the framework or example provides | Where | In 1.9.2? |
|---|---|---|---|---|
| 1.9, 13.4 | Block a duplicate transfer or other repeated tool call | `@function_tool(on_duplicate="reject" or "replace" or "confirm", duplicate_scope="name_and_args")`. Our `src/tools.py` uses bare `@function_tool` (lines 219, 321, 327, 333). **Limit:** it acts on a duplicate of a call still **in flight**; a repeat after the first finished is not covered, so keep a state check too. | `livekit-agents/livekit/agents/llm/tool_context.py`, `voice/tool_executor.py` (`ToolHandlingOptions`) | Yes |
| 1.14, 14.1 | Warm transfer with a briefing to the human | `WarmTransferTask` (SIP call to the supervisor, conversation history shared, hold audio, ringing timeout, voicemail detection, merge), plus `TwilioConnectorWarmTransferTask` | `beta/workflows/warm_transfer.py`; `examples/warm-transfer/` | Yes (beta API) |
| 2.2, 2.4 | DTMF input and output | `GetDtmfTask` (collect digits, confirm or record); `send_dtmf_events` tool | `beta/workflows/dtmf_inputs.py`, `beta/tools/send_dtmf.py`; `examples/telephony/basic_dtmf_agent.py` | Yes |
| 2.8, 2.9 | Outbound IVR navigation and loop detection | IVR activity with a TF-IDF loop detector; a mock bank IVR plus a navigator agent | `voice/ivr/ivr_activity.py`; `examples/telephony/bank-ivr/` | Yes |
| 5.2, 5.3 | Voicemail, screener and IVR detection on outbound calls | Multi-turn answering-machine detection that classifies transcripts only (no audio tone detection), with a written spec and tests | `voice/amd/` (detector, FSM, STT, inference), `spec/amd.md`, `tests/test_amd.py`; `examples/telephony/amd.py`, `amd_twilio_connector.py` | Yes |
| 12.4, 18.16 | Capture and read back address, email, name, phone, date of birth, card (Luhn check, confirm each field) | Prebuilt `AgentTask` workflows | `beta/workflows/` (`address.py`, `email_address.py`, `name.py`, `phone_number.py`, `dob.py`, `credit_card.py`) | Yes |
| 12.2, 18.9 | Ordered multi-step intake where the caller can go back | `TaskGroup`; the survey example writes results to CSV | `beta/workflows/task_group.py`; `examples/survey/` | Yes |
| 18.16, 3.7 | Verification patterns | Name plus birthday with fast-forward and a profile-creation fallback (healthcare); last name plus confirmation code, or last name plus last four of the card, never one alone (hotel); three failed checks lock the caller out for the call (bank card demo) | `examples/healthcare/agent.py`, `examples/hotel_receptionist/verify_booking.py`, `examples/homepage/card-auth/src/` | Examples |
| 17.2, 18.1, 18.3 | Appointment booking with a calendar interface | A `Calendar` protocol with a `FakeCalendar` and a **cal.com** implementation (list slots, schedule); the agent must list slots before booking and raises `ToolError` for an invalid slot so the model corrects itself; email collected by `GetEmailTask`; the booking step becomes uninterruptible after confirmation. Clinic version with scenario tests. **It is cal.com, not Google Calendar**: implement the same `Calendar` protocol for Google. | `examples/frontdesk/` (`calendar_api.py`, `agent.py`, `scenarios.yaml`), `examples/homepage/frontdesk/` (`src/clinic.py`, `tests/`), `examples/healthcare/` (schedule and modify tasks) | Examples |
| 18.24, 18.25, 18.28 | Restaurant order, drive-thru, vehicle service desk | Working agents with a fake backend and scenario tests | `examples/homepage/restaurant-ordering/`, `examples/drive_thru/`, `examples/homepage/vehicle-service/` | Examples |
| 18.24, 18.34 | Hotel booking, change and restaurant reservation | Large worked example with tools split by area, a persona, guardrail and FAQ scenarios, and a benchmark | `examples/hotel_receptionist/` | Examples |
| 7.6, 15.5, 15.6, 17.16 | Evals and simulated callers | `JudgeGroup` with built-in judges (task completion, handoff, accuracy, tool use, safety, relevancy, coherence, conciseness); a `simulation` module where a scripted caller persona with goals and `agent_expectations` is run against the agent and graded; `scenarios.yaml` files (text and audio) per example; fake STT/TTS/LLM/VAD for in-process tests | `evals/`, `simulation.py`, `testing.py`, `tests/fake_*.py`; `examples/*/scenarios.yaml`, `examples/homepage/*/scenarios-audio.yaml`, `examples/homepage/livekit-expert/tests/evals/` | Yes |
| 7.6 | Fault injection | A toxiproxy test container for network faults | `tests/Dockerfile.toxiproxy`, `tests/docker-compose.yml` | Repo only |
| 1.13 | Fall back to a second speech-to-speech model | `RealtimeModelFallbackAdapter` for realtime models; separate adapters for text LLMs and decisions | `llm/realtime_fallback_adapter.py`, `llm/fallback_adapter.py`, `llm/decision_fallback_adapter.py` | Yes (read the class before relying on it) |
| 15.2, 18.30 | Guardrails that can block or steer a reply | `guardrail.py` (decision-model checks on user turns, agent sentences, agent turns) and an example | `beta/guardrail.py`; `examples/voice_agents/decision_guardrail.py` | **Main only** |
| 17.9 | Filler speech while a slow step runs | Filler scheduler and tests | `voice/filler_scheduler.py`, `tests/test_filler.py` | Yes |
| 17.10 | STT keyterms for the business vocabulary | Keyterm biasing and auto-detection during a call | `voice/keyterm_detection.py` | Yes |
| 1.17 | Hold music and background audio | `BackgroundAudioPlayer` with built-in clips; used by warm transfer | `voice/background_audio.py`; `examples/avatar/hold_music.py` | Yes |
| 1.21 | Turn-taking and interruption tuning | Dynamic endpointing, an adaptive interruption detector, and a turn-detector plugin | `voice/endpointing.py`, `inference/interruption.py`, `livekit-plugins/livekit-plugins-turn-detector/` | Yes |
| 17.11, 1.5 | Silence and user-away handling | `user_away_timeout` (default 15 s) on `AgentSession`, which this project already uses; an example with its own prompt | `voice/agent_session.py`; `examples/homepage/livekit-expert/behaviors/user_away.py`, `prompts/user_away.md` | Yes |
| 18.38 | Pronunciation fixes | A TTS pronunciation filter with unit tests | `examples/homepage/livekit-expert/filters/pronunciation.py` | Example |
| 4.4, 11.14 | Knowledge answers | A Markdown-backed knowledge base with tests and evals; a RAG example | `examples/homepage/livekit-expert/knowledge_base/`, `examples/voice_agents/llamaindex-rag/` | Example |
| 8.9 | MCP tools | MCP client and an example | `llm/mcp.py`; `examples/voice_agents/mcp/` | Yes |
| 7.2, 7.5 | Session recording and report | Recorder IO and a `SessionReport` | `voice/recorder_io/`, `voice/report.py` | Yes |
| 7.13, 17.8 | Tracing and latency | OpenTelemetry integration, metrics module, an end-to-end latency test, and an example | `observability.py`, `metrics/`, `tests/test_e2e_latency_handoff.py`; `examples/voice_agents/otel_trace.py` | Yes |
| 12.14 | Translation and multilingual | Translation session helpers | `beta/translation/`; `examples/other/translation/` | Yes (beta) |
| 13.5 | Long-running tool calls | `AsyncToolset` (tools survive an agent handoff), cancellable tool flag | `llm/async_toolset.py`, `llm/tool_context.py` | Yes |
| 1.1 | SIP agent starter | A minimal agent answering a SIP call | separate repo `livekit-examples/livekit-sip-agent-example` (Apache-2.0 per GitHub) | not in the framework repo |

Not checked: how each beta API behaves in a real call, whether the speech-to-speech models we use (OpenAI Realtime, GPT-Live, Gemini Live, Nova Sonic) work with each task, and whether the fallback adapter handles our four providers.

### Other leads found by search (not read; treat as unvetted)

Found through GitHub search on 2026-12-13. Each is small and young; star counts are low. I cloned three to confirm they exist and have MIT licence files, and read no code beyond file names.

| Repo | Why it may help | What I saw |
|---|---|---|
| `Hiberius/whatsapp-receptionist` (MIT, 39 stars) | Google Calendar booking and a dashboard | TypeScript/Next.js. `src/server/calendar/google.ts`, `src/server/integrations/google-calendar-oauth.ts`, `credential-encryption.ts`, `src/app/api/internal/booking/availability/route.ts`, and `docs/architecture/booking-calendar.md`, with tests. Text channel, not voice. Useful as a reference for OAuth, encrypted token storage and availability logic; the language is not ours. |
| `opentoolsorg/voicedesk` (MIT, 16 stars) | "White-label voice agent platform" | `backend/` (Python, Alembic migrations) and `frontend/` folders. Not read. |
| `7XLabs/Aiva` (MIT, 16 stars) | Receptionist with appointments | Next.js; `lib/ics.ts` generates calendar invite files. Small. |
| Others from the search | Receptionist projects with 0 to 2 stars | Not cloned. Ignore unless a specific need appears. |

### DeepWiki (requested)

I tried to fetch the DeepWiki pages for LiveKit Agents, Dograh, Patter, AIReceptionist, Bolna and AgentLine on 2026-12-13. Every request returned **HTTP 429 (Too Many Requests)**, including one retry after a pause. No DeepWiki content is used in this document. Retry later, one page at a time.

## 3. Reuse by build phase

Feature numbers match `FEATURES.md`. "Ours" means nothing prebuilt applies; see section 5.

### Phase 0: stabilise and test harness

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 1.9 | Guard against a second transfer | Bolna `bolna/agent_manager/task_manager.py` (`has_transfer`, around lines 651 and 4340); SmartCall `SessionPhase.java` | Pattern | R | Bolna's code comment describes the exact bug. Add a state check to `_transfer` in our `src/tools.py` and return a typed "already transferring" result. |
| 1.10 | Structured transfer results | AIReceptionist `receptionist/agent.py` (`TransferResult` line 292, `_execute_transfer` line 1392) | Idea | R | Distinct statuses: transferred, refused, target not found, API failed |
| 1.11 | Timeouts on LiveKit calls | AIReceptionist `_execute_transfer` wraps the SIP call in a timeout | Idea | R | |
| 1.12 | Transient model-error recovery | AIReceptionist `receptionist/agent.py` (`_RealtimeRecovery`, line 168) | Idea | R | Filler kept out of chat context, one retry, per-call cap |
| 7.6 | Scripted-call eval harness | Patter `evals/` (`runner.py`, `session.py`, `assertions.py`, `case.py`, `llm_judge.py`, `cli.py`) and `tests/test_evals.py`, `tests/unit/test_eval_runner_session.py` | Adapt (assertions, case format, judge); Pattern (session runner) | R/L | Their session drives Patter's own loop; ours must drive a LiveKit agent. Reuse the case and assertion design. |
| 7.6 | Test ideas for our own suite | AIReceptionist `tests/integration/test_call_flow.py`, `tests/test_dtmf.py`, `tests/test_receptionist_transfer_call.py`, `tests/test_end_call.py`, `tests/MANUAL.md` | Test idea | L | |
| 3.13 | Secrets and rotation | none | Ours | | |

### Phase 1: business profile and call lifecycle

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 10.1, 4.3, 2.7 | Business profile as validated config | AIReceptionist `receptionist/config.py` (1,097 lines), `config/businesses/example-dental.yaml`, `example-workers-comp.yaml`, `documentation/configuration-reference.md`, `documentation/multi-business-setup.md` | Idea | R/L | Best single reference for what a profile contains. Write our own schema (Pydantic). |
| 10.1 | Tenant and organization model | Dograh `api/services/organization_context.py`, `organization_bootstrap.py`, `organization_preferences.py`, `api/db/` | Pattern | L | |
| 1.19, 17.1 | Hours, after-hours | AIReceptionist `documentation/function-tools-reference.md` (`get_business_hours`) | Idea | R | Evaluate hours in code, not in the prompt |
| 17.5, 6.2, 6.1 | Disclosure and recording-consent lines | AIReceptionist `receptionist/prompts.py`, `config.py` | Idea | L | Check the exact wording against each market's rules (`PORTFOLIO_AND_AGENCY_PLAN.md`) |
| 17.7 | Short cached greeting | Dograh `api/routes/tts_cache.py`, `ui/src/app/recordings/TtsCacheList.tsx`, `docs/voice-agent/pre-recorded-audio.mdx`; Bolna `bolna/helpers/tts_clips.py`, `tts_response_cache.py` | Pattern | L | |
| 17.10 | Custom speech vocabulary | Bolna `bolna/helpers/asr_keywords.py` (26 lines) | Pattern | L | Provider support for keyword boosting varies; check each speech model |
| 17.9 | Filler while a tool runs | Patter tests `test_tool_call_preambles.py`, `test_reassurance_no_fake_turn.py`, `unit/test_long_turn_filler.py` (implementation in `stream_handler.py`) | Test idea + Pattern | L | Their tests name a real failure: a filler must not count as a fake turn |
| 1.21 | Barge-in and turn-taking tuning | Patter `services/barge_in_strategies.py`; Bolna `bolna/agent_manager/interruption_manager.py`; AgentLine `agentline/voice/turn_taking.py`; SmartCall `smart-voice-agent/apps/candidate_gate.py` | Adapt (Patter, AgentLine heuristic); Pattern (others) | R | Patter's is aimed at phone false positives (breath, "uh-huh") |
| 1.22, 12.14 | Language detection and switching | Bolna `bolna/lid/` (`provider.py`, `sarvam.py`, `soniox.py`), `bolna/helpers/language_detector.py`, `language_switcher.py`, `language_lock.py` | Pattern | L | Check whether our speech-to-speech model already switches language |
| 17.12 | Wording audit; spoken-style prompts | Dograh `api/services/voice_prompting_guide/topics/` (`turn_taking.py`, `guardrails.py`, `end_call_logic.py`, `call_flow_design.py`, `common_guideliines.py`) | Adapt as prompt guidance | L | Read as a checklist of prompt mistakes |
| 17.11 | Graduated silence handling | AIReceptionist `tests/test_voice_idle.py` | Test idea | L | |
| 1.20, 1.23 | Audio cleanup, echo, bystander voice | Patter `audio/aec.py`, `agc.py`, `high_pass.py`, `providers/deepfilternet_filter.py`; SmartCall `smart-voice-agent/apps/voxlock_input.py`, `candidate_gate.py` | Pattern | L | LiveKit already has noise cancellation (built); echo and bystander handling may differ |
| 18.2, 18.3, 12.12 | Multi-location, service catalog, voice choice | Dograh `api/services/configuration/voice_catalog.py` (voices); rest from AIReceptionist config design | Pattern / Idea | L | |

### Phase 2: keypad, routing and handoff

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 2.2, 2.3, 2.5 | Deterministic DTMF routing, debounce, in-flight guard, logging | AIReceptionist `receptionist/agent.py` `_dispatch_dtmf_event` (line 1061) | Idea | R | Order of checks is written up in `OPEN_SOURCE_LANDSCAPE.md` 15.4. Ignore events from non-SIP participants. |
| 2.4 | Multi-digit entry with `#` and timeout | Bolna `bolna/input_handlers/dtmf.py` (71 lines, accumulator) | **Adapt** | R | Small and self-contained |
| 2.4 | Keypad capture for numbers | AIReceptionist `receptionist/intakes/dtmf_capture.py` | Idea | L | |
| 2.6 | Multi-level menus | Vobiz `agent.py` (read in full); AIReceptionist DTMF menu config | **Adapt** (Vobiz) / Idea | R | Vobiz is MIT and uses the same LiveKit Agents API as we do |
| 1.18, 1.16 | Message taking with retry, callbacks | AIReceptionist `receptionist/messaging/` (`dispatcher.py`, `retry.py`, `failures.py`, `models.py`), `documentation/function-tools-reference.md` (`take_message`) | Idea | R/L | The rule to copy: save before telling the caller it is saved, and keep a failure record |
| 1.14, 14.1 | Warm transfer with summary | Patter `stream_handler.py` (`transfer_call`, modes at lines 366 and 390), `tests/unit/test_warm_transfer_unit.py`, `tests/test_handoff.py`; Dograh `api/services/telephony/call_transfer_manager.py`, `api/services/workflow/agent_transfer.py`, `transfer_audio.py`, `transfer_event_protocol.py`, `agent_handoff_context.py` | Pattern (warm flow), Adapt (small helpers) | R | Patter rejects unknown modes instead of guessing |
| 3.10 | Transfer allow-list | Patter `stream_handler.py` (`transfer_allowed_numbers`, `transfer_allowed_prefixes`, line 492) and `tests/test_transfer_allowlist.py` | **Adapt** | R | |
| 1.15, 14.6 | Transfer then resume | SmartCall `SessionPhase.java` (`RESUMING`, `RECONNECTING`) | Pattern | R | Java; port the state diagram, not the code |
| 1.13 | Second-model fallback | Dograh `api/services/pipecat/fallback_llm.py`; Bolna `bolna/llms/fallback_llm.py`, `bolna/helpers/fallbacks.py`; Patter `services/fallback_provider.py` | Pattern | R/L | Ours switches speech-to-speech providers, which is different from text LLM fallback |
| 1.17 | Hold music and transfer audio | Patter `audio/background_audio.py`; Dograh `api/services/telephony/transfer_audio.py` | Pattern | L | |
| 18.40 | Voicemail transcription | none for inbound voicemail | Ours | | |
| 17.4 | Platform-outage forwarding | AIReceptionist `documentation/ringcentral-setup.md`, `telephony-setup.md` | Idea | L | Mostly a carrier setting |
| 18.39, 18.31, 17.3 | Presence-aware transfer, VIP routing, overflow | none | Ours | | |

### Phase 3: conversation intelligence and knowledge

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 12.1, 12.3 | Intent, slot filling and extraction | Bolna `bolna/agent_types/extraction_agent.py`; Dograh `api/services/workflow/pipecat_engine_variable_extractor.py`, `final_extraction.py` | Pattern | L | |
| 11.2, 18.43 | Branching flows | Bolna `bolna/agent_types/graph_agent.py`, `graph_based_conversational_agent.py`; Dograh workflow engine (`pipecat_engine.py`) | Pattern | R | Dograh's transitions are model-chosen, so enforce critical steps in code |
| 4.4, 18.44, 11.14 | FAQ, knowledge base, ingestion | Dograh `api/routes/knowledge_base.py`, `api/services/knowledge_base_content.py`, `api/tasks/knowledge_base_processing.py`, `api/services/gen_ai/embedding/`, `docs/voice-agent/knowledge-base.mdx`; Bolna `bolna/agent_types/knowledgebase_agent.py`, `bolna/helpers/rag_service_client.py`; AIReceptionist `lookup_faq` tool | Pattern / Idea | L | Bolna's RAG calls an external service (not in the repo); check before relying on it |
| 12.7 | In-call memory and context compaction | Patter `services/compaction.py`, `services/chat_context.py`; Bolna `bolna/helpers/conversation_history.py`; Dograh `pipecat_engine_context_summarizer.py` | Pattern | L | Our speech-to-speech models keep their own context; check if compaction is needed |
| 12.8, 12.9, 4.5 | Caller context loaded before the call | Dograh `api/services/pipecat/pre_call_fetch.py`, `docs/voice-agent/pre-call-data-fetch.mdx`, `workflow/initial_context.py`; Bolna `bolna/helpers/call_memory.py` | Pattern | L | |
| 12.10, 4.7 | Sentiment and frustration tags | Dograh `api/services/workflow/qa/` (`analysis.py`, `metrics.py`, `conversation.py`), `docs/voice-agent/qa.mdx` | Pattern | R | |
| 15.2 | Output guardrails | Patter `tests/test_validation_guardrails.py`; Dograh `voice_prompting_guide/topics/guardrails.py` | Pattern | L | |
| 15.3 | Injection defence for tool-returned text | Patter `tools/schema_validation.py`, `ssrf.py` | Pattern | L | |
| 12.4, 12.5, 12.6, 15.1, 15.4, 18.30, 18.4 | Read-back, corrections, grounding, policy, advice limits, new vs existing | none | Ours | | |

### Phase 4: action layer and integrations

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 13.5, 8.10 | Tool timeout, retry, circuit breaker | Patter `tools/circuit_breaker.py` (224 lines), `tools/tool_executor.py`, `tests/test_tool_timeout.py` | **Adapt** | R | Opens after 5 failures, 30 s cooldown, half-open probe; returns a fallback marker to the model |
| 3.11 | SSRF guard for tool URLs | Patter `ssrf.py` (75 lines) | **Adapt** | R | Handles tricky IP spellings and the cloud metadata address |
| 3.8 | Masking in logs | Patter `utils/log_sanitize.py` (69 lines) | Adapt | L | Extend for phone numbers, cards and health fields |
| 18.41, 3.8 | Mute the recording and redact digits during sensitive capture | mod_earshot `FEATURES.md` ("DTMF and PCI"), `src/mod_earshot.c` | Idea | R | C module for FreeSWITCH; we need the same in LiveKit egress and logs |
| 3.12 | Webhook signature checks | Patter `carriers/twilio.py`, `telephony/twilio.py` | Pattern | L | Needed only if we add carrier webhooks |
| 8.4 | Outbound webhooks with retries | Dograh `api/tasks/webhook_delivery.py` (retry up to 5 times on timeouts, 408, 425, 429, 5xx); AgentLine `agentline/webhook_dispatcher.py` | Adapt | R | |
| 8.6, 16.3, 16.4 | SMS and email | AIReceptionist `receptionist/email/` (`smtp.py`, `resend.py`, `templates.py`, `summarizer.py`); AgentLine `agentline/routers/messages.py` | Idea / Pattern | L | |
| 8.5 | CRM and ticketing connectors | Dograh `api/services/integrations/` (`base.py`, `registry.py`, `loader.py`) | Pattern | L | Look at the connector interface design |
| 8.8, 8.9 | Public API and MCP | Dograh `api/mcp_server/`, `api/sdk_expose.py`, `docs/sdks`; Patter `tools/mcp_client.py` | Pattern | L | |
| 3.9, 17.14 | Per-caller rate limit, spam filter | Dograh `api/services/call_concurrency/rate_limiter.py` | Pattern | L | |
| 13.1-13.4, 13.6-13.9, 18.16, 3.7, 18.17, 18.18 | Permission tiers, idempotency, audit, step-up verification variants, consent logs, authorised persons | none; for audit see Dograh `api/services/workflow/audit.py` (L) | Ours | | |

### Phase 5: booking and scheduling

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 17.2, 8.7, 4.9 | Google Calendar availability, book, cancel | AIReceptionist `receptionist/booking/` (`availability.py`, `booking.py`, `client.py`, `auth.py`, `models.py`, `setup_cli.py`), `documentation/google-calendar-setup.md`, tests under `tests/booking/` and `tests/integration/test_booking_flow.py` | Idea + Test idea | L | The only prebuilt calendar booking found. AGPL: read it, then write ours against Google's own client library (check that library's licence). Use its tests as a list of cases. |
| 18.46, 16.3 | Prep instructions and confirmations | AIReceptionist `receptionist/info_packets.py`, `email/templates.py` | Idea | L | |
| 18.1, 18.5, 18.6, 18.24-18.28, 18.34, 11.6 | Provider/resource booking, waitlist, recurring, reservations, showings, class registration | none | Ours | | |
| 11.4, 11.5, 18.15 | Payments and pay-by-link | none (earshot masking is an idea only) | Ours | | |

### Phase 6: self-service and industry packs

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 18.9, 18.21, 18.23 | Structured intake (claims, matters) | AIReceptionist `receptionist/intakes/` (`models.py`, `storage.py`, `dtmf_capture.py`), `documentation/intakes-setup.md`, `config/businesses/example-workers-comp.yaml` | Idea | R/L | Per-case-type question scripts, Spanish-language option, emailed result |
| 17.25 | Vertical templates | AIReceptionist `config/businesses/example-dental.yaml`, `example-workers-comp.yaml` | Idea | L | Good starting list of dental fields |
| 11.15, 18.10 | Outcome and lead tracking | Dograh `api/services/workflow/disposition_codes.py`, `disposition_extraction.py`, `disposition_mapping.py` | Pattern | R | Status (how it ended) is mechanical; outcome (business result) can be model-extracted |
| 11.2 | Troubleshooting scripts | Bolna graph agents, Dograh workflow nodes | Pattern | R | See phase 3 |
| 18.7, 18.8, 18.12, 11.1, 11.3, 11.7, 11.8 and other pack features | Triage, dispatch, order status, tickets | none | Ours | | |

### Phase 7: outbound and proactive

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 5.1 | Place a call | Vobiz `make_call.py`; Dograh `api/services/telephony/providers/`; AgentLine `agentline/routers/calls.py` | Adapt (Vobiz) | R | |
| 5.2, 5.3 | Voicemail and screener handling | Dograh `api/services/pipecat/answer_classification.py`, `api/services/workflow/answer_handling.py`, `answer_classification_service.py`, `api/voicemail_handling.md`; Bolna `bolna/agent_manager/voicemail_handler.py` | **Adapt** (regex classifier; evaluate per carrier) / Pattern | R | Dograh's own comment says to test the patterns per carrier before rollout |
| 5.4, 5.5 | Campaigns, retries, concurrency | Dograh `api/services/campaign/` (`campaign_orchestrator.py`, `campaign_call_dispatcher.py`, `campaign_retry.py`, `runner.py`, `sources/csv.py`, `readme.md`), `api/services/call_concurrency/service.py` | Pattern | R/L | Uses Redis and its own DB |
| 5.6 | Circuit breaker | Dograh `api/services/campaign/circuit_breaker.py` (495 lines) | Pattern | R | Pauses on provider 401/402/403 or high failure rate |
| 2.8, 2.9 | Outbound IVR navigation | Patter `services/ivr.py`; AgentLine `agentline/voice/ivr.py` (482 lines), `voice/dtmf.py` | **Adapt** | R | AgentLine corrects wrong key presses in code; Patter's loop detector compares only the last two chunks |
| 16.1, 17.22 | Scheduled calls and reminders | Patter `scheduler.py` (203 lines) | Pattern | L | |
| 16.5, 17.23 | Chat widget and text channel | Dograh `api/routes/public_embed.py`, `public_embed_chat.py`, `workflow_text_chat.py`, `docs/voice-agent/add-to-website.mdx` | Pattern | L | |
| 17.21 | Trigger a call from a lead event | Dograh `docs/voice-agent/api-trigger.mdx` | Pattern | L | |
| 5.7, 18.42 | Do-not-call and opt-out | none (Dograh dispositions help tag the outcome) | Ours | | |

### Phase 8: quality, evals and observability

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 7.2 | Recording and transcripts | AIReceptionist `receptionist/recording/` (`egress.py` uses LiveKit egress), `receptionist/transcript/` (`capture.py`, `writer.py`, `formatter.py`, `metadata.py`); Patter `audio/call_recorder.py`; SmartCall `smart-voice-agent/apps/pcm_archive.py`; Dograh `api/routes/workflow_recording.py`, `services/storage.py`, `routes/s3_signed_url.py` | Idea (AIReceptionist), Pattern (rest) | L | AIReceptionist's LiveKit egress approach is the closest to our stack |
| 7.3 | Outcome code separate from end reason | Dograh `api/services/workflow/disposition_codes.py` | Pattern | R | |
| 7.4, 15.7 | Quality tags, human review sampling | Dograh `api/services/workflow/qa/`, `docs/voice-agent/qa.mdx` | Pattern | R | |
| 7.5 | Call summary | AIReceptionist `receptionist/email/summarizer.py`, `receptionist/lifecycle.py` | Idea | L | Cap with a timeout |
| 7.7, 7.8 | Latency benchmark, load test | SmartCall `benchmark/` | Pattern | R | Its 777 ms figure excludes the model and media; state scope in ours |
| 7.9, 19.23 | Dashboard | Patter `dashboard/` (`store.py`, `routes.py`, `export.py`, `ui.html`) and `dashboard-app/src/components/` (`CallTable.tsx`, `MetricsPanel.tsx`, `CostPanel.tsx`, `LiveCallPanel.tsx`); Dograh `ui/src/app/overview/page.tsx`, `reports/`, `usage/` | Adapt (React components) / Pattern | L | Check their data format against ours first |
| 7.10, 17.18, 19.24 | Cost per call and per provider | Patter `pricing.py` (778 lines), `telemetry/call_metrics.py`; Dograh `api/services/quota_service.py`, `workflow_run_billing.py` | Adapt (price tables; prices will be out of date, verify) | L | Do not trust the prices; re-check each provider |
| 7.11 | Alerts and failure reporting | Dograh `api/services/telephony/failure_reporting.py`, `api/services/observability/` | Pattern | L | |
| 7.12, 17.15 | A/B provider comparison, staged rollout | Dograh `api/services/campaign/traffic_split.py`, `ui/src/app/campaigns/TrafficSplitEditor.tsx` | Pattern | L | Directly relevant to our A/B between speech models |
| 17.8 | Latency budget with monitoring | Dograh `api/services/observability/pipeline_metrics.py`; Patter `services/metrics.py` | Pattern | L | |
| 7.13 | Tracing | Patter `observability/tracing.py` | Pattern | L | |
| 15.5, 15.6, 17.16 | Red-team set, regression evals, acceptance pack | Patter `evals/`; AIReceptionist `tests/MANUAL.md` | Adapt / Test idea | R/L | |
| 17.20 | Manager-facing summaries | Dograh `api/services/reports/daily_report.py` (237 lines) | Pattern | L | |
| 7.1 | Call summary log | already built | | | |

### Phase 9: compliance and security

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 6.3 | Retention and deletion | AIReceptionist `receptionist/retention/` (`sweeper.py`, `__main__.py`), `tests/retention/` | Idea | L | |
| 6.5 | Audit of data access | Dograh `api/services/workflow/audit.py` | Pattern | L | |
| 17.26 | Security pack | Patter `SECURITY.md`, `libraries/python/tests/security/`; mod_earshot `SECURITY.md`, `src/es_cmdguard.c` (command guard idea) | Test idea / Idea | R | |
| 6.6, 17.24 | Regional review, EU hosting | none | Ours | | |

### Phase 10 and the UI track (U0 to U5)

Dograh is the only repo with a full multi-tenant web app (Next.js under `ui/src/app/`, backend under `api/`). Patter has a smaller React dashboard (`dashboard-app/`, Vite). Both are permissive, but their screens are tied to their APIs, so expect to reuse layouts and component patterns and rewrite the data layer.

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 19.1, 19.2, 10.4 | Sign-in, tenants, roles | Dograh `api/services/auth/` (`stack_auth.py`, `depends.py`), `ui/src/app/auth/`, `ui/src/middleware.ts` | Pattern | L | Dograh delegates to a hosted auth service; decide whether we do |
| 19.3, 19.4 | Agency console and impersonation | Dograh `ui/src/app/superadmin/`, `ui/src/app/impersonate/route.ts` | Pattern | L | Add auditing of every impersonation |
| 19.5, 19.6 | Call list and detail | Dograh `ui/src/app/workflow/[workflowId]/runs/`, `run/`; Patter `dashboard-app/src/components/CallTable.tsx` | Adapt (layout) | L | |
| 19.7 | Live calls | Patter `dashboard-app/src/components/LiveCallPanel.tsx`, `tests/test_dashboard_sse.py` | Pattern | L | |
| 19.19 | Knowledge editor and ingestion review | Dograh `ui/src/app/files/` (`DocumentEditor.tsx`, `DocumentUpload.tsx`, `DocumentList.tsx`) | Adapt | L | |
| 19.10 | Export | Patter `dashboard/export.py` | Adapt | L | |
| 19.22, 10.2 | Editor with versions and rollback | Dograh `ui/src/app/workflow/[workflowId]/`, `api/routes/workflow_builder.py`, `api/services/workflow/builder.py`, `builder_validation.py`, `lint.py`, `duplicate.py` | Pattern | L | I did not confirm that Dograh stores versions or rollback; check |
| 10.3 | Test sandbox | Dograh `api/routes/webrtc_signaling.py`, `workflow_text_chat.py`, `text_chat_runner.py`; Patter `test_mode.py` | Pattern | L | Our browser test client already covers voice |
| 19.27, 17.17 | Integrations, customer-owned keys | Dograh `ui/src/app/credentials/`, `provider-connections/`, `model-connections/`, `telephony-configurations/`, `api/services/configuration/masking.py` | Pattern | L | |
| 10.5 | Onboarding | Dograh `api/services/user_onboarding.py`, `ui/src/app/connect/` | Pattern | L | |
| 10.6, 19.29 | Billing, usage metering | Dograh `ui/src/app/billing/`, `usage/`, `api/services/quota_service.py`, `mps_billing.py` | Pattern | L | |
| 19.25, 19.26 | Scheduled report, quality view | Dograh `api/services/reports/daily_report.py`, `ui/src/app/reports/` | Pattern | L | |
| 19.32 | Template library | Dograh `api/services/workflow/duplicate.py` | Pattern | L | |
| 10.1 | Inbound routing key by number | Dograh `api/services/telephony/inbound_routing.py` | Pattern | R | Its docstring warns that no database constraint enforces uniqueness; our version should |
| 19.8, 19.9, 19.11-19.18, 19.20, 19.21, 19.28, 19.30, 19.31, 19.33-19.35 | Search, flagging, inbox, editors, data controls, audit viewer, branding, accessibility | none directly | Ours | | |

### Phase 11: scale and reliability

| # | Feature | Source and file | Mode | Read | Notes |
|---|---|---|---|---|---|
| 9.5 | Autoscaling and capacity | Dograh `docs/deployment/`, `deploy/`; SmartCall `benchmark/` | Pattern | L | |
| 9.7 | Second carrier, failover | AgentLine `agentline/providers/router.py` (228 lines), `registry.py` | Pattern | R | |
| 7.8 | Load testing | SmartCall `benchmark/` | Pattern | R | |
| 9.6, 9.8 | Health checks and runbooks, DR | none | Ours | | |

## 4. Whole-design references worth reading before a phase starts

| Before phase | Read | Why |
|---|---|---|
| 1 | AIReceptionist `documentation/architecture.md`, `configuration-reference.md`, `multi-business-setup.md` | Shows what a business profile ends up needing |
| 2 | AIReceptionist `documentation/function-tools-reference.md`; Dograh `docs/` transfer pages and `api/services/telephony/README.md` | Tool contracts and transfer states |
| 4 | Patter `docs/concepts.mdx`, `tools/` folder, `SECURITY.md` | Tool safety design |
| 5 | AIReceptionist `documentation/google-calendar-setup.md` and `tests/booking/` | Cases to cover |
| 7 | Dograh `api/services/campaign/readme.md`, `api/voicemail_handling.md` | Campaign and voicemail behavior |
| 8 | Dograh `docs/voice-agent/qa.mdx`; Patter `evals/` | Quality tags and evals |
| U0 | Dograh `ui/AGENTS.md`, `api/AGENTS.md` | How their app is organised |

## 5. Features with nothing prebuilt (we build from scratch)

These had no usable source in any of the eight repos. After section 2A this list is shorter than before. It is the main items, not every row.
- **Action layer** (13.1 to 13.3, 13.6 to 13.9): permission tiers, per-tool verification levels, audit, undo, per-caller limits, data minimization. (13.4 is partly covered by `on_duplicate`, see section 2A.)
- **Verification variants and consent:** PIN, one-time code, authorised persons, consent logs (3.7, 18.17, 18.18). Date of birth, last-four and code-plus-name checks have example patterns in section 2A.
- **Booking beyond a single calendar:** provider and resource booking, waitlist backfill, recurring series, reservations, showings, class registration (18.1, 18.5, 18.6, 18.24 to 18.28, 18.34).
- **Payments:** pay-by-link and any card capture (11.4, 11.5, 18.15).
- **Industry logic:** emergency triage and regional redirect scripts, dispatch and on-call paging, order and ticket status, quote requests, returns, claims status (18.7, 18.8, 18.12, 11.7, 18.13, 18.14).
- **Conversation accuracy:** read-back and correction handling, grounding rules, policy single source of truth, sensitive-topic policy (12.4 to 12.6, 15.1, 15.4, 18.30).
- **Operations that need your own decisions:** do-not-call, spam filtering, presence-aware transfer, voicemail transcription, EU hosting, runbooks, security pack content (5.7, 17.14, 18.39, 18.40, 17.24, 9.6).
- **Many portal screens:** inbox, editors for services and routing, data controls, audit viewer, branding, white-label (most of 19.8 to 19.35).

## 6. Rules when you reuse

1. **Record every reuse** in a `THIRD_PARTY.md` file at the repo root: source repo, commit, file, licence, what changed. Add the licence text for anything copied.
2. **Never open AIReceptionist code while writing the matching feature.** Read its documentation or the earlier notes, then write ours. If you have read its code, have someone else write the implementation.
3. **Check the dependency licences** of any file you copy (a permissive file can import something restrictive).
4. **Port with a test.** Each ported piece gets unit tests, and a case in the eval set, before it counts as done.
5. **Re-verify price tables, regex lists and provider names**; they go stale. Patter's `pricing.py` and Dograh's answer-classification patterns are examples.
6. **Do not import the repos as dependencies** unless you are prepared to follow their upgrades; copy small, reviewed pieces instead.

## Related
[OPEN_SOURCE_LANDSCAPE](OPEN_SOURCE_LANDSCAPE.md) · [FEATURES](../02-product/FEATURES.md) · [BUILD_PLAN](../03-plan/BUILD_PLAN.md) · [ARCHITECTURE](../04-design/ARCHITECTURE.md) · [RESEARCH_INDEX](RESEARCH_INDEX.md)
