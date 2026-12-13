# TODO: voice agent roadmap

Built 2026-12-12 from a read of this codebase and of eight open-source voice-agent repos (see `notes/07-research/OPEN_SOURCE_LANDSCAPE.md`).
Each item says what to do, where, and how to know it is done. `[ ]` open, `[x]` done.
Effort: S under a day, M a few days, L a week or more. Items are not yet verified by running them unless stated.

## P0: bugs and risks in what exists today

- [ ] **Block a second transfer while one is in progress** (S). `_transfer` in `src/tools.py` sets `state.transferring` but never checks it, so a repeated tool call during the REFER sends a second REFER. Return a "transfer already in progress, wait silently" result and make the prompt say not to retry. Done when: a test calls `transfer_to_pts` twice concurrently and only one `transfer_sip_participant` request is made. (Bolna hit this exact loop.)
- [ ] **Stop timers acting during `end_reason == "transferred"`** (S). `CallController._busy()` covers this for silence and the limit timer; add a test that a transfer result arriving while the silence task is mid-reprompt does not speak over the transfer.
- [ ] **Remove the hard-coded LAN IP** (S). `config/livekit.yaml` has `node_ip: 192.168.29.72`. Read it from an env var or drop it for local use.
- [ ] **Honor `account_status` in the backend lookup** (S). `backend/main.py` returns `registered: true` for any CSV row. Decide which statuses count as registered (e.g. active only) and test it.
- [ ] **Pin and verify versions** (S). Confirm every model name in `env.example` and the README (`gpt-realtime-2.1`, `gpt-live-1`, `gemini-3.8-live`, `gemini-4-live`, Nova 2 / 2.5) exists against the live provider APIs, and that `livekit-agents>=1.9.2` provides `GPTLiveModel` and `with_nova_sonic_2_5`. Regenerate `requirements.lock`.
- [ ] **Add `pydantic` to `backend/requirements.txt`** (S) or confirm FastAPI pins it.
- [ ] **Check `session.user_state` fallback** (S). `src/call_control.py` treats a missing attribute as "away". Confirm the real attribute name in the pinned `livekit-agents`.
- [ ] **Run the existing suite and record the result** (S). `python -m pytest -q`; fix anything red before starting P1.

## P1: make the IVR solid

- [ ] **DTMF input** (M). Listen for `sip_dtmf_received`; ignore events from non-SIP participants; one shared router for keys and speech; debounce repeats, suppress presses while an action is running, `#` terminator and inter-digit timeout for multi-digit entry; log each press with an outcome (`executed`, `unmapped`, `duplicate_ignored`, `suppressed_in_flight`, `failed`). Add a keypad number entry for the unverified path (Row 2). Done when tests cover each outcome.
- [ ] **Transient model-error recovery** (M). Before the TSO fallback: a short spoken filler kept out of the chat context, one retry of `generate_reply`, a per-call cap, and a flag so a burst of errors is one recovery. Falls back to TSO only after the cap.
- [ ] **Second-model fallback** (M). Optional `FALLBACK_PROVIDER`: if the primary fails at start, start the session on the second before transferring.
- [ ] **Structured transfer results** (S). Replace string results with distinct statuses (`transferred`, `not_verified`, `no_target`, `no_sip_participant`, `carrier_rejected`, `already_in_progress`) and log them in the call summary.
- [ ] **Timeout on every LiveKit API call** (S). Wrap `transfer_sip_participant` and `delete_room` in `asyncio.wait_for`.
- [ ] **Separate end status from business outcome** (S). Keep `end_reason` mechanical; add `outcome` (`routed_pts`, `routed_tso`, `routed_billing`, `unverified_routed`, `abandoned`).
- [ ] **Voicemail / message taking** (M). Offer to take a message when transfers fail or hours are closed; write a durable copy before telling the caller it is saved; keep a failures directory for delivery retries.
- [ ] **Business hours and after-hours behavior** (M). Hours and holidays in config; different greeting and routing after hours.
- [ ] **Alerts** (M). Ship `[call_summary]` lines to a log store; alert on fallback transfers, failed transfers, and error rate.
- [ ] **Real customer store behind the backend** (L). Replace the CSV with a database; add rate limiting and key rotation to `backend/main.py`.

