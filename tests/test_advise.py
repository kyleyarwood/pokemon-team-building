import random
from collections import Counter

from vgc_meta.advisor.advise import sample_action


def test_sample_action_follows_probabilities():
    mix = {3: 0.7, 8: 0.2, 11: 0.1}
    rng = random.Random(0)
    counts = Counter(sample_action(mix, rng) for _ in range(20000))
    assert set(counts) == {3, 8, 11}
    for action, p in mix.items():
        assert abs(counts[action] / 20000 - p) < 0.02


def test_pure_strategy_always_picked():
    assert {sample_action({5: 1.0}) for _ in range(50)} == {5}
