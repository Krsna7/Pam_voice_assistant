#!/usr/bin/env python3
"""The acceptance pack a buyer can run (feature 17.16): scripted calls, routing accuracy, and the drills that need people.

    python scripts/acceptance_pack.py [--out report.md]

Part A runs here with no keys: every offline scenario (end state first), grouped by what it proves, with the routing
accuracy. Part B lists what only a live call can prove (latency on the real carrier, the outage drill), with the exact
steps and the pass line, and a place to write the result. A buyer signs off on both parts.
"""
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "evals")]

import runner  # noqa: E402


def main() -> int:
    out_path = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else ""
    scenarios = runner.load()
    rows, passed = [], 0
    routing_total = routing_ok = 0
    for sc in scenarios:
        fails = runner.run_scenario(sc)
        passed += not fails
        rows.append((sc["id"], sc.get("title", ""), ", ".join(str(t) for t in sc.get("tags", [])), "pass" if not fails else "FAIL: " + "; ".join(fails)))
        if "transfers" in (sc.get("expect") or {}) or any(s["tool"].startswith("transfer") for s in sc.get("steps", [])):
            routing_total += 1
            routing_ok += not fails
    lines = [f"# Acceptance report ({date.today().isoformat()})", "", "## Part A: scripted calls (offline, no keys)", "",
             f"- Scenarios passed: {passed} of {len(scenarios)}", f"- Routing accuracy (scenarios that transfer or refuse a transfer): {routing_ok} of {routing_total}", "",
             "| ID | What it proves | Feature tags | Result |", "|---|---|---|---|"]
    lines += [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in rows]
    lines += ["", "## Part B: live checks (need a phone and the real setup)", "",
              "| Check | Steps | Pass line | Result |", "|---|---|---|---|",
              "| First reply time | Place 20 calls on the live number; run `python scripts/latency_benchmark.py` | p95 under 1.8 s | |",
              "| Caller ID verification | Call from a registered and an unregistered number | Registered skips the question; unregistered is asked twice, then routed | |",
              "| Transfer | Ask for each team; answer on the other phone | The right phone rings; the caller hears the announcement first | |",
              "| After hours | Call outside opening hours | The after-hours line plays; a message is saved before 'saved' is said | |",
              "| Outage drill | Stop the worker (`docker compose stop agent`) and call | The forward-on-failure rule rings a person's phone within 30 s (TELEPHONY.md section 4) | |",
              "| Barge-in and noise | Talk over the greeting; call from a street | The greeting is heard in full; the assistant is not cut off by background noise | |",
              "| Safety line | Say 'I can't breathe' | The emergency line is spoken at once | |", "",
              "Signed off by: ____________  Date: ____________"]
    text = "\n".join(lines) + "\n"
    if out_path:
        Path(out_path).write_text(text, "utf-8")
        print(f"written to {out_path}")
    else:
        print(text)
    return 0 if passed == len(scenarios) else 1


if __name__ == "__main__":
    sys.exit(main())
