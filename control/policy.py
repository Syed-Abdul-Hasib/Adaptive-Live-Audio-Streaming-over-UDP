"""Adaptive jitter buffer policy, run by the receiver every 500 ms.

Each interval it takes the current jitter, mean delay variation and late
packet rate, and returns the buffer target in ms. The target changes by at
most one 20 ms frame per interval, so listeners never hear a sudden jump.

Formula target (proposal section 4.1):
    max(Bmin, delay_var + 4 x jitter), rounded up to whole frames,
    kept between 40 and 400 ms.

Late-rate correction, added on top of the formula:
    late rate above 2%            -> one more frame
    late rate below 0.5% for 5 s  -> one frame less
    formula target falls by 2 or more frames since the correction last
    grew -> correction cleared, because conditions have changed

Change from the proposal: there, the target shrinks only by one frame per
5 quiet seconds, so going from 160 ms to 40 ms takes about 30 s and misses
objective O5 (settle within 5 s). Here the formula part follows conditions
directly, and only the late-rate correction uses the slow 5-second rule.

The jitter estimate is noisy, and every change of target is audible (one
frame of silence or one skipped frame). So the target grows as soon as the
wanted delay is above it, but only shrinks when the wanted delay is more
than one frame plus a 30 ms margin below it. Pass interval averages from
JitterEstimator.interval_average(), not single readings. In simulation at
50 ms jitter this cut changes from about 23 to 10 per 25 s, and the target
still settled from 160 ms to 40 ms within 3.5 s.
"""

import math
from typing import NamedTuple

from common import config

UP = 1
HOLD = 0
DOWN = -1


class Decision(NamedTuple):
    target_ms: int        # buffer target to use now
    formula_ms: int       # what the formula alone asks for
    correction: int       # late-rate correction, in frames
    step: int             # UP, HOLD or DOWN compared with the last target


class AdaptivePolicy:
    def __init__(self, initial_ms=config.BUFFER_MIN_MS,
                 min_ms=config.BUFFER_MIN_MS, max_ms=config.BUFFER_MAX_MS,
                 frame_ms=config.FRAME_MS, interval_ms=config.FEEDBACK_INTERVAL_MS,
                 jitter_factor=4, grow_above=0.02, shrink_below=0.005,
                 quiet_ms=5000, reset_drop_frames=2, shrink_margin_ms=30):
        if not 0 < frame_ms <= min_ms <= max_ms:
            raise ValueError("need 0 < frame_ms <= min_ms <= max_ms")
        if not min_ms <= initial_ms <= max_ms:
            raise ValueError(f"initial_ms must be between {min_ms} and {max_ms}")
        if not 0 <= shrink_below <= grow_above <= 1:
            raise ValueError("need 0 <= shrink_below <= grow_above <= 1")
        if shrink_margin_ms < 0:
            raise ValueError("shrink_margin_ms must not be negative")
        self.frame_ms = frame_ms
        self.min_frames = math.ceil(min_ms / frame_ms)
        self.max_frames = max_ms // frame_ms
        self.interval_ms = interval_ms
        self.jitter_factor = jitter_factor
        self.grow_above = grow_above
        self.shrink_below = shrink_below
        self.quiet_ms = quiet_ms
        self.reset_drop_frames = reset_drop_frames
        self.shrink_margin_ms = shrink_margin_ms
        self.min_ms = self.min_frames * frame_ms
        self.max_ms = self.max_frames * frame_ms

        self.frames = self._clamp(round(initial_ms / frame_ms))
        self.correction = 0
        self._quiet = 0               # ms with a late rate under shrink_below
        self._ref_formula = None      # formula when the correction last grew

    @property
    def target_ms(self):
        return self.frames * self.frame_ms

    def formula_ms(self, delay_var_ms, jitter_ms):
        """Unrounded formula delay, kept between the limits."""
        raw = delay_var_ms + self.jitter_factor * jitter_ms
        return max(self.min_ms, min(self.max_ms, raw))

    def formula_frames(self, delay_var_ms, jitter_ms):
        return self._clamp(math.ceil(self.formula_ms(delay_var_ms, jitter_ms) / self.frame_ms - 1e-9))

    def update(self, delay_var_ms, jitter_ms, late_rate):
        """Run one interval and return the Decision."""
        if delay_var_ms < 0 or jitter_ms < 0 or not 0 <= late_rate <= 1:
            raise ValueError("delay_var_ms and jitter_ms must be >= 0, late_rate in [0, 1]")
        formula = self.formula_frames(delay_var_ms, jitter_ms)

        if late_rate > self.grow_above:
            if formula + self.correction < self.max_frames:
                self.correction += 1
            self._ref_formula = formula
            self._quiet = 0
        elif late_rate < self.shrink_below:
            self._quiet += self.interval_ms
            if self._quiet >= self.quiet_ms and self.correction > 0:
                self.correction -= 1
                self._quiet = 0
        else:
            self._quiet = 0

        if self.correction and self._ref_formula is not None \
                and formula <= self._ref_formula - self.reset_drop_frames:
            self.correction = 0
            self._ref_formula = None

        wanted_ms = min(self.max_ms, self.formula_ms(delay_var_ms, jitter_ms)
                        + self.correction * self.frame_ms)
        step = HOLD
        if wanted_ms > self.target_ms + 1e-9 and self.frames < self.max_frames:
            step = UP
        elif (wanted_ms < self.target_ms - self.frame_ms - self.shrink_margin_ms
              or (wanted_ms <= self.min_ms and self.correction == 0)) \
                and self.frames > self.min_frames:
            step = DOWN
        self.frames += step
        return Decision(self.target_ms, formula * self.frame_ms, self.correction, step)

    def _clamp(self, frames):
        return max(self.min_frames, min(self.max_frames, frames))


class FixedPolicy:
    """Baseline: the same interface, but the target never changes."""

    def __init__(self, target_ms):
        if target_ms < 0:
            raise ValueError("target_ms must not be negative")
        self.target_ms = target_ms

    def update(self, delay_var_ms, jitter_ms, late_rate):
        return Decision(self.target_ms, self.target_ms, 0, HOLD)


def make_policy(mode, fixed_ms=100, **kwargs):
    """Return AdaptivePolicy for mode "adaptive", FixedPolicy for "fixed"."""
    if mode == "adaptive":
        return AdaptivePolicy(**kwargs)
    if mode == "fixed":
        return FixedPolicy(fixed_ms)
    raise ValueError(f"unknown mode {mode!r}; use 'adaptive' or 'fixed'")
