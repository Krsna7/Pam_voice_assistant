#!/usr/bin/env python3
"""Load test of OUR call code (feature 7.8): many simulated calls through the router, action layer and records at once.

    python scripts/loadtest.py [calls] [concurrency]

Scope, stated plainly: this measures this repository's code (profile lookup, verification, routing, bookings, record
writing) with fake LiveKit and fake connectors. It does not test LiveKit, the speech models, the carrier or the network.
Capacity for those comes from the provider's limits and a staged live ramp (see notes/05-operations).
"""
import asyncio
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
_tmp = tempfile.mkdtemp(prefix="voice-load-")
for k in ("MESSAGES_DIR", "HANDOFFS_DIR", "INTAKES_DIR", "BOOKINGS_DIR", "CALLS_DIR", "AUDIT_DIR", "CALLERS_DIR"):
    os.environ[k] = f"{_tmp}/{k.lower()}"
os.environ["LIMITS_FILE"] = f"{_tmp}/limits.json"
os.environ["PACK_DENTAL_FRONT_DESK"] = os.environ["PACK_DENTAL_ONCALL"] = "+15550000001"

import business_profile as bp  # noqa: E402
import extras  # noqa: E402
import observability as ob  # noqa: E402
import security  # noqa: E402
import tools_ext  # noqa: E402
from tools import CallState  # noqa: E402


class Ctx:
    def __init__(self, state):
        self.userdata = state


async def one_call(i: int, profile, now) -> float:
    t0 = time.perf_counter()
    st = CallState(room=f"load-{i}", provider="load")
    st.profile, st.tenant_id, st.verified = profile, profile.tenant_id, True
    st.verification_required = False
    st.caller_e164 = f"+1415555{i % 10000:04d}"
    st.caller_key = security.caller_key(st.caller_e164)
    st.layer = extras.build_layer(st, profile, clock=lambda: now)
    ctx = Ctx(st)
    await tools_ext.check_availability._func(ctx, "cleaning", "this monday")
    first = await tools_ext.book_appointment._func(ctx, "cleaning", "2026-03-02T09:00", f"Caller {i}", "", "dr_a")
    token = first.split("confirm_token=")[1].split(".")[0].strip() if "confirm_token=" in first else ""
    await tools_ext.book_appointment._func(ctx, "cleaning", "2026-03-02T09:00", f"Caller {i}", "", "dr_a", confirm_token=token)
    ob.save_record(ob.build_record(st, {"profile": profile.id, "duration_s": 60}))
    return time.perf_counter() - t0


async def main(calls: int, conc: int) -> None:
    profile = bp.load_profile_file(ROOT / "profiles" / "packs" / "dental.yaml")
    now = datetime.fromisoformat("2026-03-02T08:00:00-05:00")
    sem = asyncio.Semaphore(conc)

    async def guarded(i):
        async with sem:
            return await one_call(i, profile, now)

    t0 = time.perf_counter()
    times = sorted(await asyncio.gather(*[guarded(i) for i in range(calls)]))
    wall = time.perf_counter() - t0
    print(f"{calls} simulated calls, {conc} at a time: {wall:.1f}s total, {calls / wall:.0f} calls/s")
    print(f"per call: p50 {times[len(times) // 2] * 1000:.0f} ms  p95 {times[int(len(times) * .95)] * 1000:.0f} ms  max {times[-1] * 1000:.0f} ms")
    print("Scope: this repository's code with fakes only; not LiveKit, models or carriers.")


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 200, int(sys.argv[2]) if len(sys.argv) > 2 else 20))
