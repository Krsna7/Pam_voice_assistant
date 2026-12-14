"""Shared by tests: import scripts/report.py and make sample call records."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import report  # noqa: E402

from test_watch_observability import make_records  # noqa: E402

render = report.render


def records():
    return make_records(12)
