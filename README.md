# Unified LiveKit Voice Agent (OpenAI Realtime / GPT-Live, Gemini Live, Amazon Nova Sonic)

One codebase for the "My Premium Tech Pro" / Frontier call-routing IVR. Pick the speech model with `MODEL_PROVIDER`; model versions are plain env vars, so any slug your plugin version accepts works.

| `MODEL_PROVIDER` | Model (set via) | Needs |
|---|---|---|
| `openai` | OpenAI Realtime, default `gpt-realtime-2.1` (`OPENAI_REALTIME_MODEL`) | `OPENAI_API_KEY` |
| `openai-live` | OpenAI GPT-Live full-duplex, default `gpt-live-1` (`GPT_LIVE_MODEL`) | `OPENAI_API_KEY` |
| `gemini` | Gemini Live: `gemini-3.8-live`, `gemini-4-live` (`GEMINI_MODEL`) | `GOOGLE_API_KEY` |
| `nova` | Amazon Nova Sonic 2 or 2.5 (`NOVA_VERSION`) | AWS credentials with Bedrock access (us-east-1) |

## Layout
- `src/agent.py` – worker; checks the caller ID, then starts the session for the chosen model
- `src/prompt.py` – shared IVR script (verify caller, route to PTS / TSO / billing)
- `src/tools.py` – shared tools: caller verification (CSV or backend API) and SIP transfers
- `src/call_control.py` – silence handling, call-length limit, model-failure fallback, per-call summary log
- `src/generate_token.py`, `test_client.html` – browser testing
- `data/registered_numbers.csv` – registered-number allowlist
- `backend/` – optional FastAPI customer-lookup/case API (set `API_BASE_URL` to use it)
- `docker-compose.yml`, `config/` – optional local LiveKit server
- `requirements.txt` – what we depend on; `requirements.lock` – exact versions the Docker image installs

## Setup
```powershell
py -3.12 -m venv venv312
.\venv312\Scripts\Activate.ps1
pip install -r requirements.txt
copy env.example .env      # then fill it in
copy data\registered_numbers.sample.csv data\registered_numbers.csv   # the real list is git-ignored
```

## Run
```powershell
python src\agent.py start          # uses MODEL_PROVIDER from .env
$env:MODEL_PROVIDER="nova"; python src\agent.py start   # override per run
```
Phone calls: create a LiveKit dispatch rule whose agent name equals `AGENT_NAME`.

Browser testing:
1. Start the worker with `SIP_ONLY=false` (otherwise it ignores browser participants).
2. Run `python src\generate_token.py` with the same `MODEL_PROVIDER` / `AGENT_NAME` as the worker. The token asks
   LiveKit to dispatch `call-routing-<provider>` into the room; the worker uses an explicit agent name, so it never
   joins a room on its own. Each run makes a fresh room (`test-xxxxxxxx`), because the dispatch only applies when
   the token's join creates the room. Optional arguments: `[room] [participant] [agent_name]`.
3. Serve `test_client.html` (`python -m http.server 5500`), connect, and paste the token.

In the browser there is no SIP caller, so the caller counts as unverified and transfers return "error"
(the agent then reads out the direct number). That is expected.

Phone numbers (Twilio or Telnyx): see TELEPHONY.md.

LiveKit Cloud deploy: `lk agent create`, then `lk agent deploy` (Dockerfile included; add secrets via `--secrets-file .env`).
The agent image does not include `data/`: set `API_BASE_URL` (and `BACKEND_API_KEY`) so it verifies callers against
the backend. Without either a backend or the CSV, every caller is treated as unregistered (the worker warns at startup).
After editing `requirements.txt`, regenerate the lock:
`uv pip compile --universal --python-version 3.12 --annotation-style line requirements.txt -o requirements.lock`.

## What happens on a call
1. The worker waits for the caller and checks their caller ID (`sip.phoneNumber`) against the backend or CSV, in code,
   before the model says anything. Only US/Canada numbers are accepted.
2. The model starts already knowing the result and says the Row 1 line.
3. Unverified callers get two tries at saying their number; the tool refuses a third. Transfers are refused (tool
   returns "not_verified") until the caller is verified or has used both tries (the Row 2A path).
4. Silence: after `SILENCE_TIMEOUT_SECONDS` (10) of quiet, the agent checks the caller is still there and repeats its
   question, `SILENCE_REPROMPTS` (1) times, then says goodbye and hangs up.
5. After `MAX_CALL_SECONDS` (600) the caller is told and transferred to TSO (hung up if the transfer fails).
6. If the speech model fails (at start or mid-call), the caller is transferred to TSO straight away, without
   speech since the model is gone (hung up if the transfer fails).
7. When the call ends, one `[call_summary]` JSON log line records provider, verification, attempts, route, transfer
   result, end reason, duration, time to first audio, reply latency and token usage. It never contains phone numbers.
   Compare these lines across the four stacks for the A/B test.

## Tests
```powershell
pip install pytest
python -m pytest -q
```
Offline: no real LiveKit, model or carrier calls.

## Notes
- Transfer targets: `TRANSFER_TO_PTS/TSO/BILLING` (E.164 or `tel:`/`sip:`). Unset targets make the tool return "error" and the agent gives the direct number instead of failing silently.
- Direct numbers read to callers: `PTS_DIRECT_NUMBER`, `TSO_DIRECT_NUMBER`, `BILLING_DIRECT_NUMBER`.
- Before a transfer, the tool waits for the transfer message to finish playing (at most `TRANSFER_PLAYOUT_TIMEOUT`
  seconds, default 15), so the caller hears the whole message including the fallback number.
- Backend: the agent and `backend/main.py` share `REGISTERED_NUMBERS_FILE` and `BACKEND_API_KEY`. Set the same values on
  both. The old names `API_KEY` (agent) and `REGISTERED_NUMBERS_CSV` (backend) still work.
- Never commit `.env`; `.gitignore` already excludes it. Rotate any keys from the old projects.

## A/B testing the stacks
Each provider registers as its own agent (`call-routing-openai`, `-openai-live`, `-gemini`, `-nova`). Run one worker per provider (use different `LIVEKIT_AGENT_PORT`s) and point a separate LiveKit dispatch rule / phone number at each, so every stack gets the same script and tools.
```powershell
$env:MODEL_PROVIDER="gemini"; $env:GEMINI_MODEL="gemini-4-live"; $env:LIVEKIT_AGENT_PORT="8083"; python src\agent.py start
```
Requires `livekit-agents>=1.9.2` (older versions lack GPT-Live, Gemini 3.8/4 and Nova 2.5). Nova needs Python 3.12+.
