# Pam Voice Assistant

A phone voice agent for call-routing IVR, built on [LiveKit Agents](https://docs.livekit.io/agents/). It answers inbound SIP calls, checks the caller against a registered-number list, and routes them to **PTS**, **TSO** or **Billing**. One codebase runs on four speech models, so you can compare them on the same script and tools.

| `MODEL_PROVIDER` | Model | Default (env var) | Credentials |
|---|---|---|---|
| `openai` | OpenAI Realtime | `gpt-realtime-2.1` (`OPENAI_REALTIME_MODEL`) | `OPENAI_API_KEY` |
| `openai-live` | OpenAI GPT-Live (full duplex) | `gpt-live-1` (`GPT_LIVE_MODEL`) | `OPENAI_API_KEY` |
| `gemini` | Gemini Live | `gemini-3.8-live` or `gemini-4-live` (`GEMINI_MODEL`) | `GOOGLE_API_KEY` |
| `nova` | Amazon Nova Sonic 2 / 2.5 | `2.5` (`NOVA_VERSION`) | AWS credentials with Bedrock access (us-east-1) |

> Model names are plain environment variables, so any value your installed plugin accepts will work. Confirm the defaults against each provider's current documentation before relying on them.

## Contents
- [Features](#features)
- [How a call works](#how-a-call-works)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Phone numbers (Twilio / Telnyx)](#phone-numbers-twilio--telnyx)
- [Browser testing](#browser-testing)
- [A/B testing the models](#ab-testing-the-models)
- [Backend API (optional)](#backend-api-optional)
- [Deployment](#deployment)
- [Testing](#testing)
- [Project layout](#project-layout)
- [Documentation](#documentation)
- [Security and privacy](#security-and-privacy)

## Features
- **Caller-ID verification in code.** The worker checks `sip.phoneNumber` against the backend or a CSV before the model says a word. Numbers are compared in international (E.164) form; set `DEFAULT_COUNTRY_CODE` for callers who dial without a `+`.
- **Rules the model cannot skip.** Unverified callers get two tries to say their number, and transfers are refused until the caller is verified or has used both tries.
- **SIP transfers** to PTS, TSO or Billing by REFER. The agent waits for the hold message to finish playing first, so the caller hears the fallback number.
- **Call control independent of the model.** Silence check-ins, a call-length limit, and an automatic transfer to TSO if the speech model fails.
- **One summary line per call.** Provider, verification, attempts, route, transfer result, end reason, duration, time to first audio, reply latency and token usage. Phone numbers are never logged.
- **Four speech models** behind one script and one set of tools.
- **Optional FastAPI backend** for customer lookup and case records.
- **Offline test suite.** No LiveKit, model or carrier calls.

## How a call works
```mermaid
flowchart TD
    A[Caller dials your number] --> B[Carrier SIP trunk]
    B --> C[LiveKit SIP]
    C --> D[LiveKit room + dispatch rule]
    D --> E[Worker: src/agent.py]
    E --> F{Caller ID registered?}
    F -- yes --> G[Model greets: How may I assist?]
    F -- no --> H[Model asks for the phone number]
    H --> I{Valid? max 2 tries}
    I -- yes --> G
    I -- no --> J[Ask: registered recently?]
    G --> K[Route by issue]
    J --> K
    K --> L[PTS]
    K --> M[TSO]
    K --> N[Billing]
```

1. The worker waits for the caller and checks their caller ID against the backend or CSV.
2. The model starts already knowing the result and says the opening line.
3. Unverified callers get two tries; the tool refuses a third.
4. After `SILENCE_TIMEOUT_SECONDS` (10) of quiet, the agent checks the caller is still there and repeats its question `SILENCE_REPROMPTS` (1) times, then says goodbye and hangs up.
5. After `MAX_CALL_SECONDS` (600) the caller is told and transferred to TSO. If the transfer fails, the call is ended.
6. If the speech model fails, at start or mid-call, the caller is transferred to TSO without speech, since the model is gone. If that fails, the call is ended.
7. When the call ends, one `[call_summary]` JSON log line is written.

The script itself (Rows 1 to 6) is in [src/prompt.py](src/prompt.py).

## Quick start

### Requirements
- Python 3.12 (Nova Sonic needs 3.12 or newer)
- A [LiveKit](https://livekit.io) project (Cloud or self-hosted)
- Credentials for the speech model you choose
- For phone calls: a Twilio or Telnyx number (see [TELEPHONY.md](TELEPHONY.md))

### Install
macOS / Linux:
```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp env.example .env
cp data/registered_numbers.sample.csv data/registered_numbers.csv
```

Windows (PowerShell):
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy env.example .env
copy data\registered_numbers.sample.csv data\registered_numbers.csv
```

Edit `.env` with your LiveKit keys and the credentials for your chosen provider. `data/registered_numbers.csv` is git-ignored so a real customer list is never committed.

### Run
```bash
python src/agent.py start                              # uses MODEL_PROVIDER from .env
MODEL_PROVIDER=nova python src/agent.py start          # override for one run (macOS / Linux)
```
```powershell
$env:MODEL_PROVIDER="nova"; python src\agent.py start  # Windows
```

The worker registers under the agent name `call-routing-<provider>` (or `AGENT_NAME` if set). Create a LiveKit dispatch rule with that agent name for phone calls, or run `python scripts/setup_telephony.py` ([TELEPHONY.md](TELEPHONY.md)).

## Configuration
All settings are environment variables; [env.example](env.example) documents every one. The main groups:

| Group | Variables |
|---|---|
| Provider | `MODEL_PROVIDER`, `AGENT_NAME`, `LIVEKIT_AGENT_PORT` |
| LiveKit | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` |
| Models | `OPENAI_API_KEY`, `OPENAI_REALTIME_MODEL`, `GPT_LIVE_MODEL`, `GOOGLE_API_KEY`, `GEMINI_MODEL`, `NOVA_VERSION`, `AWS_*`, voice settings |
| Audio | `NOISE_CANCELLATION`, `SIP_ONLY` |
| Verification | `REGISTERED_NUMBERS_FILE`, `REGISTERED_PHONE_NUMBERS`, `API_BASE_URL`, `BACKEND_API_KEY`, `API_TIMEOUT_SECONDS` |
| Routing | `TRANSFER_TO_PTS`, `TRANSFER_TO_TSO`, `TRANSFER_TO_BILLING` (E.164, `tel:` or `sip:`), `TRANSFER_PLAYOUT_TIMEOUT` |
| Fallback numbers read to callers | `PTS_DIRECT_NUMBER`, `TSO_DIRECT_NUMBER`, `BILLING_DIRECT_NUMBER` |
| Call control | `SILENCE_TIMEOUT_SECONDS`, `SILENCE_REPROMPTS`, `MAX_CALL_SECONDS` |
| Telephony script | `SIP_CARRIER`, `SIP_PHONE_NUMBERS`, `SIP_AUTH_*`, `SIP_ROOM_PREFIX` |

If a transfer target is unset, the tool returns an error and the agent reads out the direct number instead of failing silently.

## Phone numbers (Twilio / Telnyx)
Calls reach the agent as **carrier SIP trunk → LiveKit SIP → LiveKit room → this worker**. Nothing in the agent changes between carriers. Setup for both is in [TELEPHONY.md](TELEPHONY.md); the LiveKit side is scripted:

```bash
python scripts/setup_telephony.py          # inbound trunk + one dispatch rule per model
python scripts/setup_telephony.py --list   # inspect what exists
```

## Browser testing
1. Start the worker with `SIP_ONLY=false`, otherwise it ignores browser participants.
2. Run `python src/generate_token.py` with the same `MODEL_PROVIDER` and `AGENT_NAME` as the worker. Each run creates a fresh room (`test-xxxxxxxx`) and asks LiveKit to dispatch the agent into it. Optional arguments: `[room] [participant] [agent_name]`.
3. Serve the client with `python -m http.server 5500`, open `test_client.html`, connect, and paste the token.

A browser has no SIP caller, so the caller counts as unverified and transfers return `error`. The agent then reads out the direct number. That is expected.

## A/B testing the models
Each provider registers as its own agent: `call-routing-openai`, `-openai-live`, `-gemini`, `-nova`. Run one worker per provider on different `LIVEKIT_AGENT_PORT` values, and point a separate dispatch rule or phone number at each. Every stack then gets the same script and tools, and each call writes a comparable `[call_summary]` line.

```bash
MODEL_PROVIDER=gemini GEMINI_MODEL=gemini-4-live LIVEKIT_AGENT_PORT=8083 python src/agent.py start
```

Requires `livekit-agents>=1.9.2`.

## Backend API (optional)
`backend/main.py` is a small FastAPI service. Set `API_BASE_URL` to use it; otherwise the agent reads the local CSV.

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness check |
| `GET /customers/lookup?phone=` | Is this number registered? |
| `POST /cases` | Append a case record |

The agent and backend share `REGISTERED_NUMBERS_FILE` and `BACKEND_API_KEY`; set the same values on both. Requests use `Authorization: Bearer <BACKEND_API_KEY>`. If the key is unset, the backend accepts unauthenticated requests and logs a warning.

## Deployment
**LiveKit Cloud:**
```bash
lk agent create
lk agent deploy            # add secrets with --secrets-file .env
```

The agent image does not include `data/`. Set `API_BASE_URL` (and `BACKEND_API_KEY`) so callers are verified against the backend. Without a backend or the CSV, every caller is treated as unregistered, and the worker warns at startup.

**Docker:** [Dockerfile](Dockerfile) builds the worker from `requirements.lock` and runs it as a non-root user. After editing `requirements.txt`, regenerate the lock:
```bash
uv pip compile --universal --python-version 3.12 --annotation-style line requirements.txt -o requirements.lock
```

**Local LiveKit server (optional):** `docker compose up` uses [config/livekit.yaml](config/livekit.yaml). Set `NODE_IP` (your machine's LAN address) and `LIVEKIT_KEYS` (a `key: secret` pair you choose) in `.env`; compose passes them to the server, so the config file holds no address or secret. Use a long random secret, and a managed LiveKit deployment in production.

## Business profiles
One business is one YAML file in `profiles/`: dialed numbers, name, greeting, disclosure and recording-consent lines, voice, hours, holidays, closures, locations, services, transfer targets, languages, glossary and the call flow. The worker picks the profile from the number the caller dialed (`sip.trunkPhoneNumber`) and falls back to the profile marked `default: true`. Hours, holidays and who can be transferred to are decided in code; the model is only told the result. Real phone numbers are never written in a profile: name an environment variable with `number_env`. `profiles/frontier_telecom.yaml` is the original IVR; `profiles/demo_dental.yaml` is a fictional second business. A profile that fails validation stops the worker at startup.

## Testing
```bash
pip install pytest pyyaml
python -m pytest -q
```
The suite is offline: it makes no real LiveKit, model or carrier calls. It covers phone-number rules, caller verification, transfers, the backend API, model factories, call control, the prompt, and the worker entrypoint.

## Project layout
```
src/
  agent.py          Worker: verifies the caller, then starts the chosen model
  prompt.py         Shared IVR script (verify, then route to PTS / TSO / Billing)
  tools.py          Verification and SIP-transfer tools
  call_control.py   Silence, call-length limit, model-failure fallback, call summary
  generate_token.py Browser test token
backend/            Optional FastAPI customer-lookup and case API
scripts/            LiveKit SIP trunk and dispatch-rule setup
data/               Sample registered numbers (the real list is git-ignored)
config/             Local LiveKit server config
tests/              Offline test suite
profiles/           One YAML file per business (data, not code)
evals/              Offline scenario runner and scenarios
notes/              All project documentation: plans, architecture, build record, research (start at notes/README.md)
test_client.html    Browser test client
```

## Documentation
| File | Contents |
|---|---|
| [TELEPHONY.md](TELEPHONY.md) | Twilio and Telnyx trunk setup |
| [TODO.md](TODO.md) | Roadmap and feature sourcing |
| [notes/00-START_HERE.md](notes/00-START_HERE.md) | Walk-through and how to read the project notes |
| [notes/README.md](notes/README.md) | Index of the project documentation |
| [notes/03-plan/PROGRESS.md](notes/03-plan/PROGRESS.md) | What is built, phase by phase |
| [notes/04-design/ARCHITECTURE.md](notes/04-design/ARCHITECTURE.md) | How a call flows through the code |
| [notes/04-design/PROFILES.md](notes/04-design/PROFILES.md) | How to write a business profile |
| [notes/05-operations/RUNBOOK.md](notes/05-operations/RUNBOOK.md) | Run, test and debug |
| [notes/02-product/FEATURES.md](notes/02-product/FEATURES.md) | Full feature catalog with status |
| [notes/07-research/OPEN_SOURCE_LANDSCAPE.md](notes/07-research/OPEN_SOURCE_LANDSCAPE.md) | Notes on comparable open-source voice-agent projects |

## Security and privacy
- Never commit `.env`; `.gitignore` excludes it. Rotate any key that has been shared.
- Call summaries never contain phone numbers.
- Keep the real registered-number list out of version control; use the sample file as a template.
- Transfers only go to the configured `TRANSFER_TO_*` targets; the model cannot choose a destination.
- Recording, consent and data-retention rules vary by region. Review them before taking real calls.

## License
No license file is included yet. Add one before sharing the code for reuse.
