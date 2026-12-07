"""Convert a poke-env DoubleBattle (as you see it) into an advisor position."""

from poke_env.battle import DoubleBattle, Pokemon

from vgc_meta.live.evidence import MonSpeedState, TurnStart
from vgc_meta.live.species import match_species, to_id

# Showdown default durations; item extensions (Light Clay, Damp Rock, ...) aren't modelled.
SIDE_DURATIONS = {
    "tailwind": 4, "reflect": 5, "lightscreen": 5, "auroraveil": 5, "safeguard": 5, "mist": 5,
}
HAZARDS = {"stealthrock", "spikes", "toxicspikes", "stickyweb"}
FIELD_DURATION = 5


def _remaining(duration: int, started: int, turn: int) -> int:
    return max(1, duration - (turn - started))


def _side_conditions(conds: dict, turn: int) -> dict[str, int]:
    out = {}
    for cond, value in conds.items():
        cid = cond.name.lower().replace("_", "")
        if cid in SIDE_DURATIONS:
            out[cid] = _remaining(SIDE_DURATIONS[cid], value, turn)
        elif cid in HAZARDS:
            out[cid] = 0
    return out


def _field(battle: DoubleBattle) -> dict:
    field: dict = {"pseudo": {}}
    for weather, started in battle.weather.items():
        if weather.name != "UNKNOWN":
            field["weather"] = weather.name.lower()
            field["weather_turns"] = _remaining(FIELD_DURATION, started, battle.turn)
    for f, started in battle.fields.items():
        fid = f.name.lower().replace("_", "")
        if fid.endswith("terrain"):
            field["terrain"] = fid
            field["terrain_turns"] = _remaining(FIELD_DURATION, started, battle.turn)
        elif fid in ("trickroom", "gravity", "magicroom", "wonderroom"):
            field["pseudo"][fid] = _remaining(FIELD_DURATION, started, battle.turn)
    return field


def _mon_state(mon: Pokemon, exact_hp: bool) -> dict:
    st: dict = {}
    if exact_hp:
        st["hp"] = mon.current_hp
    else:
        st["hp_fraction"] = mon.current_hp_fraction
    if mon.status is not None and mon.status.name != "FNT":
        st["status"] = mon.status.name.lower()
    boosts = {k: v for k, v in mon.boosts.items() if v}
    if boosts:
        st["boosts"] = boosts
    if mon.item == "":  # known to have no item (consumed, knocked off, ...)
        st["item"] = ""
    st["turns_active"] = 0 if mon.first_turn else 1
    if mon.protect_counter > 0:
        st["protected_last_turn"] = True
    return st


class SideKeys:
    """Maps the Pokémon seen in battle to the species ids used by the engine."""

    def __init__(self, sheet_ids: list[str]) -> None:
        self.sheet_ids = sheet_ids

    def key(self, mon: Pokemon) -> tuple[str, bool]:
        key, mega = match_species(mon.species, self.sheet_ids)
        if key is None:
            raise KeyError(f"{mon.species} is not on the team sheet")
        return key, mega


