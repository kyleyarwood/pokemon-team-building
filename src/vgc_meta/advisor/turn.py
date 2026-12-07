"""Solve one turn as a simultaneous-move zero-sum game.

Rows are our joint actions, columns are the opponent's, and each cell is the
simulated value of the position after that turn. The full matrix is usually too
expensive to fill, so we use the double oracle method: solve a small
sub-matrix, find each side's best response to the other's equilibrium mix over
*all* actions, add those, and repeat until neither side can improve.
"""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from vgc_meta.equilibrium import solve_zero_sum

# Evaluates (row, col) cells and returns their values, in order.
CellEvaluator = Callable[[list[tuple[int, int]]], list[float]]


@dataclass
class TurnSolution:
    our_mix: dict[int, float]  # our action index -> probability
    their_mix: dict[int, float]  # their action index -> probability
    value: float  # expected position value at equilibrium, in [-1, 1]
    our_action_values: np.ndarray  # each of our actions vs their equilibrium mix
    iterations: int
    cells_evaluated: int
    converged: bool


class _Matrix:
    def __init__(self, evaluate: CellEvaluator) -> None:
        self._evaluate = evaluate
        self._cache: dict[tuple[int, int], float] = {}

    def get(self, rows: list[int], cols: list[int]) -> np.ndarray:
        missing = [(r, c) for r in rows for c in cols if (r, c) not in self._cache]
        for cell, v in zip(missing, self._evaluate(missing)):
            self._cache[cell] = v
        return np.array([[self._cache[(r, c)] for c in cols] for r in rows])

    def __len__(self) -> int:
        return len(self._cache)


def solve_turn(
    n_ours: int,
    n_theirs: int,
    evaluate: CellEvaluator,
    tol: float = 0.01,
    max_iterations: int = 30,
    support_tol: float = 1e-4,
) -> TurnSolution:
    m = _Matrix(evaluate)
    rows, cols = [0], [0]
    all_rows, all_cols = list(range(n_ours)), list(range(n_theirs))
    converged = False

    for it in range(1, max_iterations + 1):
        sub = m.get(rows, cols)
        p = solve_zero_sum(sub).strategy  # our mix over `rows`
        q = solve_zero_sum(-sub.T).strategy  # their mix over `cols`
        value = float(p @ sub @ q)

        q_cols = [c for c, w in zip(cols, q) if w > support_tol]
        q_w = np.array([w for w in q if w > support_tol])
        p_rows = [r for r, w in zip(rows, p) if w > support_tol]
        p_w = np.array([w for w in p if w > support_tol])

        row_vals = m.get(all_rows, q_cols) @ (q_w / q_w.sum())
        col_vals = (p_w / p_w.sum()) @ m.get(p_rows, all_cols)
        best_row, best_col = int(np.argmax(row_vals)), int(np.argmin(col_vals))

        our_gain = row_vals[best_row] - value
        their_gain = value - col_vals[best_col]
        if our_gain <= tol and their_gain <= tol:
            converged = True
            break
        if our_gain > tol and best_row not in rows:
            rows.append(best_row)
        if their_gain > tol and best_col not in cols:
            cols.append(best_col)

    return TurnSolution(
        our_mix={r: float(w) for r, w in zip(rows, p) if w > support_tol},
        their_mix={c: float(w) for c, w in zip(cols, q) if w > support_tol},
        value=value,
        our_action_values=row_vals,
        iterations=it,
        cells_evaluated=len(m),
        converged=converged,
    )
