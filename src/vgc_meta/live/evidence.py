"""Infer bounds on opponents' Speed stats from the order Pokémon moved in.

Within a priority bracket, Showdown (Gen 8+) picks the fastest Pokémon still
to act, acts, and re-sorts. So if one of their Pokémon moved while one of ours
was still waiting to act with a move of the same priority, theirs was faster
at that moment (or slower, under Trick Room). Each comparison uses the state
at the moment the earlier Pokémon moved: switches, Mega Evolution, Speed
changes, Tailwind and Trick Room are tracked through the turn instead of
ending it. Anything we don't model (Quick Claw, After You, weather-speed
abilities, ...) skips the comparison or the turn.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from vgc_meta.live.species import to_id

# Abilities that change Speed or turn order in ways we don't model.
ORDER_ABILITIES = {
    "quickdraw", "stall", "myceliummight", "swiftswim", "chlorophyll", "sandrush", "slushrush",
    "surgesurfer", "unburden", "quickfeet", "protosynthesis", "quarkdrive", "slowstart",
}
ORDER_ITEMS = {"quickclaw", "custapberry", "laggingtail", "fullincense", "ironball", "machobrace"}
ORDER_MOVES = {"afteryou", "quash", "instruct", "pursuit"}
RESET_BOOSTS = {"-setboost", "-clearboost", "-clearnegativeboost", "-copyboost", "-swapboost", "-invertboost"}


@dataclass
class MoveInfo:
    priority: int
    status: bool  # status category (Prankster applies)
    move_type: str  # e.g. "FLYING" (Gale Wings applies)
    heals: bool  # healing move (Triage applies)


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
    known: bool = True  # False once something we don't track may have changed its Speed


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


def effective_priority(m: MonSpeedState, info: MoveInfo) -> int | None:
    """Move priority after abilities; None if it can't be known from the log."""
    p = info.priority
    if m.ability == "prankster" and info.status:
        p += 1
    if m.ability == "triage" and info.heals:
        p += 3
    if m.ability == "galewings" and info.move_type == "FLYING":
        return None  # depends on whether it was at full HP
    return p


# Called on a switch-in: (position "p2a", details "Rillaboom, L50, M", "79/100 par") -> state or None.
StateFactory = Callable[[str, str, str], MonSpeedState | None]


def update_bounds(
    bounds: SpeedBounds,
    start: TurnStart,
    events: list[list[str]],
    move_info: Callable[[str], MoveInfo],
    our_role: str,
    make_state: StateFactory | None = None,
) -> None:
    """Adds Speed bounds from one turn's events (protocol lines split on "|")."""
    for ev in events:
        if len(ev) > 3 and ev[1] == "move" and to_id(ev[3]) in ORDER_MOVES:
            return
        if len(ev) > 1 and ev[1] in ("-activate", "-enditem", "-item") and any(
            x in "|".join(ev) for x in ("Quick Claw", "Custap", "Quick Draw")
        ):
            return

    current: dict[str, MonSpeedState | None] = dict(start.mons)
    tailwind = dict(start.tailwind)
    trick_room = start.trick_room
    # (position, state, priority, everyone's state at that moment, tailwind, trick room)
    moves: list[tuple[str, MonSpeedState, int, dict, dict, bool]] = []

    def side_of(ident: str) -> str:
        return "us" if ident[:2] == our_role else "them"

    for ev in events:
        if len(ev) < 3:
            continue
        kind, pos = ev[1], ev[2].split(":")[0][:3]
        if kind in ("switch", "drag", "replace"):
            current[pos] = make_state(pos, ev[3], ev[4] if len(ev) > 4 else "") if make_state else None
        elif (
            kind in ("detailschange", "-mega", "-formechange", "-transform", "-item", "-enditem", "-curestatus")
            or kind in RESET_BOOSTS
            or (kind in ("-boost", "-unboost") and len(ev) > 3 and ev[3] == "spe")
        ):
            # Same Pokémon, but its Speed (form, item, stages, ...) may have changed.
            if current.get(pos):
                current[pos] = replace(current[pos], known=False)
        elif kind == "-clearallboost":
            current = {k: replace(v, known=False) if v else None for k, v in current.items()}
        elif kind == "-status" and len(ev) > 3 and ev[3] == "par" and current.get(pos):
            current[pos] = replace(current[pos], paralyzed=True)
        elif kind in ("-sidestart", "-sideend") and "Tailwind" in "|".join(ev):
            tailwind[side_of(ev[2])] = kind == "-sidestart"
        elif kind in ("-fieldstart", "-fieldend") and "Trick Room" in "|".join(ev):
            trick_room = kind == "-fieldstart"
        elif kind == "move" and len(ev) > 3:
            froms = [x for x in ev[4:] if x.startswith("[from]")]
            if froms and froms != ["[from] lockedmove"]:
                continue  # called by another move or ability, not a turn action
            st = current.get(pos)
            if st is None:
                continue
            prio = effective_priority(st, move_info(to_id(ev[3])))
            if prio is not None:
                moves.append((pos, st, prio, dict(current), dict(tailwind), trick_room))

    for i, (_, a, prio_a, snapshot, tw, tr) in enumerate(moves):
        for pos_b, b_later, prio_b, *_ in moves[i + 1:]:
            if prio_a != prio_b:
                continue
            b = snapshot.get(pos_b)  # the Pokémon that would move later, as it was when A moved
            if b is None or b.species_id != b_later.species_id or a.side == b.side:
                continue
            if not (a.known and b.known):
                continue
            if not (_clean(a) and _clean(b)):
                continue
            ours, theirs = (b, a) if a.side == "them" else (a, b)
            if ours.raw_speed is None:
                continue
            our_eff = ours.raw_speed * speed_multiplier(ours, tw["us"])
            threshold = our_eff / speed_multiplier(theirs, tw["them"])
            # Under Trick Room the slower Pokémon moves first.
            theirs_faster = (a.side == "them") != tr
            # One point of slack for Showdown's integer rounding.
            if theirs_faster:
                bounds.add(theirs.species_id, lo=math.ceil(threshold) - 1)
            else:
                bounds.add(theirs.species_id, hi=math.floor(threshold) + 1)
