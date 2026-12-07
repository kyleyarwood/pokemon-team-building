"""Nash equilibrium solver for the team-vs-team metagame.

The metagame is a symmetric two-player zero-sum game: both players pick a team
from the same pool, and the payoff is a win rate. We centre it on zero
(payoff = win_rate - 0.5) and solve it with the standard maximin linear program.
"""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linprog


@dataclass
class Equilibrium:
    strategy: np.ndarray  # probability of picking each team
    value: float  # expected payoff of the row player at equilibrium

    def support(self, tol: float = 1e-6) -> list[int]:
        """Indices of teams that are played with positive probability."""
        return [i for i, p in enumerate(self.strategy) if p > tol]


def solve_zero_sum(payoff: np.ndarray) -> Equilibrium:
    """Maximin mixed strategy for the row player of a zero-sum matrix game.

    payoff[i, j] is the row player's payoff when they play i and the column
    player plays j.
    """
    payoff = np.asarray(payoff, dtype=float)
    m, n = payoff.shape
    # Variables: x_1..x_m (row strategy), v (game value). Maximize v.
    c = np.zeros(m + 1)
    c[-1] = -1.0
    # For every column j: v - sum_i x_i * payoff[i, j] <= 0
    a_ub = np.hstack([-payoff.T, np.ones((n, 1))])
    b_ub = np.zeros(n)
    a_eq = np.hstack([np.ones((1, m)), np.zeros((1, 1))])
    b_eq = np.ones(1)
    bounds = [(0, None)] * m + [(None, None)]
    res = linprog(c, A_ub=a_ub, b_ub=b_ub, A_eq=a_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(f"LP failed: {res.message}")
    strategy = np.clip(res.x[:m], 0, None)
    strategy /= strategy.sum()
    return Equilibrium(strategy=strategy, value=float(res.x[-1]))


def solve_win_rate_matrix(win_rates: np.ndarray) -> Equilibrium:
    """Equilibrium over teams given win_rates[i, j] = P(team i beats team j).

    The matrix is symmetrised first, because simulated estimates of
    P(i beats j) and 1 - P(j beats i) will differ slightly due to noise.
    """
    w = np.asarray(win_rates, dtype=float)
    if w.shape[0] != w.shape[1]:
        raise ValueError("win-rate matrix must be square")
    w = (w + (1.0 - w.T)) / 2.0
    return solve_zero_sum(w - 0.5)


def best_response(win_rates: np.ndarray, opponent_mix: np.ndarray) -> tuple[int, float]:
    """Team with the highest expected win rate against an opponent mixture.

    win_rates[i, j] here is P(candidate i beats pool team j); the candidate set
    may be larger than the pool, which is how double-oracle expansion finds new
    teams to add.
    """
    expected = np.asarray(win_rates) @ np.asarray(opponent_mix)
    i = int(np.argmax(expected))
    return i, float(expected[i])
