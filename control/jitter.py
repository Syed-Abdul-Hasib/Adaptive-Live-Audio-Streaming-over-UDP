"""Jitter and delay variation measured at the receiver.

Only changes in transit time are used, so the sender and receiver clocks do
not need to be synchronized: a fixed offset between them cancels out.

For each packet, in arrival order:
    transit  = arrival time - sender timestamp (both in ms)
    D        = transit - previous transit
    jitter   = jitter + (|D| - jitter) / 16             RFC 3550, section 6.4.1

We also track how much later each packet is than the fastest packet so far,
which is what decides whether it reaches the jitter buffer in time:
    rel_delay = transit - lowest transit seen
    delay     = delay + gain * (rel_delay - delay)       moving average
    delay_var = delay_var + gain * (|rel_delay - delay| - delay_var)

delay_var is the mean delay variation used by the adaptation policy, in the
style of Ramjee et al. (1994). Their gain (about 1/500 per packet) reacts
over roughly 10 seconds, too slowly for the 5-second goal in O5, so we use
1/32 by default, which reacts within about 0.6 seconds at 50 packets/s.

The adaptation policy should use interval_average(), the mean of each value
over the packets since the last call, because a single reading is noisy.

Feed only packets that are new: skip duplicates and malformed packets.
Sender timestamps count audio samples (see sender/sender.py) and wrap
around at 2**32; both are handled here.
"""

from typing import NamedTuple

from common import config

RFC_GAIN = 1 / 16
DEFAULT_DELAY_GAIN = 1 / 32
TS_MODULO = 2 ** 32


class IntervalAverage(NamedTuple):
    jitter_ms: float
    delay_var_ms: float
    packets: int          # packets in the interval; 0 repeats the last values


class JitterStats(NamedTuple):
    jitter_ms: float      # RFC 3550 interarrival jitter
    delay_ms: float       # average delay above the fastest packet
    delay_var_ms: float   # mean variation of that delay
    packets: int


class JitterEstimator:
    def __init__(self, clock_rate=config.SAMPLE_RATE, delay_gain=DEFAULT_DELAY_GAIN):
        if clock_rate <= 0:
            raise ValueError("clock_rate must be positive")
        if not 0 < delay_gain <= 1:
            raise ValueError("delay_gain must be between 0 and 1")
        self.ms_per_tick = 1000 / clock_rate
        self.delay_gain = delay_gain
        self.jitter = 0.0
        self.delay = 0.0
        self.delay_var = 0.0
        self.packets = 0
        self._prev_ts = None
        self._ts_ms = 0.0          # sender time in ms, unwrapped
        self._prev_transit = None
        self._min_transit = None
        self._sum_jitter = 0.0
        self._sum_var = 0.0
        self._count = 0

    def update(self, sender_ts, arrival_ms):
        """Add one packet and return the current JitterStats."""
        if self._prev_ts is None:
            self._ts_ms = 0.0
        else:
            # Signed difference, so wrap-around and reordering both work.
            step = (sender_ts - self._prev_ts + TS_MODULO // 2) % TS_MODULO - TS_MODULO // 2
            self._ts_ms += step * self.ms_per_tick
        self._prev_ts = sender_ts

        transit = arrival_ms - self._ts_ms
        if self._prev_transit is not None:
            d = abs(transit - self._prev_transit)
            self.jitter += (d - self.jitter) * RFC_GAIN
        self._prev_transit = transit

        if self._min_transit is None or transit < self._min_transit:
            # A faster packet lowers the baseline; shift the average with it.
            if self._min_transit is not None:
                self.delay += self._min_transit - transit
            self._min_transit = transit
        rel = transit - self._min_transit
        if self.packets == 0:
            self.delay = rel
        else:
            self.delay += (rel - self.delay) * self.delay_gain
            self.delay_var += (abs(rel - self.delay) - self.delay_var) * self.delay_gain

        self.packets += 1
        self._sum_jitter += self.jitter
        self._sum_var += self.delay_var
        self._count += 1
        return self.stats()

    def interval_average(self):
        """Mean jitter and delay variation since the last call, then reset.

        With no packets in the interval (an outage) the current values are
        returned, so the policy keeps its last view of the network.
        """
        n = self._count
        if n == 0:
            return IntervalAverage(self.jitter, self.delay_var, 0)
        avg = IntervalAverage(self._sum_jitter / n, self._sum_var / n, n)
        self._sum_jitter = self._sum_var = 0.0
        self._count = 0
        return avg

    def stats(self):
        return JitterStats(self.jitter, self.delay, self.delay_var, self.packets)