## P2: compliance and security

- [ ] **Recording consent line before the greeting** (S + legal review). Spoken first, and captured if recording is on.
- [ ] **AI disclosure line** where required (S + legal).
- [ ] **Recordings and transcripts with retention** (M). LiveKit egress or equivalent; scheduled deletion; no phone numbers in logs (already true for summaries).
- [ ] **PII and card-data masking** (M). Redact numbers before they reach logs or the model; mute and redact DTMF during card entry if payments are ever added.
- [ ] **Stronger verification for sensitive actions** (M). PIN or SMS code step-up; keep the existing two-attempt cap.
- [ ] **Destination allow-list** (S). Only needed if a tool ever takes a model-chosen number; validate E.164 and an allow-list of numbers and prefixes.
- [ ] **Abuse controls** (M). Rate limit calls per caller; block known spam numbers; cap spoken-attempt retries across calls.
- [ ] **Carrier webhook and secret hygiene** (S). Secrets only in env or a secret manager; rotate old keys (README already flags this).
- [ ] **Regulatory review** (L). TCPA for outbound, HIPAA or GDPR if they apply to your industry and regions.

## P3: measure it

- [ ] **Evals** (M). Scripted conversations that assert the right tool is called (`transfer_to_tso` for "my internet is down", refused until verified, and so on), run against all four providers before each release.
- [ ] **Latency benchmark with stated scope** (M). Publish time to first audio and reply latency per provider; say what is and is not included.
- [ ] **Load test** (M). Concurrent calls per worker; find the point where first-audio time degrades.
- [ ] **Call-quality tagging** (M). Post-call tags such as dead air, repeated question, caller frustrated, wants a human. Start with rule-based tags from the summary data.
- [ ] **Dashboard** (L). Volume, transfer rate by route, verification rate, fallbacks, cost per call and provider.
- [ ] **Cost tracking per call** (S). Turn the existing `usage` summary into a cost estimate.
- [ ] **Test with real carriers** (M). Twilio and Telnyx: REFER, hidden caller ID, noisy lines, transfer when the target is busy.

## P4: make it configurable

- [ ] **Flow in config instead of the prompt** (L). Express Rows 1 to 6 as data (nodes, questions, transfers) rendered into the prompt; keep verification and transfer gating in code.
- [ ] **Knowledge base / FAQ lookup** (M). A tool that returns configured answers; test that it falls back cleanly when nothing matches.
- [ ] **Warm transfer** (L). Hold, dial the human, brief them, then bridge. Needs outbound SIP and bridging beyond the current blind REFER.
- [ ] **Callback and queue handling** (L). When no human is available.
- [ ] **Language detection and switching** (M).
- [ ] **CRM and ticketing integrations** (L). Salesforce, Zendesk, HubSpot, ServiceNow; start with a webhook on call end.
- [ ] **Outbound webhooks for call events** (M).
- [ ] **SMS and email follow-ups** (M).
- [ ] **Appointment booking** (L) if the business needs it.

## P5: make it a product

- [ ] **Multi-tenant config** (L). One deployment, many businesses, each with numbers, prompts, hours, transfer targets and data.
- [ ] **Admin console** (L). Edit flows, hours and targets; version and roll back. Consider building on Dograh for this layer and keeping the LiveKit core.
- [ ] **Roles and single sign-on** (L).
- [ ] **Test sandbox** (M). Browser call and text chat against a draft config.
- [ ] **Outbound calls and campaigns** (L). Voicemail and answering-machine detection, do-not-call list, retry rules, concurrency limits, a circuit breaker on provider errors.
- [ ] **Public API and SDK** (L).
- [ ] **Billing and metering** (L), if sold.
- [ ] **Autoscaling and failover** (L). Worker capacity, second carrier, second region, disaster recovery for call data.
- [ ] **Onboarding flow** (L). Connect a number, import data, go live.

