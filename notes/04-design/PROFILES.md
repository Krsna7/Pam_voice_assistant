---
tags: [design, how-to]
---

# Writing a business profile

A profile is one YAML file in `profiles/`. It describes everything that makes one business different: no code change is needed to add a business. The worker validates every profile at startup and refuses to start if one is wrong, with the file name and the problem.

Start from `profiles/demo_dental.yaml` (fictional, with hours and an on-call route) or `profiles/frontier_telecom.yaml` (verifies callers and routes them). Files whose names start with `_` are ignored, so use `_template.yaml` for drafts.

**Never put a real phone number in a profile.** Name an environment variable (`number_env`, `direct_env`) and set it in `.env`. A test fails if a transfer target has a literal `number`.

## How a profile is used
```mermaid
flowchart LR
    F["profiles/name.yaml"] --> V{"Valid?"}
    V -- no --> S["Worker refuses to start and names the file and field"]
    V -- yes --> R["Registry: by id and by dialed number"]
    R --> C["Call arrives"]
    C --> X["Profile chosen by dialed number"]
    X --> A["Prompt and opening line"]
    X --> B["Tools: verification, transfer, hours, services"]
    X --> D["Limits and voice"]
```

## What a profile contains
```mermaid
flowchart TD
    P["Profile"] --> I["Identity: id, tenant, name, numbers, default"]
    P --> W["Wording: greeting, disclosure, glossary, languages, voice"]
    P --> H["Hours: weekly, holidays, closures, after-hours"]
    P --> T["Transfer targets and fallback"]
    P --> O["Locations and services"]
    P --> Fl["Flow: rows and rules"]
    P --> Lm["Limits and turn settings"]
    P --> Vr["Verification"]
    T --> H2["A team's own hours"]
    Fl --> T
```

## Fields

