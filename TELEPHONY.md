# Twilio / Telnyx connection

Calls reach the agent as **carrier SIP trunk -> LiveKit SIP -> LiveKit room -> this worker**. The worker reads the
caller's number from the participant attribute `sip.phoneNumber`, and transfers with SIP REFER
(`TransferSIPParticipant`), so nothing in the agent changes between carriers.

Written against the docs as of 2026-12-12 (LiveKit telephony docs, Twilio Elastic SIP Trunking, Telnyx SIP Trunking).
Re-check the linked pages if a console label looks different.

## 1. LiveKit side (scripted)
Set `SIP_CARRIER`, `SIP_PHONE_NUMBERS`, optionally `SIP_AUTH_*` in `.env`, then:
```powershell
python scripts\setup_telephony.py          # inbound trunk + one dispatch rule per model
python scripts\setup_telephony.py --list   # inspect
```
Your SIP endpoint is `<project subdomain>.sip.livekit.cloud` (Project settings, or `lk project list --json`, drop the
`p_` from `ProjectId`). Region-pinned: `<subdomain>.us.sip.livekit.cloud`.

The script creates an inbound trunk (`name`, `numbers`) and a dispatch rule (`dispatch_rule_individual`, room prefix
`call-<provider>`) with `room_config.agents[].agent_name = call-routing-<provider>` so the right worker is dispatched.
Each rule routes a call to a fresh room; the agent must be running (`python src\agent.py start`) with that agent name.

## 2a. Twilio (Elastic SIP Trunking)
Console: **Communications > Elastic SIP Trunking > Trunks**.
1. Create a trunk. Under **Termination** set a SIP URI `<name>.pstn.twilio.com` (outbound only) and add authentication
   (a Credential List, and/or an IP ACL; if both are set, both are enforced).
2. **Origination** (inbound): add URI `sip:<project>.sip.livekit.cloud;transport=tcp`, priority 1, weight 1.
   `;transport=tcp` is required. `sips:` is not supported; for TLS use `;transport=tls`.
3. **Numbers**: associate your Twilio number with the trunk.
4. **General settings -> Call Transfers (SIP REFER)**: enable it, and enable **transfers to the PSTN**. Without this,
   `transfer_to_pts/tso/billing` fail. "Caller ID for Transfer Target" defaults to *Transferee*.
   Transfers are free to start, the child call is billed. Early media and 911/933 transfers are not supported.
5. Outbound only: put the same credential list username/password in `SIP_AUTH_*` and the termination URI in
   `SIP_TERMINATION_URI`.
6. Secure Trunking: TLS 1.2+ only; if enabled, unencrypted calls are rejected and Origination must use `transport=tls`.

CLI equivalent (from the LiveKit guide): `twilio api trunking v1 trunks create --friendly-name ... --domain-name
"<name>.pstn.twilio.com"`, then `... origination-urls create --sip-url "sip:<endpoint>;transport=tcp" --weight 1
--priority 1 --enabled`, then `... trunks phone-numbers create`.

## 2b. Telnyx (SIP Trunking, FQDN connection)
Portal -> Voice -> SIP Trunking / Connections (connection page: `portal.telnyx.com/#/voice/connections`). Paid account
required.
1. Create an **FQDN** connection (`POST /v2/fqdn_connections`): active, SIP transport **TCP**, inbound number formats
   `+E.164` (ANI) and `+e164` (DNIS). For outbound add credentials and an Outbound Voice Profile.
2. Add the LiveKit endpoint as an FQDN (`POST /v2/fqdns`): `fqdn = <project>.sip.livekit.cloud`, port 5060,
   `dns_record_type = a`.
3. Assign your number to the connection (`PATCH /v2/phone_numbers/<id>` with `connection_id`).
4. Transfers: SIP REFER must be enabled on the Telnyx account (see LiveKit's troubleshooting page); the transferred leg
   must carry a `Diversion` header with a Telnyx number. Optional "Confirm blind transfer" on the connection gives
   transfer status. I could not confirm a per-connection "Enable SIP REFER" toggle in Telnyx's docs: ask Telnyx support
   or check your connection's Advanced settings.
5. Outbound only (`SIP_OUTBOUND=1`, `SIP_AUTH_*`): LiveKit outbound trunk `address = sip.telnyx.com` with
   `headers_to_attributes = {"X-Telnyx-Username": "<username>"}` (the script sets this). Without it Telnyx may match the
   call to a connection by source IP only.
6. Codecs: keep **G.711U** for compatibility; G.722 (HD voice, US only) is optional.
7. Firewalls: allow-list your SIP region's Telnyx IPs (`https://sip.telnyx.com/voice.json`) via `SIP_ALLOWED_ADDRESSES`.

## 3. Verify
Call the number. Worker logs show `[entrypoint] room=call-<provider>... provider=<provider>`, then `[auto_verify_caller]`.
If the caller's number is hidden (`hide_phone_number` on the dispatch rule, or the carrier sends no caller ID) the agent
falls back to asking for the number.

## 4. When the assistant is down (feature 17.4)
No code in this project can answer a call if the worker, LiveKit or the model provider is unreachable, so the forward
has to be set at the carrier, ahead of time. Do this before any real business uses the number:
1. In the carrier's console, set a **failover or call-forwarding rule** on the number or trunk that sends the call to a
   human number (the front desk or an answering service) when the SIP destination does not answer, is unreachable, or
   returns an error. Both Twilio and Telnyx offer failover on their trunks; the exact setting name and where it lives
   change, so check the carrier's current documentation. It is not verified here.
2. Use a number that is **not** the assistant's own number, and keep it in the carrier console, not in this repo.
3. Test it: stop the worker, call the number, and confirm a person's phone rings. Start the worker again and confirm the
   assistant answers. Repeat after any change to the trunk.
4. A call that connects and then the model fails is a different case: the code transfers to the profile's
   `fallback_route`, and with `FALLBACK_PROVIDER` set LiveKit first tries the second speech model.

## Notes
- Several dispatch rules on one trunk need different PINs. Simplest way to A/B models: one number per model
  (`SIP_PHONE_NUMBERS_<PROVIDER>`).
- `sip.trunkPhoneNumber` is the number the caller dialed; the agent never uses it for verification.
- Transfers need an answered call (LiveKit answers once the agent publishes audio) and a trunk with REFER enabled.
  Twilio replies 202 Accepted to REFER.
- Twilio Media Streams (`<Connect><Stream>`) and Telnyx WebSocket streaming still exist and are current, but they bypass
  LiveKit (no shared tools or SIP transfers), so this project does not use them.
