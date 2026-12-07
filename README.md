# pokemon-team-building

Finds strong team distributions for Pokémon VGC doubles using game theory.

The current target is `[Gen 9 Champions] VGC 2026 Reg M-D`. It's set in `src/vgc_meta/config.py`.

## Approach

No single team beats every other team, so the goal is a **Nash equilibrium**: a probability mix over teams that can't be exploited.

1. **Candidate pool:** start from a small set of plausible teams.
2. **Win-rate matrix:** simulate team-vs-team battles on a local Pokémon Showdown server, using poke-env agents, and estimate each pairing's win rate.
3. **Equilibrium:** solve the matrix game with linear programming (`vgc_meta.equilibrium`).
4. **Double oracle:** search for a new team that beats the current equilibrium mix, add it to the pool, and repeat.

## Setup

Requires Python ≥ 3.12 and Node ≥ 22.18.

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
scripts/setup_showdown.sh     # clone and build Showdown into ./showdown
scripts/start_showdown.sh     # run it on localhost:8000
.venv/bin/pytest
```
