#!/usr/bin/env python3
"""Apply each profile's retention rules (feature 6.3). Default is a dry run; --apply deletes.

    python scripts/retention.py            # what would be removed
    python scripts/retention.py --apply    # remove it (run daily from a scheduler)
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import business_profile as bp  # noqa: E402
import retention  # noqa: E402


def main() -> int:
    apply = "--apply" in sys.argv
    for pid, p in sorted(bp.registry().by_id.items()):
        counts = retention.purge(p, dry_run=not apply)
        print(f"{pid}: {'removed' if apply else 'would remove'} {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
