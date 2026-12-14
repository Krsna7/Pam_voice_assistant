#!/usr/bin/env python3
"""A plain-text report from the saved call records (features 7.9, 7.12, 17.18, 17.20): volume, outcomes, cost, alerts.

    python scripts/report.py [tenant] [--days 7]
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import observability as ob  # noqa: E402


def render(records: list[dict]) -> str:
    a = ob.aggregate(records)
    if not a["calls"]:
        return "No calls in this period."
    out = [f"Calls: {a['calls']}   Minutes: {a['minutes']}", f"Outcomes: {a['outcomes']}",
           f"Transfer rate {a['transfer_rate']:.0%}   Containment {a['containment']:.0%}   Fallbacks {a['fallbacks']}   After-hours calls {a['after_hours']}",
           f"Average reply time: {a['avg_latency_s']}s (budget {ob.LATENCY_BUDGET_S}s)   Cost per call ${a['cost_per_call']}   per minute ${a['cost_per_minute']}",
           "Monthly estimate at this cost per minute: " + ", ".join(f"{m} min: ${c}" for m, c in ob.monthly_estimate(a['cost_per_minute']).items()),
           f"Quality tags: {a['tags']}"]
    for row in ob.compare_providers(records):
        out.append(f"  provider {row['provider']}: {row['calls']} calls, containment {row['containment']:.0%}, latency {row['avg_latency_s']}, ${row['cost_per_call']}/call, errors {row['error_rate']:.0%} {row['note']}")
    for al in ob.evaluate_alerts(records):
        out.append(f"ALERT [{al['level']}] {al['text']}")
    out.append("")
    out.append("What the numbers mean:")
    out += [f"  {k}: {v}" for k, v in a["definitions"].items()]
    return "\n".join(out)


def main() -> int:
    args = [x for x in sys.argv[1:] if not x.startswith("--")]
    days = int(sys.argv[sys.argv.index("--days") + 1]) if "--days" in sys.argv else 7
    tenant = args[0] if args and not args[0].isdigit() else ""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    print(render(ob.load_records(tenant, since=since)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