def build_position(
    battle: DoubleBattle,
    our_team: str,
    our_sheet_ids: list[str],
    their_sheet: str,
    their_sheet_ids: list[str],
    revealed: set[str],
    evidence: dict[str, dict],
    fmt: str,
) -> dict:
    ours, theirs = SideKeys(our_sheet_ids), SideKeys(their_sheet_ids)

    def side(mons: dict[str, Pokemon], active: list[Pokemon | None], keys: SideKeys, exact: bool):
        states, act = {}, []
        for mon in mons.values():
            k, mega = keys.key(mon)
            st = _mon_state(mon, exact)
            if mega:
                st["mega"] = True
            states[k] = st
        for mon in active:
            act.append(keys.key(mon)[0] if mon is not None and not mon.fainted else None)
        mega_used = any(st.get("mega") for st in states.values())
        return states, act, mega_used

    our_states, our_active, our_mega = side(battle.team, battle.active_pokemon, ours, True)
    # Only Pokémon actually seen in battle count; team-sheet entries aren't on the field.
    seen = {k: m for k, m in battle.opponent_team.items() if theirs.key(m)[0] in revealed}
    their_states, their_active, their_mega = side(seen, battle.opponent_active_pokemon, theirs, False)

    return {
        "format": fmt,
        "us": {
            "team": our_team,
            "brought": list(our_states),
            "active": our_active,
            "pokemon": our_states,
            "conditions": _side_conditions(battle.side_conditions, battle.turn),
            "mega_used": our_mega,
        },
        "them": {
            "sets": their_sheet,
            "revealed": sorted(revealed),
            "active": their_active,
            "pokemon": their_states,
            "conditions": _side_conditions(battle.opponent_side_conditions, battle.turn),
            "mega_used": their_mega,
            "evidence": evidence,
        },
        "field": _field(battle),
    }


def switch_in_factory(
    battle: DoubleBattle, our_role: str, our_sheet_ids: list[str], their_sheet_ids: list[str], their_sets: dict[str, dict]
):
    """Builds Speed state for a Pokémon that switches in during a turn (no boosts yet)."""
    our_speed = {}
    for mon in battle.team.values():
        key, _ = match_species(mon.species, our_sheet_ids)
        if key and mon.stats.get("spe"):
            our_speed[key] = (mon.stats["spe"], to_id(mon.item or ""), to_id(mon.ability or ""))

    def make(position: str, details: str, hp_status: str) -> MonSpeedState | None:
        species = details.split(",")[0]
        paralyzed = hp_status.split(" ")[-1] == "par"
        if position[:2] == our_role:
            key, _ = match_species(species, our_sheet_ids)
            if key not in our_speed:
                return None
            raw, item, ability = our_speed[key]
            return MonSpeedState("us", key, 0, paralyzed, item, ability, raw)
        key, _ = match_species(species, their_sheet_ids)
        if key is None:
            return None
        sheet = their_sets.get(key, {})
        return MonSpeedState("them", key, 0, paralyzed, to_id(sheet.get("item", "")), to_id(sheet.get("ability", "")))

    return make


def turn_start(
    battle: DoubleBattle, our_role: str, our_sheet_ids: list[str], their_sheet_ids: list[str], their_sets: dict[str, dict]
) -> TurnStart:
    """Speed-relevant state of the active Pokémon, recorded at the start of a turn."""
    mons = {}
    their_role = "p2" if our_role == "p1" else "p1"
    for role, active, sheet_ids, side_name in (
        (our_role, battle.active_pokemon, our_sheet_ids, "us"),
        (their_role, battle.opponent_active_pokemon, their_sheet_ids, "them"),
    ):
        for slot, mon in zip("ab", active):
            if mon is None or mon.fainted:
                continue
            key, _ = match_species(mon.species, sheet_ids)
            if key is None:
                continue
            item = mon.item or ""
            ability = mon.ability or ""
            if side_name == "them":
                sheet = their_sets.get(key, {})
                if item == "unknown_item":
                    item = to_id(sheet.get("item", ""))
                ability = ability or to_id(sheet.get("ability", ""))
            mons[f"{role}{slot}"] = MonSpeedState(
                side=side_name,
                species_id=key,
                boost=mon.boosts.get("spe", 0),
                paralyzed=mon.status is not None and mon.status.name == "PAR",
                item=to_id(item),
                ability=to_id(ability),
                raw_speed=mon.stats.get("spe") if side_name == "us" else None,
            )
    tailwind = {
        "us": any(c.name == "TAILWIND" for c in battle.side_conditions),
        "them": any(c.name == "TAILWIND" for c in battle.opponent_side_conditions),
    }
    trick_room = any(f.name == "TRICK_ROOM" for f in battle.fields)
    return TurnStart(mons, tailwind, trick_room)
