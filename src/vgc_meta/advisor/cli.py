"""Recommend a move for a battle position described in a JSON file.

    python -m vgc_meta.advisor.cli position.json [--samples 4] [--playout-turns 0]

See engine/position.ts for the position format.
"""

import argparse
import json

from vgc_meta.advisor.advise import advise, format_advice
from vgc_meta.advisor.engine import Engine


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("position", help="position JSON file")
    ap.add_argument("--samples", type=int, default=4, help="simulations per cell (each in one opponent world)")
    ap.add_argument("--playout-turns", type=int, default=0, help="extra turns played by a rule-of-thumb policy")
    args = ap.parse_args()
    with open(args.position) as f:
        position = json.load(f)
    with Engine() as engine:
        print(format_advice(advise(engine, position, args.samples, args.playout_turns)))


if __name__ == "__main__":
    main()
