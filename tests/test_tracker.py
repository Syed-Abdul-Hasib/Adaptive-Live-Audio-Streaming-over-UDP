import random

from receiver.tracker import DUPLICATE, OK, REORDERED, STALE, LossTracker


def feed(tracker, seqs):
    return [tracker.on_packet(s) for s in seqs]


def test_in_order_no_loss():
    t = LossTracker()
    assert feed(t, range(100)) == [OK] * 100
    assert (t.expected, t.received, t.lost) == (100, 100, 0)


def test_gaps_count_as_loss():
    t = LossTracker()
    feed(t, [0, 1, 2, 5, 6, 9])
    assert t.expected == 10
    assert t.lost == 4
    assert t.loss_rate == 0.4


def test_duplicate_discarded_and_counted():
    t = LossTracker()
    assert feed(t, [0, 1, 1, 2, 2, 2]) == [OK, OK, DUPLICATE, OK, DUPLICATE, DUPLICATE]
    assert t.duplicates == 3
    assert t.received == 3
    assert t.lost == 0


def test_late_packet_is_reordered_not_lost():
    t = LossTracker()
    assert feed(t, [0, 1, 3, 4]) == [OK] * 4
    assert t.lost == 1
    assert t.on_packet(2) == REORDERED
    assert t.lost == 0
    assert t.reordered == 1
    # The same late packet again is a duplicate.
    assert t.on_packet(2) == DUPLICATE


def test_starts_at_any_sequence_number():
    t = LossTracker()
    feed(t, [1000, 1001, 1003])
    assert (t.expected, t.lost) == (4, 1)
    assert t.on_packet(999) == STALE


def test_too_old_is_stale():
    t = LossTracker(window=10)
    feed(t, [0, 50])
    assert t.on_packet(30) == STALE


def test_intervals():
    t = LossTracker()
    feed(t, [0, 1, 2, 4, 5])          # 3 lost
    first = t.end_interval()
    assert (first.expected, first.received, first.lost) == (6, 5, 1)
    feed(t, [3, 6, 7, 7, 10])         # 3 arrives late; 8 and 9 lost
    second = t.end_interval()
    assert second.expected == 5       # 6 to 10
    assert second.received == 4       # 6, 7, 10 and the late 3
    assert second.lost == 1           # 2 missing, minus the late arrival
    assert (second.duplicates, second.reordered) == (1, 1)
    assert t.end_interval().expected == 0


def test_random_loss_rate_is_measured():
    rng = random.Random(1)
    t = LossTracker()
    feed(t, [s for s in range(6000) if rng.random() >= 0.05])
    assert abs(t.loss_rate - 0.05) < 0.01
