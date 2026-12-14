#!/usr/bin/env python3
"""Run an outbound campaign: load contacts, place calls inside the legal window, record outcomes.

    python scripts/outbound.py --profile demo_dental --contacts contacts.csv --purpose reminder \\
        --opening "a reminder about your appointment on {when}" [--channel sms] [--dry-run]

--dry-run (the default) only prints who would be called and why others are skipped. Real calls need
LIVEKIT_* and SIP_OUTBOUND_TRUNK_ID in the environment, a profile with `outbound.enabled: true`, and a list you have
the right to call. Nothing here has been run against a live trunk.
"""
import argparse
import asyncio
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import business_profile as bp  # noqa: E402
import outbound  # noqa: E402


class PrintDialer:
    async def place(self, campaign_id, contact, *, from_number):
        print(f"  would call contact {contact.id} (attempt {contact.attempts + 1})")
        return "dry-run"


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True)
    ap.add_argument("--contacts", required=True)
    ap.add_argument("--purpose", default="reminder")
    ap.add_argument("--opening", required=True)
    ap.add_argument("--channel", default="voice", choices=["voice", "sms"])
    ap.add_argument("--campaign", default="")
    ap.add_argument("--live", action="store_true", help="place real calls (needs LiveKit and a SIP trunk)")
    args = ap.parse_args()
    profile = bp.registry().by_id.get(args.profile)
    if profile is None or not profile.outbound.enabled:
        print("profile not found or outbound.enabled is false")
        return 2
    camp = outbound.load_campaign(args.campaign) if args.campaign else None
    camp = camp or outbound.Campaign(args.campaign or f"{args.profile}-{args.purpose}", profile, args.purpose, args.opening, args.channel,
                                     outbound.load_contacts(args.contacts))
    dialer = PrintDialer()
    if args.live:
        from livekit import api
        import outbound_call

        dialer = outbound_call.LiveKitDialer(api.LiveKitAPI(), os.environ["SIP_OUTBOUND_TRUNK_ID"], os.getenv("AGENT_NAME", "call-routing-gemini"))
    sched = outbound.Scheduler(camp, dialer)
    tick = await sched.tick(datetime.now(timezone.utc))
    outbound.save_campaign(camp)
    print(f"placed: {len(tick.placed)}  skipped: {tick.skipped}  campaign: {sched.summary()}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