## Questions that change the list
1. One business or many? (decides whether P5 is needed at all)
2. Which industry and regions? (decides how strict P2 must be)
3. Inbound only, or outbound too?
4. Keep four model providers, or pick one after the A/B test?

---

# Feature sourcing: reuse, adapt, or build

Licences matter. MIT, BSD-2 and Apache-2.0 code can be copied with the notice kept; **AIReceptionist is AGPL-3.0: copy its ideas, not its code.** "Adapt" means rewrite for our LiveKit code, using the repo as the design reference. Repo details are in `notes/07-research/OPEN_SOURCE_LANDSCAPE.md`.

## A. Features to take from the repos

| Feature | Take from | How | Licence | Effort |
|---|---|---|---|---|
| DTMF menu and keypad entry | AIReceptionist `_dispatch_dtmf_event`; Bolna `input_handlers/dtmf.py`; Vobiz example | Adapt: one router for keys and speech, debounce, in-flight guard, `#` / timeout accumulator | AGPL (pattern only); MIT | M |
| Warm transfer with summary to the human | Patter `transfer_call` (`mode: warm`); Dograh transfer intro | Adapt: hold, dial human, announce summary, bridge | MIT; BSD-2 | L |
| Transfer destination allow-list | Patter | Copy the validation idea | MIT | S |
| Transfer-in-progress state machine | SmartCall `SessionPhase`; Dograh `TransferPhase` | Adapt: phases with timeouts; hangup and transfer mutually exclusive | Apache-2.0; BSD-2 | M |
| Realtime error recovery | AIReceptionist `_RealtimeRecovery` | Adapt: filler out of context, one retry, per-call cap | AGPL (pattern only) | M |
| Model fallback chain | Patter `FallbackLLMProvider`; Dograh `fallback_llm` | Adapt for realtime models: second provider at session start | MIT; BSD-2 | M |
| Voicemail and screener detection (outbound) | Dograh `answer_classification` + `voicemail_handling.md`; Bolna `voicemail_handler`; AgentLine `voice/ivr.py` | Adapt: regex first, LLM check as backup, bounded time window | BSD-2; MIT; MIT | M |
| Navigate other companies' IVRs (outbound) | Patter `services/ivr.py` loop detector; AgentLine deterministic key correction | Copy the loop detector; adapt the key checks | MIT | M |
| Message taking with durable write first | AIReceptionist `take_message` + dispatcher | Adapt: file first, email/webhook in background, failures folder | AGPL (pattern only) | M |
| Consent line before greeting | AIReceptionist | Rebuild: speak before greeting, keep in recording | AGPL (pattern only) | S |
| Call-end artifacts: transcript, recording, one summary | AIReceptionist lifecycle; Dograh run record | Adapt on LiveKit egress | AGPL (pattern only); BSD-2 | M |
| Post-call QA tags | Dograh QA node (`DEAD_AIR`, `ASSISTANT_IN_LOOP`, `USER_DETECTS_AI`, ...) | Copy the tag list and prompt shape | BSD-2 | M |
| Call outcome codes (dispositions) | Dograh | Copy the idea: stable codes, kept separate from end status | BSD-2 | S |
| Evals / scripted-call tests | Patter `evals/` (`expect(...).tool_called(...)`, LLM judge) | Adapt or use directly in tests | MIT | M |
| Smarter turn-taking and barge-in | AgentLine `turn_taking.py`; Patter `barge_in_strategies`; Bolna interruption manager | Adapt if the model's built-in turn detection is too eager on phone audio | MIT | M |
| Tool circuit breaker | Patter `tools/circuit_breaker.py` | Copy: needed once tools call external APIs | MIT | S |
| Outbound webhook with retries | Dograh webhook delivery (5 attempts, backoff on 408/425/429/5xx) | Copy the retry rule | BSD-2 | S |
| Campaigns: concurrency slots, retry, circuit breaker | Dograh `call_concurrency`, `campaign/` | Adapt on Redis; only if outbound is in scope | BSD-2 | L |
| Admin UI, workflow builder, test chat, cost reports | Dograh (whole platform) | Run beside, or use as the console while keeping our LiveKit core | BSD-2 | L |
| Multi-business from one deployment | AIReceptionist (config per business, chosen from job metadata) | Adapt: per-tenant config file or DB row | AGPL (pattern only) | L |
| Knowledge base lookup | AIReceptionist `lookup_faq`; Dograh knowledge base | Adapt: start with simple FAQ, move to retrieval | AGPL (pattern only); BSD-2 | M |
| Calendar booking | AIReceptionist `booking/` | Rebuild: check slots, book, confirm race conditions | AGPL (pattern only) | L |
| Phone-number discovery fallbacks from SIP attributes | AIReceptionist | Idea only: we already read `sip.phoneNumber` | AGPL | S |
| Published benchmark method | SmartCall `benchmark/` | Copy the approach (SIPp load, scripted first-sentence timing) | Apache-2.0 | M |
| Carrier failover and per-country routing | AgentLine `providers/router.py` | Adapt if we use more than one carrier | MIT | M |
| MCP / REST access for other tools | Dograh MCP server; AgentLine | Adapt later, if other teams need to trigger calls | BSD-2; MIT | L |
| PCI/PII masking during card entry | mod_earshot | Idea only: mute audio and redact DTMF; needs our own LiveKit implementation | MIT | M |
| Echo cancellation, speaker isolation | SmartCall | Try only if real calls show bystander or echo problems | Apache-2.0 | L |
| FreeSWITCH bridge | mod_earshot | Only if we move telephony onto FreeSWITCH. Skip otherwise | MIT | n/a |