| Field | Meaning |
|---|---|
| `id`, `tenant_id`, `name`, `industry` | Identity. `tenant_id` defaults to `id` and appears in the call summary |
| `numbers` | Numbers callers dial to reach this business (E.164). Each may belong to only one profile |
| `default` | `true` on at most one profile: used when the dialed number matches none |
| `languages` | First is the starting language; others are switched to on request |
| `voice` | `persona`, `assistant_name`, `pace` (`normal` or `slow`), and a voice per provider (`openai_voice`, `gpt_live_voice`, `gemini_voice`, `nova_voice`). Empty falls back to the environment variable |
| `disclosure` | `ai_line` and `recording_line` (said before the greeting), `recording_objection` (`continue_unrecorded` or `handoff`), `ai_objection` (`handoff` or `continue`) |
| `greeting` | `verified`, `unverified`, and optional `after_hours`, `holiday`, `closure`. Placeholders: `{next_open}`, `{holiday}`, `{banner}`. A template that needs `{next_open}` is skipped if no opening time is known |
| `verification` | `required` (default `true`), `registry_file` (this tenant's own CSV), `ask_line` |
| `hours` | `timezone`, `weekly` (`mon`..`sun`, each a list like `"08:00-17:00"`), `holidays` (date, name, optional hours), `closures` (start, end, message), `always_open` |
| `after_hours` | `mode: inform` (say when you open), `route` (offer one transfer target, set `route`) or `message` (offer to take a message; needs `messages.enabled`), and an extra `line` for the model |
| `keypad` | `menu` (digit to transfer target, for example `"1": front_desk`, or `"1": "menu:sales"` to open a sub-menu), `menu_line` (what the assistant says to repeat the top menu), `submenus` (id to `line` and `keys`; at most 3 levels, no loops), `back_key` (`*`) and `repeat_key` (`#`), which may not be used as menu keys once sub-menus exist, `number_entry` (default `false`: while the caller is being verified, digits are their phone number, ended by `#`), `debounce_s` (0.1), `entry_timeout_s` (4), `max_digits` (15) |
| `messages` | `enabled` (adds the `take_message` tool), `ask_line` |
| `escalation` | `route` (default `fallback_route`), `on_human_request`, `on_anger`, `confused_limit` (confused turns in a row, 0 = off), `sensitive_terms` (phrases that always go to a person), `line` (said before the transfer) |
| `locations` | `id`, `name`, `address`, own `hours`, numbers |
| `services` | `id`, `name`, `aliases`, `duration_min`, `price`, `prerequisites`, `locations` |
| `transfer_targets` | Per route: `label`, `spoken` (how the assistant names the team), `number_env`, `direct` / `direct_env` (read out if a transfer drops), `announce`, `hours` (a closed team cannot be transferred to), `location` |
| `fallback_route` | Where the call goes if the model fails or the call runs too long. Must be a transfer target |
| `flow`, `entry_verified`, `entry_unverified` | The conversation as rows (below) |
| `faqs` | list of `id`, `question`, `answer`, `keywords` (other words callers use), `source`. The assistant may only read these back (`answer_question`); no match means "I do not have that" and an offer of a message or a person |
| `safety` | `enabled` (default on), `emergency_number` (911), `crisis_line` (988; empty where none), `line` (replaces the built-in line), `route` (optionally also connect a person). Spoken from code when the caller says a self-harm, violence, abuse or medical-emergency phrase; not gated by verification or hours |
| `vip` | `numbers` (fictional or test only), `numbers_env` (env var with the real list), `route` (used instead of the usual target when this caller asks for a person), `line` (how to treat them). Recognised from the caller ID, never from speech; the verification gate still applies |
| `handoff` | `include_transcript` (default off: the last `transcript_turns` turns, long digit runs and emails masked, saved in the handoff record) |
| `limits.model_may_end_call` | default `false`; `true` gives the assistant an `end_call` tool, refused during a transfer, a hold, or after a safety phrase |
| `transfer_targets.<name>.overflow` | another target used when this one is closed, or when the carrier refuses the transfer (once) |
| `glossary` | `term`, `say_as` (pronunciation), `note` |
| `limits` | `max_call_seconds`, `silence_timeout_s`, `silence_reprompts`, `hold_seconds`, `max_phone_attempts`, `filler_delay_s` (how long a slow lookup runs before a short filler line). An environment variable of the same purpose (for example `MAX_CALL_SECONDS`) overrides it |
| `turns` | `protect_opening`, `interruption_min_duration_s`, `interruption_min_words`, and optional sensitivity per speech model: `openai_eagerness` (`auto`, `low`, `medium`, `high`), `gemini_start_sensitivity` and `gemini_end_sensitivity` (`low`, `high`), `gemini_silence_ms` (0 to 5000), `nova_turn_detection` (`low`, `medium`, `high`). Empty keeps the provider's default. `gpt-live` has no such setting |
| `accessibility` | `enabled` (slower pace, simpler words), `silence_extra_s` and `extra_reprompts` (more patience before the silence check-in). The runtime also turns this on when the caller asks for it |
| `guardrails` | `blocked_terms`, `competitors`, `forbid_promises`, `forbid_advice`, `injection_defence`, `topics` (sensitive topics: `patterns`, a `disclaimer` said exactly once, optional `route`), `offers` (the only prices and discounts the assistant may state: `id`, `text`, `price`, `valid_from`, `valid_to`, `conditions`, `needs_consent`), `correction` (what it says after a flagged answer) |
| `actions` | `tiers` (read, write, money; money is off by default), `daily_limits` per action per caller, `step_up` (`none`, `dob`, `pin` or `code`, asked before sensitive actions), `pin_env` (env var holding the PIN list), `proxy` (what to do when a caller acts for someone else: `refuse`, `limited` and so on) |
| `connectors` | per kind (`calendar`, `tickets`, `contacts`, `lookup`, `sms`, `email`, `payments`): `kind` (`fake`, `google`, `webhook`, `twilio`, `smtp`, `stripe`) and the names of the environment variables holding secrets (`*_env`). A secret written in the file is rejected. See [CONNECTORS](CONNECTORS.md) |
| `intakes` | forms the assistant fills slot by slot: `id`, `name`, `triggers`, `fields` (`id`, `ask`, `kind`, `required`, `sensitive`, `spell`, `past`, `choices`, `when`), `rules` (`field`, `equals` or `contains` or `gte`, `level` emergency or urgent, `points`, `route`, `line`), `hot_score` and `hot_route`, `complete_line`, `ticket`, `notify` |
| `booking` | `enabled`, `resources` (person, room or technician with own hours and `capacity`), `slot_step_min`, `buffer_min`, `min_notice_min`, `max_days_ahead`, `default_duration_min`, `waitlist`, `classes` (events with seats), `max_series`, `confirm_sms` |
| `lookups` | read-only status checks (order, ticket, bill, outage): `id`, `name`, `ask`, `say` (only these fields are shown to the model), `verified_only`, `sensitive` (needs the privacy check first) |
| `scripts` | branching troubleshooting or process scripts: `id`, `name`, `triggers`, `start`, `steps` (`id`, `say`, `options`, `next`, `end` resolved or escalate, `route`) |
| `memory` | `enabled`, `retention_days`, `greet_by_name`. Caller memory is keyed by a salted hash of the number |
| `spam` | `numbers` and `numbers_env` (blocklist), `prefixes`, `max_calls_per_hour`, `hang_up_on_robocall` |
| `consent` | `topics`: topic id to the line the caller must say yes to, logged with a timestamp |
| `retention` | `calls_days`, `messages_days`, `handoffs_days`, `intakes_days`, `transcripts_days` (0 = not kept) |
| `shadow` | staged rollout: `percent` of calls the assistant answers, `hours`, `route` for the rest, `log_only`. Needs `verification.required: false` |
| `survey` | `enabled`, `intro`, `questions` (`id`, `ask`, `kind`) asked after the call |
| `outbound` | campaign limits: `enabled`, `window` (never wider than 08:00 to 21:00 callee-local), `max_attempts`, `retry_minutes`, `concurrency`, `per_minute`, `voicemail`, `caller_id_env`, `opt_out_line`, `dnc_file`, `ivr` |
| `links` | named `https` addresses the assistant may text (a form, a map, a payment page) |
| `account_changes` | kinds of change a verified caller may ask for (email, phone, preferences) |
| `retention_route` | transfer target for callers who want to cancel |
| `extra_rules` | Extra lines added to the prompt for this business |

## The flow
A row is a step with an optional exact line to ask or say, and rules for what to do next:

```yaml
flow:
  - id: row3
    title: "Row 3 (routing)"
    rules:
      - when: "Unavailable internet"
        say: "Please give me a moment while I transfer your call. If it is disconnected, call {direct.tso}"
        transfer: tso          # a key of transfer_targets
      - {when: "Cable TV", goto: row4}
```
`{direct.<route>}` is replaced with that target's direct number. Unknown `goto` or `transfer` values are rejected at load time. A profile that verifies callers needs `entry_unverified`.

## Rules for wording
- One question per `ask`. Do not end a line with "anything else?". A test checks every shipped profile for both.
- Say-exactly lines are for legal and compliance wording, and for lines whose wording matters. Everything else, describe as a goal in `note`, so the call sounds natural.
- Hours are never written into the prompt text by hand. They come from `hours`, and the model reads them through the `business_hours` tool.

## Checking a profile
```bash
python -m pytest -q tests/test_phase1.py
python evals/runner.py
```
To try a profile quickly in code: `ProfileRegistry(Path("profiles"))` loads and validates all of them.

## Related
[ARCHITECTURE](ARCHITECTURE.md) · [RUNBOOK](../05-operations/RUNBOOK.md) · [PROGRESS](../03-plan/PROGRESS.md) · [INDUSTRY_CATALOG](../02-product/INDUSTRY_CATALOG.md) (what each industry's profile should hold) · [FEATURES](../02-product/FEATURES.md) · [0001](decisions/0001-profiles-are-yaml-data.md) · [0002](decisions/0002-code-decides-the-model-speaks.md) · [DESIGN_INDEX](DESIGN_INDEX.md)
