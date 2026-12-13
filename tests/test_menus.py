"""Feature 2.6: multi-level keypad menus (sub-menus, back, repeat). Offline."""
import pytest
from pydantic import ValidationError

import business_profile as bp
from test_e2e import FakeSip, patch_ctx  # noqa: F401
from test_phase1 import dental, telecom  # noqa: F401
from test_phase2 import make, open_profile, run


def menu_profile(dental, **kw):
    cfg = dict(
        menu={"1": "menu:visits", "2": "front_desk"}, menu_line="Press 1 for visits, 2 for the front desk.", debounce_s=0,
        submenus={
            "visits": bp.SubMenu(line="Press 1 for the front desk, 2 for the on-call line.", keys={"1": "front_desk", "2": "oncall"}),
        },
    )
    cfg.update(kw)
    return open_profile(dental).model_copy(update={"keypad": bp.Keypad(**cfg)})


def test_submenu_opens_then_a_key_transfers(monkeypatch, tmp_path, patch_ctx, dental):
    monkeypatch.setenv("HANDOFFS_DIR", str(tmp_path))
    sip = FakeSip()
    c, session, job, state = make(monkeypatch, patch_ctx, menu_profile(dental), verified=True, sip=sip)
    assert run(c.keypad.press("1")) == "submenu"
    assert c.keypad.path == ["visits"] and sip.requests == []
    assert "on-call line" in session.told[-1]  # the line comes from the profile
    assert run(c.keypad.press("2")) == "transferred"
    assert sip.requests[0].transfer_to.endswith("5550000008") and c.keypad.path == []


def test_back_goes_up_and_repeat_says_the_menu_again(monkeypatch, patch_ctx, dental):
    c, session, job, state = make(monkeypatch, patch_ctx, menu_profile(dental), verified=True, sip=FakeSip())
    run(c.keypad.press("1"))
    assert run(c.keypad.press("#")) == "repeat" and "on-call line" in session.told[-1]
    assert run(c.keypad.press("*")) == "back" and c.keypad.path == []
    assert "front desk, 2" in session.told[-1] or "visits" in session.told[-1]
    assert run(c.keypad.press("*")) == "repeat"  # back at the top just repeats
    assert c.keypad.path == []


def test_unmapped_key_inside_a_submenu(monkeypatch, patch_ctx, dental):
    c, session, job, state = make(monkeypatch, patch_ctx, menu_profile(dental), verified=True, sip=FakeSip())
    run(c.keypad.press("1"))
    assert run(c.keypad.press("9")) == "unmapped_key" and c.keypad.path == ["visits"]


def test_a_refused_transfer_stays_in_the_menu(monkeypatch, patch_ctx, dental):
    p = menu_profile(dental)
    p.transfer_targets["oncall"].hours = bp.Hours(weekly={}, always_open=False)
    c, session, job, state = make(monkeypatch, patch_ctx, p, verified=True, sip=FakeSip())
    run(c.keypad.press("1"))
    assert run(c.keypad.press("2")) == "target_closed" and c.keypad.path == ["visits"]


@pytest.mark.parametrize("cfg", [
    {"menu": {"1": "menu:nope"}},                                                       # unknown sub-menu
    {"menu": {"1": "menu:a"}, "submenus": {"a": bp.SubMenu(keys={"1": "menu:a"})}},      # loops into itself
    {"menu": {"*": "front_desk"}, "submenus": {"a": bp.SubMenu()}},                      # uses the back key
    {"menu": {"1": "front_desk"}, "back_key": "#", "repeat_key": "#"},                  # same key twice
    {"menu": {"1": "menu:a"}, "submenus": {
        "a": bp.SubMenu(keys={"1": "menu:b"}), "b": bp.SubMenu(keys={"1": "menu:c"}),
        "c": bp.SubMenu(keys={"1": "menu:d"}), "d": bp.SubMenu()}},                     # four levels
])
def test_bad_menus_are_rejected(cfg):
    with pytest.raises(ValidationError):
        bp.Keypad(**cfg)


def test_profile_checks_submenu_targets(dental):
    data = dental.model_dump()
    data["keypad"] = {"menu": {"1": "menu:a"}, "submenus": {"a": {"keys": {"1": "nowhere"}}}}
    with pytest.raises(ValidationError):
        bp.BusinessProfile(**data)
    data["keypad"]["submenus"]["a"]["keys"]["1"] = "front_desk"
    bp.BusinessProfile(**data)


def test_prompt_mentions_submenus(dental):
    import prompt
    text = prompt.build_instructions(True, menu_profile(dental), None)
    assert "sub-menu" in text and "do not invent options" in text
