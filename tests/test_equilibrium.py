import numpy as np
import pytest

from vgc_meta.equilibrium import best_response, solve_win_rate_matrix, solve_zero_sum


def test_rock_paper_scissors_is_uniform():
    rps = np.array([[0, -1, 1], [1, 0, -1], [-1, 1, 0]])
    eq = solve_zero_sum(rps)
    assert eq.strategy == pytest.approx([1 / 3] * 3, abs=1e-6)
    assert eq.value == pytest.approx(0, abs=1e-6)


def test_dominated_team_gets_no_weight():
    # Team 2 loses to everything; RPS dynamics among teams 0, 1 and 3.
    w = np.array([
        [0.5, 0.2, 0.9, 0.8],
        [0.8, 0.5, 0.9, 0.2],
        [0.1, 0.1, 0.5, 0.1],
        [0.2, 0.8, 0.9, 0.5],
    ])
    eq = solve_win_rate_matrix(w)
    assert 2 not in eq.support()
    assert eq.strategy.sum() == pytest.approx(1)
    assert eq.value == pytest.approx(0, abs=1e-6)  # symmetric game


def test_strictly_dominant_team_is_pure():
    w = np.array([[0.5, 0.7, 0.6], [0.3, 0.5, 0.4], [0.4, 0.6, 0.5]])
    eq = solve_win_rate_matrix(w)
    assert eq.strategy == pytest.approx([1, 0, 0], abs=1e-6)


def test_noisy_matrix_is_symmetrised():
    # P(0 beats 1) = 0.62 but P(1 beats 0) = 0.40: inconsistent estimates.
    w = np.array([[0.5, 0.62], [0.40, 0.5]])
    eq = solve_win_rate_matrix(w)
    assert eq.strategy == pytest.approx([1, 0], abs=1e-6)


def test_best_response_against_mixture():
    w = np.array([[0.9, 0.1], [0.4, 0.6], [0.5, 0.5]])
    idx, val = best_response(w, np.array([0.5, 0.5]))
    assert idx == 0 and val == pytest.approx(0.5)
    idx, _ = best_response(w, np.array([0.0, 1.0]))
    assert idx == 1
