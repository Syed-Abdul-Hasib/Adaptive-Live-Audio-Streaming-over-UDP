import random

import pytest

from common import config
from control.jitter import JitterEstimator

TICKS = config.SAMPLES_PER_FRAME   # sender timestamp step per 20 ms packet


def feed(est, delays, offset_ms=0.0, start_ts=0):
    """Send packets every 20 ms with the given network delays (ms)."""
    for i, d in enumerate(delays):
        ts = (start_ts + i * TICKS) % 2**32
        est.update(ts, offset_ms + i * config.FRAME_MS + d)
    return est.stats()


def test_constant_delay_gives_zero():
    s = feed(JitterEstimator(), [37.0] * 500)
    assert s.jitter_ms == pytest.approx(0)
    assert s.delay_ms == pytest.approx(0)
    assert s.delay_var_ms == pytest.approx(0)
    assert s.packets == 500


def test_clock_offset_does_not_matter():
    rng = random.Random(1)
    delays = [50 + rng.uniform(-30, 30) for _ in range(1000)]
    a = feed(JitterEstimator(), delays)
    b = feed(JitterEstimator(), delays, offset_ms=-8_765_432.1, start_ts=123_456)
    assert b.jitter_ms == pytest.approx(a.jitter_ms)
    assert b.delay_ms == pytest.approx(a.delay_ms)
    assert b.delay_var_ms == pytest.approx(a.delay_var_ms)


def test_matches_rfc3550_formula():
    rng = random.Random(2)
    delays = [rng.uniform(0, 80) for _ in range(300)]
    j = 0.0
    for prev, cur in zip(delays, delays[1:]):
        j += (abs(cur - prev) - j) / 16
    assert feed(JitterEstimator(), delays).jitter_ms == pytest.approx(j)


def test_alternating_delay_converges_to_step():
    # Delay alternates 10, 30, 10, 30 ms, so every |D| is 20 ms.
    s = feed(JitterEstimator(), [10, 30] * 200)
    assert s.jitter_ms == pytest.approx(20, abs=0.01)


def test_more_variation_gives_more_jitter():
    rng = random.Random(3)
    small = feed(JitterEstimator(), [50 + rng.uniform(-10, 10) for _ in range(2000)])
    large = feed(JitterEstimator(), [50 + rng.uniform(-50, 50) for _ in range(2000)])
    assert large.jitter_ms > 3 * small.jitter_ms
    assert large.delay_var_ms > 3 * small.delay_var_ms


def test_uniform_jitter_matches_theory():
    # For delays uniform over a width w, the mean |D| is w/3.
    # The estimate is a short moving average, so compare its mean over time.
    rng = random.Random(4)
    est, total = JitterEstimator(), 0.0
    for i in range(20000):
        total += est.update(i * TICKS, i * config.FRAME_MS + rng.uniform(0, 60)).jitter_ms
    assert total / 20000 == pytest.approx(20, rel=0.05)


def test_timestamp_wraparound():
    delays = [10, 30] * 100
    a = feed(JitterEstimator(), delays)
    b = feed(JitterEstimator(), delays, start_ts=2**32 - 50 * TICKS)
    assert b.jitter_ms == pytest.approx(a.jitter_ms)
    assert b.delay_var_ms == pytest.approx(a.delay_var_ms)


def test_reordered_packet_uses_its_own_timestamp():
    est = JitterEstimator()
    est.update(0, 100)
    est.update(2 * TICKS, 140)     # packet 2 arrives before packet 1
    s = est.update(1 * TICKS, 145) # packet 1 is 25 ms later than usual
    assert s.jitter_ms > 0
    assert s.delay_ms > 0


def test_settles_quickly_after_jitter_stops():
    rng = random.Random(5)
    noisy = [50 + rng.uniform(-50, 50) for _ in range(1500)]
    est = JitterEstimator()
    feed(est, noisy)
    before = est.stats()
    # 2 seconds (100 packets) of steady delay afterwards.
    for i in range(100):
        n = len(noisy) + i
        est.update(n * TICKS, n * config.FRAME_MS + 50)
    after = est.stats()
    assert after.jitter_ms < 0.05 * before.jitter_ms
    assert after.delay_var_ms < 0.2 * before.delay_var_ms


def test_rejects_bad_settings():
    with pytest.raises(ValueError):
        JitterEstimator(clock_rate=0)
    with pytest.raises(ValueError):
        JitterEstimator(delay_gain=0)


def test_interval_average_and_reset():
    est = JitterEstimator()
    feed(est, [10, 30] * 50)
    avg = est.interval_average()
    assert avg.packets == 100
    assert 0 < avg.jitter_ms < 20
    empty = est.interval_average()
    assert empty.packets == 0
    assert empty.jitter_ms == pytest.approx(est.stats().jitter_ms)
