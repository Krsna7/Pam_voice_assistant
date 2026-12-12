"""
Connect a Twilio or Telnyx SIP trunk to this agent through LiveKit SIP.

Creates (idempotently, by name):
  * a LiveKit SIP inbound trunk for your phone number(s)
  * one dispatch rule per provider that routes calls to the agent  call-routing-<provider>
  * optionally an outbound trunk (only needed for outbound dialing)

Usage:
  python scripts/setup_telephony.py                       # uses .env
  python scripts/setup_telephony.py --providers nova gemini
  python scripts/setup_telephony.py --list
"""
import argparse
import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from livekit import api

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

ALL_PROVIDERS = ["openai", "openai-live", "gemini", "nova"]


def split(value: str) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--providers", nargs="+", default=ALL_PROVIDERS, choices=ALL_PROVIDERS)
    p.add_argument("--list", action="store_true", help="list existing trunks and rules, change nothing")
    args = p.parse_args()

    carrier = os.getenv("SIP_CARRIER", "twilio").lower()  # twilio | telnyx (label only)
    numbers = split(os.getenv("SIP_PHONE_NUMBERS", ""))
    allowed = split(os.getenv("SIP_ALLOWED_ADDRESSES", ""))  # carrier IPs/CIDRs; empty = allow all
    auth_user = os.getenv("SIP_AUTH_USERNAME", "")
    auth_pass = os.getenv("SIP_AUTH_PASSWORD", "")
    prefix = os.getenv("SIP_ROOM_PREFIX", "call-")

    lk = api.LiveKitAPI()
    try:
        trunks = (await lk.sip.list_sip_inbound_trunk(api.ListSIPInboundTrunkRequest())).items
        rules = (await lk.sip.list_sip_dispatch_rule(api.ListSIPDispatchRuleRequest())).items
        if args.list:
            for t in trunks:
                print(f"trunk {t.sip_trunk_id} {t.name!r} numbers={list(t.numbers)}")
            for r in rules:
                agents = [a.agent_name for a in r.room_config.agents]
                print(f"rule  {r.sip_dispatch_rule_id} {r.name!r} trunks={list(r.trunk_ids)} agents={agents}")
            return

        if not numbers:
            sys.exit("Set SIP_PHONE_NUMBERS in .env (E.164, comma separated), e.g. +15551234567")

        trunk_name = f"{carrier}-inbound"
        trunk = next((t for t in trunks if t.name == trunk_name), None)
        if trunk is None:
            info = api.SIPInboundTrunkInfo(
                name=trunk_name,
                numbers=numbers,
                allowed_addresses=allowed,
                krisp_enabled=True,
            )
            if auth_user:
                info.auth_username, info.auth_password = auth_user, auth_pass
            trunk = await lk.sip.create_sip_inbound_trunk(api.CreateSIPInboundTrunkRequest(trunk=info))
            print(f"created inbound trunk {trunk.sip_trunk_id} for {numbers}")
        else:
            print(f"inbound trunk exists: {trunk.sip_trunk_id}")

        # One dispatch rule per provider. A rule with the same trunk and no distinct PIN is
        # ambiguous (LiveKit docs: several rules on one trunk need different PINs), so only the FIRST
        # provider is bound to the shared trunk; give each other provider its own number/trunk
        # (SIP_PHONE_NUMBERS_<PROVIDER>) to A/B several stacks at once.
        for i, prov in enumerate(args.providers):
            agent_name = f"call-routing-{prov}"
            rule_name = f"{carrier}-to-{agent_name}"
            if any(r.name == rule_name for r in rules):
                print(f"dispatch rule exists: {rule_name}")
                continue
            per_numbers = split(os.getenv(f"SIP_PHONE_NUMBERS_{prov.upper().replace('-', '_')}", ""))
            if per_numbers:
                ptrunk = await lk.sip.create_sip_inbound_trunk(
                    api.CreateSIPInboundTrunkRequest(
                        trunk=api.SIPInboundTrunkInfo(
                            name=f"{carrier}-inbound-{prov}",
                            numbers=per_numbers,
                            allowed_addresses=allowed,
                            krisp_enabled=True,
                        )
                    )
                )
                trunk_ids = [ptrunk.sip_trunk_id]
            elif i == 0:
                trunk_ids = [trunk.sip_trunk_id]
            else:
                print(f"skip {prov}: set SIP_PHONE_NUMBERS_{prov.upper().replace('-', '_')} to give it its own number")
                continue
            rule = await lk.sip.create_sip_dispatch_rule(
                # documented form: CreateSIPDispatchRuleRequest(dispatch_rule=SIPDispatchRuleInfo(...))
                api.CreateSIPDispatchRuleRequest(
                    dispatch_rule=api.SIPDispatchRuleInfo(
                        name=rule_name,
                        trunk_ids=trunk_ids,
                        rule=api.SIPDispatchRule(
                            dispatch_rule_individual=api.SIPDispatchRuleIndividual(room_prefix=f"{prefix}{prov}")
                        ),
                        room_config=api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=agent_name)]),
                    )
                )
            )
            print(f"created dispatch rule {rule.sip_dispatch_rule_id}: {trunk_ids} -> {agent_name}")

        # Twilio: the Termination SIP URI (<name>.pstn.twilio.com). Telnyx: sip.telnyx.com.
        term = os.getenv("SIP_TERMINATION_URI", "").strip() or ("sip.telnyx.com" if carrier == "telnyx" and os.getenv("SIP_OUTBOUND", "") else "")
        if term and not any(t.name == f"{carrier}-outbound" for t in (await lk.sip.list_sip_outbound_trunk(api.ListSIPOutboundTrunkRequest())).items):
            out_info = api.SIPOutboundTrunkInfo(
                name=f"{carrier}-outbound",
                address=term,
                numbers=numbers,
                auth_username=auth_user,
                auth_password=auth_pass,
            )
            if carrier == "telnyx" and auth_user:
                # LiveKit docs: without this header Telnyx may match the call by source IP only
                out_info.headers_to_attributes["X-Telnyx-Username"] = auth_user
            out = await lk.sip.create_sip_outbound_trunk(api.CreateSIPOutboundTrunkRequest(trunk=out_info))
            print(f"created outbound trunk {out.sip_trunk_id} -> {term}")
    finally:
        await lk.aclose()


if __name__ == "__main__":
    asyncio.run(main())
