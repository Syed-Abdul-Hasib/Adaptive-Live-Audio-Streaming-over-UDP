import random

import pytest

from common import config
from control.jitter import JitterEstimator
from control.policy import HOLD, UP, AdaptivePolicy, FixedPolicy, make_policy


def run(policy, intervals, delay_var=0.0, jitter=0.0, late=0.0):
    return [policy.update(delay_var, jitter, late) for _ in range(intervals)]


def test_starts_at_minimum_and_stays_on_clean_network():
    p = AdaptivePolicy()
    assert p.target_ms == 40
    assert {d.target_ms for d in run(p, 20)} == {40}


def test_grows_one_frame_per_interval_to_formula():
    p = AdaptivePolicy()
    # 10 + 4 x 30 = 130 ms, rounded up to 140 ms.
    targets = [d.target_ms for d in run(p, 8, delay_var=10, jitter=30)]
    assert targets == [60, 80, 100, 120, 140, 140, 140, 140]
    assert p.update(10, 30, 0).formula_ms == 140


def test_never_moves_more_than_one_frame():
    rng = random.Random(1)
    p, last = AdaptivePolicy(), 40
    for _ in range(500):
        d = p.update(rng.uniform(0, 100), rng.uniform(0, 100), rng.choice([0, 0.01, 0.05]))
        assert abs(d.target_ms - last) <= config.FRAME_MS
        assert d.target_ms % config.FRAME_MS == 0
        last = d.target_ms


def test_limits_40_and_400():
    p = AdaptivePolicy()
    assert max(d.target_ms for d in run(p, 40, jitter=500, late=0.5)) == 400
    p = AdaptivePolicy(initial_ms=400)
    assert min(d.target_ms for d in run(p, 40)) == 40


def test_late_rate_adds_a_frame_and_removes_it_after_5_quiet_seconds():
    p = AdaptivePolicy()
    d = p.update(0, 0, 0.05)
    assert (d.correction, d.target_ms, d.step) == (1, 60, UP)
    quiet = run(p, 10)                 # 10 x 500 ms = 5 s under 0.5%
    assert [d.correction for d in quiet[:9]] == [1] * 9
    assert quiet[9].correction == 0
    assert quiet[9].target_ms == 40


def test_middle_late_rate_restarts_quiet_timer():
    p = AdaptivePolicy()
    p.update(0, 0, 0.05)
    run(p, 9)
    p.update(0, 0, 0.01)              # between 0.5% and 2%
    assert run(p, 9)[-1].correction == 1
    assert p.update(0, 0, 0).correction == 0


def test_correction_cleared_when_formula_drops_two_frames():
    p = AdaptivePolicy()
    run(p, 10, delay_var=20, jitter=40)          # formula 180 ms
    assert p.update(20, 40, 0.05).correction == 1
    d = p.update(20, 25, 0)                       # formula 120 ms
    assert d.correction == 0


def test_small_noise_does_not_shrink():
    p = AdaptivePolicy()
    run(p, 10, delay_var=20, jitter=35)          # wants 160 ms
    assert p.target_ms == 160
    # Readings just under the next frame down should not cause changes.
    steps = [p.update(20, j, 0).step for j in (31, 34, 29, 33, 30, 35)]
    assert set(steps) == {HOLD}


def test_settles_within_5_seconds_after_jitter_removed():
    # Scenario S4 with the real estimator: 30 s of 50 ms jitter, then none.
    rng = random.Random(7)
    est, p = JitterEstimator(), AdaptivePolicy()
    targets = []
    for i in range(3000):
        noisy = i < 1500
        est.update(i * config.SAMPLES_PER_FRAME,
                   i * config.FRAME_MS + 50 + (rng.uniform(-50, 50) if noisy else 0))
        if i % 25 == 24:
            avg = est.interval_average()
            targets.append(p.update(avg.delay_var_ms, avg.jitter_ms, 0).target_ms)
    during = targets[20:60]
    assert min(during) >= 120
    after = targets[60:]
    settled = next(i for i, t in enumerate(after) if t == 40)
    assert settled * 0.5 + 0.5 <= 5.0
    assert set(after[settled:]) == {40}


def test_fixed_policy_never_changes():
    p = FixedPolicy(100)
    assert {(d.target_ms, d.step) for d in run(p, 10, jitter=90, late=0.5)} == {(100, HOLD)}


def test_make_policy():
    assert isinstance(make_policy("adaptive"), AdaptivePolicy)
    assert make_policy("fixed", fixed_ms=200).target_ms == 200
    with pytest.raises(ValueError):
        make_policy("other")


@pytest.mark.parametrize("args", [(-1, 0, 0), (0, -1, 0), (0, 0, 1.5)])
def test_rejects_bad_inputs(args):
    with pytest.raises(ValueError):
        AdaptivePolicy().update(*args)


def test_rejects_bad_settings():
    with pytest.raises(ValueError):
        AdaptivePolicy(initial_ms=20)
    with pytest.raises(ValueError):
        AdaptivePolicy(min_ms=500, max_ms=400)
