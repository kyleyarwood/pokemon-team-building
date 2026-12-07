"""Compute and format advice for one position, on an engine that may be reused."""

import random
import time
from dataclasses import dataclass

from vgc_meta.advisor.engine import Engine
from vgc_meta.advisor.turn import TurnSolution, solve_turn


@dataclass
class Advice:
    ours: list[dict]
    theirs: list[dict]
    solution: TurnSolution
    belief: dict | None
    worlds: int
    threads: int
    samples: int
    playout_turns: int
    seconds: float


def advise(engine: Engine, position: dict, samples: int = 4, playout_turns: int = 0, tol: float = 0.01) -> Advice:
    start = time.perf_counter()
    setup = engine.setup(position, samples)
    ours, theirs = setup["ours"], setup["theirs"]
    sol = solve_turn(len(ours), len(theirs), lambda cells: engine.eval(cells, samples, playout_turns), tol=tol)
    return Advice(
        ours=ours,
        theirs=theirs,
        solution=sol,
        belief=setup.get("belief"),
        worlds=setup["worlds"],
        threads=setup["threads"],
        samples=samples,
        playout_turns=playout_turns,
        seconds=time.perf_counter() - start,
    )


_rng = random.SystemRandom()  # unpredictable, so the draw can't be anticipated


def sample_action(our_mix: dict[int, float], rng: random.Random = _rng) -> int:
    """Draws one of our actions with the equilibrium probabilities."""
    actions = list(our_mix)
    return rng.choices(actions, weights=[our_mix[a] for a in actions])[0]


def _describe(action: dict) -> str:
    return " / ".join(action["labels"]) or "(no action)"


def format_advice(a: Advice, show_belief: bool = True, rng: random.Random = _rng) -> str:
    sol = a.solution
    pick = sample_action(sol.our_mix, rng)
    lines = [
        f">>> PLAY: {_describe(a.ours[pick])}",
        f"    (drawn at random from the mix below; this option has {sol.our_mix[pick]:.0%})",
        "",
        f"Position value: {sol.value:+.3f}  (-1 = lost, +1 = won)",
        "",
        "Recommended mix:",
    ]
    for r, w in sorted(sol.our_mix.items(), key=lambda kv: -kv[1]):
        if w >= 0.005:
            lines.append(f"  {w:5.0%}  {_describe(a.ours[r])}")
    lines += ["", "Opponent's likely play:"]
    for c, w in sorted(sol.their_mix.items(), key=lambda kv: -kv[1]):
        if w >= 0.005:
            lines.append(f"  {w:5.0%}  {_describe(a.theirs[c])}")
    lines += ["", "Best single actions against that:"]
    for r in sol.our_action_values.argsort()[::-1][:5]:
        lines.append(f"  {sol.our_action_values[r]:+.3f}  {_describe(a.ours[r])}")
    if show_belief and a.belief:
        lines += ["", "Opponent spreads still considered (Speed range):"]
        for species, b in a.belief.items():
            lo, hi = b["speed_range"]
            note = "" if b["consistent"] else "  [evidence conflicts with every archetype; using closest]"
            lines.append(f"  {species}: Spe {lo}-{hi}, {len(b['possible'])} archetypes{note}")
    lines += [
        "",
        f"{len(a.ours)}x{len(a.theirs)} actions, {sol.cells_evaluated} cells x {a.samples} samples "
        f"({a.worlds} worlds, {a.playout_turns} playout turns) in {a.seconds:.1f}s on {a.threads} threads, "
        f"{sol.iterations} iterations{'' if sol.converged else ' (not converged)'}",
    ]
    return "\n".join(lines)