## B. Features no repo gives us, so we build them

These are specific to this product or to our stack:

1. **The verify-then-route rules, in code.** Caller-ID check before the model speaks, two spoken attempts, transfers refused until verified. None of the repos enforce routing rules this strictly; Dograh leaves it to LLM-judged edges. Keep and extend (step-up PIN, SMS code).
2. **Four-provider A/B harness.** One script and toolset across OpenAI Realtime, GPT-Live, Gemini Live and Nova, with a comparable `[call_summary]` per call. Add a comparison report (first-audio time, reply latency, transfer success, cost).
3. **Shared router for keys and speech, with the verification gate.** Others have one or the other; ours must apply the same gate to both paths.
4. **Business rules for Frontier-style routing.** Row 1 to 6 content, direct-number fallbacks, the $10 offer path. Becomes config-driven flows in P4.
5. **Compliance pack for our jurisdictions.** Consent text per state, retention, deletion, do-not-call. Needs legal input; no repo provides this.
6. **Tenant onboarding and number provisioning** on top of `scripts/setup_telephony.py`.
7. **Caller-experience tuning on real phone audio.** Prompt wording, filler lines, hold messages, tested on actual calls.
8. **Operations:** alerts and runbooks tied to our `[call_summary]` fields and to transfer and fallback events.

## C. What to skip
- A second telephony stack (Pipecat, Patter carriers) alongside LiveKit; it doubles the transfer and DTMF work.
- FreeSWITCH or Asterisk, unless a customer requires an on-prem PBX.
- Copying any AGPL code into this project.
- A visual flow builder before the flow lives in config. Use Dograh's UI as a reference or a stopgap, not a goal.

## D. Suggested order for features
1. DTMF, transfer state guard, structured transfer results, error recovery (P0 and P1 above).
2. Message taking, hours, consent line, transcripts and recordings.
3. Evals and benchmark, so every later feature is measured.
4. Outcome codes, QA tags, dashboard.
5. Config-driven flows, knowledge base, warm transfer.
6. Outbound (voicemail detection, campaigns) only if the business needs it.
7. Multi-tenant and admin console last, deciding between building it and adopting Dograh's.
