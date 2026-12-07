"""Infer bounds on opponents' Speed stats from the order Pokémon moved in.

If one of their Pokémon moved before one of ours with a move of the same
priority, its effective Speed was at least ours, which bounds its raw Speed
stat. Only clean comparisons are used: anything that changes turn order other
than Speed (priority-boosting abilities, Quick Claw, After You, ...) or that
changes Speed mid-turn makes us skip the pair or the rest of the turn.
"""

import math
from dataclasses import dataclass, field

from vgc_meta.live.species import to_id

# Abilities and items that change move order or Speed in ways we don't model.
ORDER_ABILITIES = {
    "prankster", "galewings", "triage", "quickdraw", "stall", "myceliummight",
    "swiftswim", "chlorophyll", "sandrush", "slushrush", "surgesurfer", "unburden",
    "quickfeet", "protosynthesis", "quarkdrive", "slowstart",
}
ORDER_ITEMS = {"quickclaw", "custapberry", "laggingtail", "fullincense", "ironball", "machobrace"}
ORDER_MOVES = {"afteryou", "quash", "instruct", "pursuit"}
# Speed changes that make later moves this turn incomparable with earlier state.
SPEED_EVENTS = {"-boost", "-unboost", "-setboost", "-clearboost", "-clearallboost", "-clearnegativeboost"}


@dataclass
class MonSpeedState:
    """What we need about one active Pokémon at the start of a turn."""

    side: str  # "us" or "them"
    species_id: str  # team-sheet id (base form)
    boost: int = 0
    paralyzed: bool = False
    item: str = ""
    ability: str = ""
    raw_speed: int | None = None  # known exactly for our Pokémon


@dataclass
class TurnStart:
    mons: dict[str, MonSpeedState]  # keyed by position, e.g. "p1a"
    tailwind: dict[str, bool]  # side -> active
    trick_room: bool


@dataclass
class SpeedBounds:
    bounds: dict[str, list[float]] = field(default_factory=dict)  # species id -> [min, max]

    def add(self, species_id: str, lo: float | None = None, hi: float | None = None) -> None:
        b = self.bounds.setdefault(species_id, [-math.inf, math.inf])
        if lo is not None:
            b[0] = max(b[0], lo)
        if hi is not None:
            b[1] = min(b[1], hi)

    def as_evidence(self) -> dict[str, dict]:
        out = {}
        for sp, (lo, hi) in self.bounds.items():
            e = {}
            if lo > -math.inf:
                e["min_speed"] = int(lo)
            if hi < math.inf:
                e["max_speed"] = int(hi)
            if e:
                out[sp] = e
        return out


def speed_multiplier(m: MonSpeedState, tailwind: bool) -> float:
    b = m.boost
    mult = (2 + b) / 2 if b >= 0 else 2 / (2 - b)
    if m.item == "choicescarf":
        mult *= 1.5
    if tailwind:
        mult *= 2
    if m.paralyzed:
        mult *= 0.5
    return mult


def _clean(m: MonSpeedState) -> bool:
    return m.ability not in ORDER_ABILITIES and m.item not in ORDER_ITEMS


def update_bounds(
    bounds: SpeedBounds,
    start: TurnStart,
    events: list[list[str]],
    move_priority,
    our_role: str,
) -> None:
    """Adds Speed bounds from one turn's events.

    events: that turn's protocol lines, split on "|".
    move_priority: function from move id to its base priority.
    """
    for ev in events:
        if len(ev) > 1 and ev[1] == "move" and to_id(ev[3]) in ORDER_MOVES:
            return
        if len(ev) > 1 and ev[1] in ("-activate", "-enditem", "-item") and any(
            x in "|".join(ev) for x in ("Quick Claw", "Custap", "Quick Draw")
        ):
            return

    movers: list[tuple[str, int]] = []  # (position, priority) in the order they acted
    for ev in events:
        if len(ev) < 2:
            continue
        kind = ev[1]
        if kind in SPEED_EVENTS and (kind != "-boost" and kind != "-unboost" or (len(ev) > 3 and ev[3] == "spe")):
            break
        if kind == "-status" and len(ev) > 3 and ev[3] == "par":
            break
        if kind in ("-sidestart", "-fieldstart") and any(x in "|".join(ev) for x in ("Tailwind", "Trick Room")):
            break
        if kind in ("switch", "drag", "detailschange", "-mega", "-transform", "-formechange"):
            break
        if kind == "move":
            if any(part.startswith("[from]") for part in ev[4:]):
                continue  # called by another move or ability; not a normal turn action
            pos = ev[2].split(":")[0][:3]  # "p2a"
            movers.append((pos, move_priority(to_id(ev[3]))))

    for i, (first, prio_a) in enumerate(movers):
        for second, prio_b in movers[i + 1:]:
            if prio_a != prio_b:
                continue
            a, b = start.mons.get(first), start.mons.get(second)
            if not a or not b or a.side == b.side or not (_clean(a) and _clean(b)):
                continue
            them_first = a.side == "them"
            ours, theirs = (b, a) if them_first else (a, b)
            if ours.raw_speed is None:
                continue
            our_eff = ours.raw_speed * speed_multiplier(ours, start.tailwind["us"])
            mod = speed_multiplier(theirs, start.tailwind["them"])
            threshold = our_eff / mod
            # Under Trick Room the slower Pokémon moves first.
            theirs_faster = them_first != start.trick_room
            # One point of slack for Showdown's integer rounding.
            if theirs_faster:
                bounds.add(theirs.species_id, lo=math.ceil(threshold) - 1)
            else:
                bounds.add(theirs.species_id, hi=math.floor(threshold) + 1)
