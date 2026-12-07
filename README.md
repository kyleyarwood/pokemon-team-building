# pokemon-team-building

Finds strong team distributions for Pokémon VGC doubles using game theory.

The current target is `[Gen 9 Champions] VGC 2026 Reg M-D`. It's set in `src/vgc_meta/config.py`.

## Approach

No single team beats every other team, so the goal is a **Nash equilibrium**: a probability mix over teams that can't be exploited.

1. **Candidate pool:** start from a small set of plausible teams.
2. **Win-rate matrix:** simulate team-vs-team battles on a local Pokémon Showdown server, using poke-env agents, and estimate each pairing's win rate.
3. **Equilibrium:** solve the matrix game with linear programming (`vgc_meta.equilibrium`).
4. **Double oracle:** search for a new team that beats the current equilibrium mix, add it to the pool, and repeat.

## Turn advisor

Given a battle position, the turn advisor recommends what both of your active Pokémon should do:

```sh
.venv/bin/python -m vgc_meta.advisor.cli examples/position.json                    # one turn ahead, ~3s
.venv/bin/python -m vgc_meta.advisor.cli examples/position.json --playout-turns 3  # looks further ahead, ~15-20s
```

- **Simulation:** `engine/` (TypeScript) rebuilds the position inside Showdown's simulator and simulates each pair of joint actions, yours against the opponent's, over several random seeds. Simulations run on a pool of worker threads, one per CPU core by default (`ENGINE_THREADS`).
- **Playouts:** `--playout-turns N` plays N more turns after the decided one with a rule-of-thumb policy (best estimated damage, no voluntary switches) before scoring. This lets setup moves, speed control and chip damage show their value.
- **Solving:** `vgc_meta.advisor.turn` solves the turn as a simultaneous-move game using the double oracle method. It only fills in the parts of the payoff matrix it needs.
- **Output:** a mixed strategy for you, the opponent's likely play, and how each of your options scores against that play.
- **Opponent spreads:** with Open Team Sheets you know the opponent's moves, items and abilities, but not their stat points or natures. Give their team sheet as `them.sets` (example: `examples/position_teamsheet.json`). `engine/belief.ts` then generates common spread archetypes for each Pokémon and drops those that contradict the evidence, such as Speed bounds from move order. It samples complete opposing teams ("worlds") from what's left, including guesses at which unseen Pokémon they brought. Each simulation runs in one sampled world.
- **Position format:** see `engine/position.ts`.

Current limits: the playout policy is simple, the position-scoring function is a simple hand-written heuristic, volatile effects such as Taunt and Substitute aren't carried into positions yet, and spread inference uses Speed only (not damage taken yet).

## Setup

Requires Python ≥ 3.12 and Node ≥ 22.18.

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
scripts/setup_showdown.sh     # clone and build Showdown into ./showdown
scripts/start_showdown.sh     # run it on localhost:8000
.venv/bin/pytest
node --test 'engine/**/*.test.ts'   # with Node 22 on PATH (source scripts/node_env.sh)
```
