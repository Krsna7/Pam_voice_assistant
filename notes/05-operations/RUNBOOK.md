---
tags: [how-to, testing]
---

# Runbook

## Run
```bash
cp env.example .env              # fill in LiveKit and one provider's keys
python src/agent.py start        # MODEL_PROVIDER picks the speech model
```
The worker fails at startup if `MODEL_PROVIDER` is wrong or any profile is invalid. Set real transfer numbers in `.env` (`TRANSFER_TO_*`, or each profile's `number_env`). Phone setup for Twilio and Telnyx is in `../../TELEPHONY.md`.

## Test
```bash
pip install pytest pyyaml
python -m pytest -q              # offline; no keys, no network
python evals/runner.py           # the scenarios on their own, exit code 1 on failure
```
Nova Sonic needs Python 3.12 (the Docker image uses it). The tests use dummy credentials and never reach a real service.

What the tests do **not** cover: how a real model behaves, audio quality, carrier behaviour, latency. Those need live calls; see `E2E_TEST_PLAN.md`.

## The call summary
Each call ends with one log line `[call_summary] {...}`. It never contains phone numbers. Useful fields:

| Field | Meaning |
|---|---|
| `profile`, `tenant` | Which business handled the call |
| `verified`, `verified_by` | `caller_id` or `spoken_number` |
| `phone_attempts` | Spoken numbers checked (max 2) |
| `route`, `transfer_result`, `transfer_detail` | Where the caller went; on failure, why (`no_target`, `no_sip_participant`, `timeout`, `carrier_rejected`, `target_closed`, ...) |
| `end_reason` | `transferred`, `silence`, `caller_goodbye`, `max_duration`, `model_error`, `model_error_repeated`, `model_start_failed`, or `caller_hung_up` |
| `open_reason` | Empty if the business was open, else `closed_hours`, `holiday`, `closure` |
| `holds`, `silence_prompts`, `model_recoveries` | Counters |
| `keypad_presses`, `keypad_entries` | Keys accepted and phone-number entries finished (never the digits) |
| `messages_taken` | Messages saved |
| `escalation`, `handoff_reason`, `handoff_source` | Why code sent the caller to a person; why and by which route (`speech`, `keypad`, `escalation`, `fallback`) a transfer started |
| `first_audio_s`, `e2e_latency_avg_s`, `usage` | Speed and tokens |

## Messages and handoff records
- Taken messages go to `data/messages/<tenant>.jsonl` and handoff records to `data/handoffs/<tenant>.jsonl` (override with `MESSAGES_DIR`, `HANDOFFS_DIR`). Both are git-ignored and hold caller details, so treat them like the customer list: restrict access and delete on the business's retention schedule.
- A message is on disk before the assistant says it is saved. If the write fails the caller hears that it was not saved and gets the direct number; look for `[store] could not write` in the log (it names the file, never the content).
- Nothing yet reads these files for you: a person has to look at `data/messages/`. Delivery by email or text, and the portal inbox, come later (Phases 4 and U2).
- The `X-Handoff-Reason` header is sent on every transfer. Whether the carrier forwards it to the receiving phone is not verified.

## Audio quality and noise cancellation

- `NOISE_CANCELLATION=true` (default in `env.example`) loads the LiveKit noise-cancellation plugin with the model named by `NOISE_MODEL` (`bvc` by default; also `bvc_telephony`, `nc`, `off`). The choice is logged at start (`noise cancellation: ...`). If the plugin cannot load, the worker logs `noise cancellation unavailable` and carries on without it.
- **Not verified:** whether the plugin works against the self-hosted server in `docker-compose.yml`. A refusal at run time is not caught by that warning. Check it on a test call: set `NOISE_CANCELLATION=false`, call from a noisy place, then turn it on and compare.
- To compare models: place the same noisy test call with `NOISE_MODEL=bvc`, then `bvc_telephony`, and listen to the recordings. Only then change the default. `env.example` notes that BVC needs LiveKit Cloud; that was not checked here.
- Slow lookups: if the caller-number lookup takes longer than `FILLER_DELAY_SECONDS` (or the profile's `limits.filler_delay_s`), the assistant says "Let me check that." once.
- Echo: nothing to configure on phone calls. A speakerphone caller who triggers false interruptions is a turn-taking problem (1.21, 1.25), not an audio-filter one.

## Live checks before relying on a new framework feature

These framework features are marked beta and have not run in a call with our four speech models: `EndCallTool`, `GetDtmfTask`, the answering-machine detector, the tool-search toolset, the realtime fallback adapter. For each: run the scenario on every provider, then one real call, and record the result in [PROGRESS](../03-plan/PROGRESS.md) before removing the code it replaces.

## Debugging a call
| Symptom | Look at |
|---|---|
| Caller treated as unregistered | `caller_id_present`; the registry file or backend; the number is compared in E.164, so check `DEFAULT_COUNTRY_CODE` |
| Wrong business answered | The dialed number must match a profile's `numbers`; otherwise the default profile answers. Look for `matched_by_number` in the `[entrypoint]` log line |
| Transfer did not happen | `transfer_detail` in the summary |
| Caller hung up on after saying "hold on" | `holds` should be 1 or more. If 0, the model's input transcription may be off |
| Silence after a model error | `model_recoveries`, and `end_reason` |
| Caller says they cannot be heard, or the line is noisy | Whether noise cancellation loaded (startup log), then the section above. Compare with it off |
| A key press did nothing | Log lines `[keypad] ...` show the outcome (`debounced`, `busy`, `no_keypad_use`, `unmapped_key`, a transfer result). A digit means a menu key only after verification is done or not required; before that it is a phone-number entry, and only if the profile sets `keypad.number_entry` |
| Caller was sent to a person without asking | `escalation` in the summary; the rule is in the profile's `escalation` section |
| Worker will not start | The message names the profile file and the field |

## Debugging flow
```mermaid
flowchart TD
    S["Something went wrong on a call"] --> A["Find the call_summary line"]
    A --> B{"end_reason?"}
    B -- "transferred" --> T["Read transfer_detail if the caller was not connected"]
    B -- "silence" --> SI["Check holds and silence_prompts, and that input transcription is on"]
    B -- "caller_goodbye" --> G["Check the transcript: was it a real goodbye?"]
    B -- "model_error" --> ME["Check model_recoveries and the provider's error in the log"]
    B -- "model_start_failed" --> MS["Check keys, model names and the worker log at startup"]
    B -- "max_duration" --> MD["Call ran past the limit; check limits and the flow for loops"]
    B -- "caller_hung_up" --> H["Read the log around the last turn"]
    A --> C{"Wrong business or wrong greeting?"}
    C -- yes --> P["Check the matched_by_number log line and the profile's numbers"]
    A --> D{"Caller not recognised?"}
    D -- yes --> R["Check caller_id_present, the registry, DEFAULT_COUNTRY_CODE"]
```

## Config
Every variable is listed, with its default, in `../../env.example`; a test fails if the code reads one that is not listed there. Profile limits are overridden by the matching variable when it is set.

## Related
[ARCHITECTURE](../04-design/ARCHITECTURE.md) · [PROFILES](../04-design/PROFILES.md) · [PROGRESS](../03-plan/PROGRESS.md) · [E2E_TEST_PLAN](../06-testing/E2E_TEST_PLAN.md) · [CONVERSATION_SCENARIOS](../06-testing/CONVERSATION_SCENARIOS.md) · [REUSE_MAP](../07-research/REUSE_MAP.md) · [OPERATIONS_INDEX](OPERATIONS_INDEX.md)
