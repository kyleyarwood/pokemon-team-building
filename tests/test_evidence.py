from vgc_meta.live.evidence import MonSpeedState, MoveInfo, SpeedBounds, TurnStart, update_bounds
from vgc_meta.live.species import match_species


def prio(move_id):
    return MoveInfo(
        {"fakeout": 3, "protect": 4}.get(move_id, 0),
        move_id in ("tailwind", "protect", "thunderwave"),
        "FLYING" if move_id in ("bravebird", "tailwind") else "NORMAL",
        False,
    )


def switch_in(pos, details, hp_status):
    species = details.split(",")[0].lower()
    if pos.startswith("p1"):
        return MonSpeedState("us", species, raw_speed={"garchomp": 169}.get(species))
    return MonSpeedState("them", species)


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


def test_speed_change_only_affects_comparisons_after_it():
    b = SpeedBounds()
    update_bounds(b, start(), ev(
        "|move|p2a: Decidueye|Icy Wind|p1a: Lopunny",
        "|-unboost|p1a: Lopunny|spe|1",
        "|move|p1a: Lopunny|Return|p2b: Azumarill",
        "|move|p2b: Azumarill|Play Rough|p1a: Lopunny",
    ), prio, "p1")
    # Decidueye moved while Lopunny was still at full Speed; after the drop,
    # Lopunny's Speed is unknown, so Lopunny vs Azumarill teaches nothing.
    assert b.as_evidence() == {"decidueye": {"min_speed": 135}}


def test_switch_in_replaces_the_pokemon_in_that_slot():
    b = SpeedBounds()
    update_bounds(b, start(), ev(
        "|switch|p1a: Garchomp|Garchomp, L50, M|185/185",
        "|move|p2b: Azumarill|Play Rough|p1b: Grimmsnarl",
        "|move|p1a: Garchomp|Earthquake|p2b: Azumarill|[spread] p2a,p2b",
    ), prio, "p1", switch_in)
    assert b.as_evidence() == {"azumarill": {"min_speed": 168}}

    # A Pokémon brought in mid-turn (e.g. by U-turn) doesn't move again, and
    # pairs before the switch still count.
    b = SpeedBounds()
    update_bounds(b, start(), ev(
        "|move|p2a: Decidueye|U-turn|p1a: Lopunny",
        "|switch|p2a: Azumarill|Azumarill, L50, F|100/100|[from] U-turn",
        "|move|p1a: Lopunny|Return|p2a: Azumarill",
    ), prio, "p1", switch_in)
    assert b.as_evidence() == {"decidueye": {"min_speed": 135}}


def test_tailwind_set_mid_turn_applies_only_afterwards():
    b = SpeedBounds()
    update_bounds(b, start(), ev(
        "|move|p2a: Decidueye|Leaf Storm|p1a: Lopunny",
        "|move|p2b: Azumarill|Tailwind|p2b: Azumarill",
        "|-sidestart|p2: them|move: Tailwind",
        "|move|p1a: Lopunny|Return|p2a: Decidueye",
    ), prio, "p1")
    # Decidueye outsped Lopunny before Tailwind existed; Azumarill's Tailwind
    # also came before Lopunny's move, with no Tailwind yet.
    assert b.as_evidence() == {"decidueye": {"min_speed": 135}, "azumarill": {"min_speed": 135}}


def test_quick_claw_or_prankster_skips():
    b = SpeedBounds()
    update_bounds(b, start(), ev(
        "|-activate|p2b: Azumarill|item: Quick Claw",
        "|move|p2b: Azumarill|Play Rough|p1a: Lopunny",
        "|move|p1a: Lopunny|Return|p2b: Azumarill",
    ), prio, "p1")
    assert b.as_evidence() == {}

    # Prankster only boosts status moves: an attack is still a clean comparison,
    b = SpeedBounds()
    update_bounds(b, start(mods={"p2a": {"ability": "prankster"}}), ev(
        "|move|p2a: Decidueye|Leaf Storm|p1a: Lopunny",
        "|move|p1a: Lopunny|Return|p2a: Decidueye",
    ), prio, "p1")
    assert b.as_evidence() == {"decidueye": {"min_speed": 135}}
    # ... but a Prankster status move is in a higher bracket than Return.
    b = SpeedBounds()
    update_bounds(b, start(mods={"p2a": {"ability": "prankster"}}), ev(
        "|move|p2a: Decidueye|Tailwind|p2a: Decidueye",
        "|move|p1a: Lopunny|Return|p2a: Decidueye",
    ), prio, "p1")
    assert "decidueye" not in b.as_evidence()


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
