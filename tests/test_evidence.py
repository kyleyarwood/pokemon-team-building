from vgc_meta.live.evidence import MonSpeedState, SpeedBounds, TurnStart, update_bounds
from vgc_meta.live.species import match_species


def prio(move_id):
    return {"fakeout": 3, "protect": 4}.get(move_id, 0)


def start(**kw):
    mons = {
        "p1a": MonSpeedState("us", "lopunny", raw_speed=136),
        "p1b": MonSpeedState("us", "grimmsnarl", raw_speed=80),
        "p2a": MonSpeedState("them", "decidueye"),
        "p2b": MonSpeedState("them", "azumarill"),
    }
    for k, v in kw.get("mods", {}).items():
        for attr, val in v.items():
            setattr(mons[k], attr, val)
    return TurnStart(mons, {"us": kw.get("tw_us", False), "them": kw.get("tw_them", False)}, kw.get("tr", False))


def ev(*lines):
    return [line.split("|") for line in lines]


def test_them_first_gives_lower_bound_and_slower_gives_upper():
    b = SpeedBounds()
    update_bounds(b, start(), ev(
        "|move|p2a: Decidueye|Leaf Storm|p1b: Grimmsnarl",
        "|move|p1a: Lopunny|Return|p2b: Azumarill",
        "|move|p2b: Azumarill|Play Rough|p1a: Lopunny",
    ), prio, "p1")
    e = b.as_evidence()
    assert e["decidueye"] == {"min_speed": 135}
    assert e["azumarill"] == {"max_speed": 137}


def test_different_priority_is_not_compared():
    b = SpeedBounds()
    update_bounds(b, start(), ev(
        "|move|p1a: Lopunny|Fake Out|p2a: Decidueye",
        "|move|p2a: Decidueye|Leaf Storm|p1b: Grimmsnarl",
    ), prio, "p1")
    assert "decidueye" not in b.as_evidence()


def test_trick_room_and_tailwind():
    b = SpeedBounds()
    update_bounds(b, start(tr=True), ev(
        "|move|p2b: Azumarill|Play Rough|p1a: Lopunny",
        "|move|p1b: Grimmsnarl|Spirit Break|p2b: Azumarill",
    ), prio, "p1")
    assert b.as_evidence()["azumarill"] == {"max_speed": 81}

    b = SpeedBounds()
    update_bounds(b, start(tw_them=True), ev(
        "|move|p2a: Decidueye|Leaf Storm|p1a: Lopunny",
        "|move|p1a: Lopunny|Return|p2a: Decidueye",
    ), prio, "p1")
    assert b.as_evidence()["decidueye"] == {"min_speed": 67}


def test_speed_change_mid_turn_stops_comparisons():
    b = SpeedBounds()
    update_bounds(b, start(), ev(
        "|move|p2a: Decidueye|Icy Wind|p1a: Lopunny",
        "|-unboost|p1a: Lopunny|spe|1",
        "|move|p1a: Lopunny|Return|p2b: Azumarill",
        "|move|p2b: Azumarill|Play Rough|p1a: Lopunny",
    ), prio, "p1")
    assert b.as_evidence() == {}


def test_quick_claw_or_prankster_skips():
    b = SpeedBounds()
    update_bounds(b, start(), ev(
        "|-activate|p2b: Azumarill|item: Quick Claw",
        "|move|p2b: Azumarill|Play Rough|p1a: Lopunny",
        "|move|p1a: Lopunny|Return|p2b: Azumarill",
    ), prio, "p1")
    assert b.as_evidence() == {}

    b = SpeedBounds()
    update_bounds(b, start(mods={"p2a": {"ability": "prankster"}}), ev(
        "|move|p2a: Decidueye|Leaf Storm|p1a: Lopunny",
        "|move|p1a: Lopunny|Return|p2a: Decidueye",
    ), prio, "p1")
    assert b.as_evidence() == {}


def test_bounds_accumulate():
    b = SpeedBounds()
    b.add("x", lo=100)
    b.add("x", lo=90, hi=150)
    b.add("x", hi=140)
    assert b.as_evidence() == {"x": {"min_speed": 100, "max_speed": 140}}


def test_match_species():
    sheet = ["lopunny", "ursalunabloodmoon", "ursaluna"]
    assert match_species("Lopunny", sheet) == ("lopunny", False)
    assert match_species("Lopunny-Mega", sheet) == ("lopunny", True)
    assert match_species("Ursaluna-Bloodmoon", sheet) == ("ursalunabloodmoon", False)
    assert match_species("Pikachu", sheet) == (None, False)
