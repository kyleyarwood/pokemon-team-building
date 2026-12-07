import numpy as np
import pytest

from vgc_meta.advisor.turn import solve_turn


def make_eval(matrix):
    calls = []

    def evaluate(cells):
        calls.extend(cells)
        return [matrix[r, c] for r, c in cells]

    return evaluate, calls


def test_matches_full_solve_on_rps_with_dominated_rows():
    rps = np.array([[0, -1, 1], [1, 0, -1], [-1, 1, 0]], dtype=float)
    m = np.vstack([rps, rps - 2])  # rows 3..5 are strictly worse
    m = np.hstack([m, m[:, :1] + 3])  # column 3 is terrible for them
    ev, _ = make_eval(m)
    sol = solve_turn(*m.shape, ev, tol=1e-6)
    assert sol.converged
    assert sol.value == pytest.approx(0, abs=1e-6)
    assert set(sol.our_mix) == {0, 1, 2}
    assert all(w == pytest.approx(1 / 3, abs=1e-6) for w in sol.our_mix.values())


def test_pure_saddle_point_found_without_filling_matrix():
    rng = np.random.default_rng(0)
    m = rng.uniform(-0.5, 0.5, size=(60, 60))
    m[17, :] = 0.6  # row 17 guarantees 0.6 ...
    m[:, 42] = np.minimum(m[:, 42], 0.6)  # ... and column 42 holds everyone else to <= 0.6
    m[17, 42] = 0.6
    ev, calls = make_eval(m)
    sol = solve_turn(60, 60, ev, tol=1e-9)
    assert sol.converged
    assert sol.value == pytest.approx(0.6)
    assert sol.our_mix == {17: pytest.approx(1.0)}
    assert len(set(calls)) < 60 * 60 / 2
