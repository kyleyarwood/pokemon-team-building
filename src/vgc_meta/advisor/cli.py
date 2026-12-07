"""Recommend a move for a battle position described in a JSON file.

    python -m vgc_meta.advisor.cli position.json [--samples 4]

See engine/position.ts for the position format.
"""

import argparse
import json
import time

from vgc_meta.advisor.engine import Engine
from vgc_meta.advisor.turn import solve_turn


def advise(position: dict, samples: int = 4, playout_turns: int = 0, tol: float = 0.01) -> str:
    with Engine() as engine:
        actions = engine.setup(position)
        ours, theirs = actions["ours"], actions["theirs"]
        start = time.perf_counter()
        sol = solve_turn(len(ours), len(theirs), lambda cells: engine.eval(cells, samples, playout_turns), tol=tol)
        elapsed = time.perf_counter() - start

    def describe(a: dict) -> str:
        return " / ".join(a["labels"]) or "(no action)"

    lines = [f"Position value: {sol.value:+.3f}  (-1 = lost, +1 = won)", "", "Recommended (play with these probabilities):"]
    for r, w in sorted(sol.our_mix.items(), key=lambda kv: -kv[1]):
        if w < 0.005:
            continue
        lines.append(f"  {w:5.0%}  {describe(ours[r])}")
    lines += ["", "Opponent's likely play:"]
    for c, w in sorted(sol.their_mix.items(), key=lambda kv: -kv[1]):
        if w < 0.005:
            continue
        lines.append(f"  {w:5.0%}  {describe(theirs[c])}")
    lines += ["", "Best single actions against that:"]
    for r in sol.our_action_values.argsort()[::-1][:5]:
        lines.append(f"  {sol.our_action_values[r]:+.3f}  {describe(ours[r])}")
    lines += [
        "",
        f"{len(ours)}x{len(theirs)} actions, {sol.cells_evaluated} cells simulated "
        f"({samples} seeds x {actions['worlds']} worlds, {playout_turns} playout turns) "
        f"in {elapsed:.1f}s on {actions['threads']} threads, "
        f"{sol.iterations} iterations{'' if sol.converged else ' (not converged)'}",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("position", help="position JSON file")
    ap.add_argument("--samples", type=int, default=4, help="random seeds per cell")
    ap.add_argument("--playout-turns", type=int, default=0, help="extra turns played by a rule-of-thumb policy")
    args = ap.parse_args()
    with open(args.position) as f:
        print(advise(json.load(f), samples=args.samples, playout_turns=args.playout_turns))


if __name__ == "__main__":
    main()
