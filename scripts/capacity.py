#!/usr/bin/env python3
"""Capacity planning (feature 9.5): how many calls at once, how many workers, what it costs, from numbers you give it.

    python scripts/capacity.py --calls-per-day 400 --avg-minutes 3 --peak-share 0.15 --peak-hours 2

Peak concurrent calls = calls in the peak window x average minutes / (peak hours x 60), plus a safety margin. A worker process
is sized by `--calls-per-worker` (default 10: a PLANNING figure, not measured. Measure it with scripts/loadtest.py on your
hardware, then on real calls). Model cost is only computed if you pass --cost-per-minute.
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]


def plan(calls_per_day: float, avg_minutes: float, peak_share: float = 0.15, peak_hours: float = 2.0, margin: float = 0.3,
         calls_per_worker: int = 10, cost_per_minute: float = 0.0, days: int = 30) -> dict:
    if min(calls_per_day, avg_minutes, peak_hours, calls_per_worker) <= 0 or not 0 < peak_share <= 1:
        raise ValueError("all inputs must be positive and peak_share between 0 and 1")
    peak_calls = calls_per_day * peak_share
    concurrent = peak_calls * avg_minutes / (peak_hours * 60)
    planned = math.ceil(concurrent * (1 + margin))
    minutes = calls_per_day * avg_minutes * days
    return {"peak_concurrent": round(concurrent, 1), "planned_concurrent": planned, "workers": max(2, math.ceil(planned / calls_per_worker)),
            "minutes_per_month": round(minutes), "model_cost_per_month": round(minutes * cost_per_minute, 2),
            "sip_trunk_channels": planned, "note": "Run two or more workers so one can restart without dropping calls. Telephony and LiveKit fees are not included."}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--calls-per-day", type=float, required=True)
    ap.add_argument("--avg-minutes", type=float, required=True)
    ap.add_argument("--peak-share", type=float, default=0.15)
    ap.add_argument("--peak-hours", type=float, default=2.0)
    ap.add_argument("--margin", type=float, default=0.3)
    ap.add_argument("--calls-per-worker", type=int, default=10)
    ap.add_argument("--cost-per-minute", type=float, default=None, help="dollars per call minute, from your own call records")
    a = ap.parse_args()
    cpm = a.cost_per_minute or 0.0  # no guess: take it from real call records (scripts/report.py prints the cost per minute)
    out = plan(a.calls_per_day, a.avg_minutes, a.peak_share, a.peak_hours, a.margin, a.calls_per_worker, cpm)
    for k, v in out.items():
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
