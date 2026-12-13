"""Live statistics: one row per 500 ms interval to CSV, one console line per second,
and one CSV row per buffer adjustment.
"""

import csv
import os

INTERVAL_FIELDS = (
    "time_ms", "received", "expected", "lost", "loss_rate", "late", "late_rate",
    "duplicates", "reordered", "jitter_ms", "delay_var_ms", "formula_ms",
    "target_ms", "buffer_ms", "depth", "grown", "skipped", "missing", "interruptions",
)
ADJUST_FIELDS = ("time_ms", "kind", "buffer_ms")


def _open_csv(path, fields):
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    f = open(path, "w", newline="")
    w = csv.writer(f)
    w.writerow(fields)
    f.flush()
    return f, w


class StatsLog:
    def __init__(self, interval_path, adjust_path, print_every=2, out=print):
        self._if, self._iw = _open_csv(interval_path, INTERVAL_FIELDS)
        self._af, self._aw = _open_csv(adjust_path, ADJUST_FIELDS)
        self.print_every = print_every   # intervals per console line (2 x 500 ms = 1 s)
        self.out = out
        self.rows = 0
        self._totals = {"received": 0, "lost": 0, "late": 0, "duplicates": 0}

    def interval(self, row):
        """Write one interval row (a dict with INTERVAL_FIELDS) and print every second."""
        self._iw.writerow([_fmt(row[k]) for k in INTERVAL_FIELDS])
        self._if.flush()
        self.rows += 1
        for k in self._totals:
            self._totals[k] += row[k]
        if self.out and self.rows % self.print_every == 0:
            t = self._totals
            self.out(f"{row['time_ms'] / 1000:8.1f}s  rx {t['received']:6d}  lost {t['lost']:4d}  "
                     f"late {t['late']:4d}  dup {t['duplicates']:3d}  jitter {row['jitter_ms']:5.1f} ms  "
                     f"buffer {row['buffer_ms']:3d} ms (target {row['target_ms']:3d})  "
                     f"interruptions {row['interruptions']}")

    def adjustments(self, items):
        for t, kind, buffer_ms in items:
            self._aw.writerow((f"{t:.3f}", kind, buffer_ms))
        if items:
            self._af.flush()

    def close(self):
        self._if.close()
        self._af.close()


def _fmt(v):
    return f"{v:.4f}" if isinstance(v, float) else v
