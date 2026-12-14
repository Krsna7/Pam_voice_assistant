#!/usr/bin/env python3
"""Latency from real calls, with the scope stated (feature 7.7, 17.8).

It reads the reply times the speech models reported on calls already made (data/calls). It does NOT generate load and
does not measure the phone network or the caller's device: the figure is model-reported end-to-end time inside LiveKit.
Fewer than 30 calls per provider is reported as "too few to compare".
"""
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import observability as ob  # noqa: E402


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else None


def main() -> int:
    recs = [r for r in ob.load_records(sys.argv[1] if len(sys.argv) > 1 else "") if r.get("latency_avg_s")]
    print("Scope: model-reported end-to-end reply time per call (average of a call's replies), from saved call records.")
    for prov in sorted({r["provider"] for r in recs}):
        v = [r["latency_avg_s"] for r in recs if r["provider"] == prov]
        note = "too few to compare (need 30)" if len(v) < 30 else ""
        print(f"{prov}: {len(v)} calls  p50 {pct(v, .5):.2f}s  p95 {pct(v, .95):.2f}s  mean {statistics.mean(v):.2f}s  budget {ob.LATENCY_BUDGET_S}s  {note}")
    if not recs:
        print("No calls with latency yet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
