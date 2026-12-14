---
tags: [operations, reliability]
---

# Reliability: health checks, capacity, failover, recovery

## Health check (9.6)
`python scripts/healthcheck.py [--json] [--live]` exits 0 (ready), 1 (blocked: do not send calls here) or 2 (ready with warnings). It checks that every profile loads, the model provider's key is set (names only are printed), the LiveKit settings exist, data folders are writable, each team a profile transfers to has a number, connector settings are present, and with `--live` that the LiveKit host accepts a connection. Use it as the container health check and before each deploy. The portal also answers `GET /api/v1/health`.

## Runbooks for the failures we can foresee
| Symptom | Likely cause | Do this |
|---|---|---|
| Calls ring and nobody answers | worker down, or LiveKit unreachable | `healthcheck.py --live`; restart the worker; if it stays down, switch the carrier's forwarding to the business's own number (see TELEPHONY.md, outage forwarding) |
| Assistant answers then goes silent | model provider outage or quota | check the provider's status page; if `FALLBACK_PROVIDER` is set the call swaps (unverified live), else calls transfer to a person after the model fails to start; change `MODEL_PROVIDER` and restart |
| Every transfer fails | wrong or missing team number, carrier refuses REFER | `healthcheck.py` (transfer_numbers); portal Integrations page; carrier transfer settings |
| Messages not arriving | nothing delivers them yet except the portal inbox and SMS/email alerts when configured | check `deliver_alerts` is scheduled; check the SMS/email connector status |
| A client's changes broke the greeting | a bad publish | portal Settings, versions, "Restore" the last good version |
| Latency alert | provider slow or worker overloaded | `scripts/latency_benchmark.py`; check worker CPU; add a worker |
| Spike of short calls | robocalls | spam filter blocklist and prefix lists in the profile; carrier-level blocking |

## Capacity planning (9.5)
`python scripts/capacity.py --calls-per-day 400 --avg-minutes 3` gives peak concurrent calls, how many workers, and SIP channels to buy. The calls-per-worker default (10) is a planning figure, **not measured**. `scripts/loadtest.py` measures this repo's own code with fakes (it showed hundreds of simulated calls per second with millisecond decisions); it does **not** include the model provider, LiveKit or the carrier, which dominate real load. Run real concurrent test calls before quoting a capacity. LiveKit Agents workers register for jobs and a load threshold; autoscaling by call count is a deploy-platform setting (not built here).

## Second carrier and carrier failover (9.7)
Not built. The design: two SIP trunks (for example Twilio and Telnyx) attached to LiveKit with the same dispatch rule; the business's number is ported to one and **forwarded on failure** to a number on the other (carrier-side "forward if unreachable"). Failover is therefore a carrier configuration, not code. Test by blocking the first trunk and placing a call. Document the two trunk ids and the forwarding in the client's record.

## Second region, backups and disaster recovery (9.8)
Not built. Plan:
- **What must survive:** profiles (in git and the portal version history), `data/` (messages, bookings, calls, callers, audit), `.env` / vault key. Everything else is rebuilt from the repo.
- **Backups:** nightly encrypted copy of `data/` and the portal folder to another region or provider; keep 30 days; test a restore monthly. A lost vault key means connector tokens must be re-authorized.
- **Recovery targets to promise only after a drill:** a second worker host in another region with the same image and `.env`, LiveKit in that region (or Cloud), the carrier pointing at the standby by forwarding. Until a drill is done, promise nothing better than "restore within hours".

## Tracing (7.13)
`TRACING=on` enables OpenTelemetry spans around every action (name and status only; personal data is dropped and masked). Set `OTEL_EXPORTER_OTLP_ENDPOINT` to ship them (needs the OTLP exporter package). Off by default and never blocks a call.

## Related
[Runbook](RUNBOOK.md) · [Security pack](SECURITY_PACK.md)
