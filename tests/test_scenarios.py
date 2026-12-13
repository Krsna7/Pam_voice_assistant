"""Runs every offline scenario in evals/scenarios (feature 7.6) as a pytest case."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))
import runner  # noqa: E402

SCENARIOS = runner.load()


def test_scenarios_exist_and_ids_are_unique():
    ids = [s["id"] for s in SCENARIOS]
    assert len(ids) >= 15 and len(ids) == len(set(ids))


@pytest.mark.parametrize("sc", SCENARIOS, ids=[s["id"] for s in SCENARIOS])
def test_scenario(sc):
    assert runner.run_scenario(sc) == []


def test_runner_catches_a_wrong_expectation():
    wrong = {"id": "X", "caller_id": "+19995550100", "steps": [], "expect": {"verified": True}}
    assert runner.run_scenario(wrong)
