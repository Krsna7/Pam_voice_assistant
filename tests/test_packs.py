"""Industry packs (Phase 6) load, build a prompt and tool list, pass the wording audit, and make a client in one command."""
import re
import sys
from pathlib import Path

import pytest
import yaml

import business_profile as bp
import prompt
import tools
import tools_ext

ROOT = Path(__file__).resolve().parent.parent
PACKS = sorted((ROOT / "profiles" / "packs").glob("*.yaml"))
sys.path.insert(0, str(ROOT / "scripts"))


def test_there_is_a_pack_for_each_vertical():
    assert {p.stem for p in PACKS} >= {"dental", "home_services", "insurance", "law_office", "restaurant", "property_management",
                                       "auto_service", "telecom_support", "clinic", "fitness"}


@pytest.mark.parametrize("path", PACKS, ids=lambda p: p.stem)
def test_pack_loads_builds_prompt_and_tools(path):
    p = bp.load_profile_file(path)
    text = prompt.build_instructions(False, p)
    assert p.name in text and "Conversation rules" in text
    names = {t.info.name for t in [*tools.tools_for(p), *tools_ext.ext_tools_for(p)]}
    assert "take_message" in names and "end_call" in names
    for form in p.intakes:
        assert "start_intake" in names
    if p.booking.enabled:
        assert "book_appointment" in names
    raw = path.read_text()
    assert not re.search(r"\+\d{10,}", raw), "a real-looking number is in a pack"  # numbers come from the environment
    assert "api_key" not in raw.lower() and "password" not in raw.lower()


@pytest.mark.parametrize("path", PACKS, ids=lambda p: p.stem)
def test_pack_emergency_rules_route_to_a_real_target(path):
    p = bp.load_profile_file(path)
    for it in p.intakes:
        for r in it.rules:
            if r.level == "emergency":
                assert r.route in p.transfer_targets, f"{it.id}: an emergency rule with no one to connect"


def test_new_client_script_creates_a_valid_profile(tmp_path):
    import new_client
    dest, envs = new_client.make("dental", "acme_dental", "Acme Dental", "+12125550142", "America/Chicago", out_dir=tmp_path)
    p = bp.load_profile_file(dest)
    assert p.id == p.tenant_id == "acme_dental" and p.name == "Acme Dental" and p.numbers == ["+12125550142"]
    assert p.hours.timezone == "America/Chicago" and "Acme Dental" in p.disclosure.ai_line and "Example Dental" not in dest.read_text()
    assert envs and all(e.startswith("ACME_DENTAL_") for e in envs)
    with pytest.raises(SystemExit):
        new_client.make("dental", "acme_dental", "Acme Dental", out_dir=tmp_path)  # no overwrite
    with pytest.raises(SystemExit):
        new_client.make("nope", "x_client", "X", out_dir=tmp_path)
    with pytest.raises(SystemExit):
        new_client.make("dental", "Bad Id", "X", out_dir=tmp_path)
