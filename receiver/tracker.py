"""Tracks lost, duplicate and reordered packets from their sequence numbers.

Loss is counted the RFC 3550 way: expected packets (from the first to the
highest sequence number seen) minus unique packets received. A packet that
fills a gap after a later one arrived is recorded as reordered, and because
it now counts as received it is no longer lost.

Packets lost at the very end of a stream cannot be seen here, since no
later sequence number reveals the gap; the sender log covers that case.
"""

from typing import NamedTuple

OK = "ok"
DUPLICATE = "duplicate"
REORDERED = "reordered"
STALE = "stale"          # too old to tell whether it is a duplicate

WINDOW = 3000            # sequence numbers remembered for duplicate checks (60 s)


class Interval(NamedTuple):
    expected: int
    received: int
    lost: int
    loss_rate: float
    duplicates: int
    reordered: int


class LossTracker:
    def __init__(self, window=WINDOW):
        self.window = window
        self.base = None          # first sequence number seen
        self.highest = None
        self.seen = set()         # sequence numbers within the window
        self.received = 0         # unique packets
        self.duplicates = 0
        self.reordered = 0
        self.stale = 0
        self._mark = (0, 0, 0, 0)  # expected, received, duplicates, reordered at interval start

    @property
    def expected(self):
        return 0 if self.base is None else self.highest - self.base + 1

    @property
    def lost(self):
        return self.expected - self.received

    @property
    def loss_rate(self):
        return self.lost / self.expected if self.expected else 0.0

    def on_packet(self, seq):
        """Record one arriving packet; return its status."""
        if self.base is None:
            self.base = self.highest = seq
            return self._accept(seq, OK)

        if seq in self.seen:
            self.duplicates += 1
            return DUPLICATE

        if seq > self.highest:
            self.highest = seq
            self._forget_old()
            return self._accept(seq, OK)

        if seq <= self.highest - self.window or seq < self.base:
            self.stale += 1
            return STALE

        # Older than the highest and not seen yet: it filled a gap.
        self.reordered += 1
        return self._accept(seq, REORDERED)

    def end_interval(self):
        """Close the current interval (the receiver calls this every 500 ms)."""
        exp0, rec0, dup0, reo0 = self._mark
        expected = self.expected - exp0
        received = self.received - rec0
        # A late packet from an earlier interval can make received exceed expected.
        lost = max(0, expected - received)
        rate = lost / expected if expected > 0 else 0.0
        self._mark = (self.expected, self.received, self.duplicates, self.reordered)
        return Interval(expected, received, lost, rate,
                        self.duplicates - dup0, self.reordered - reo0)

    def _accept(self, seq, status):
        self.seen.add(seq)
        self.received += 1
        return status

    def _forget_old(self):
        if len(self.seen) > 2 * self.window:
            cutoff = self.highest - self.window
            self.seen = {s for s in self.seen if s > cutoff}
