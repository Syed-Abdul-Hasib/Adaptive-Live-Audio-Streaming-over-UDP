"""Per-packet CSV log written by the receiver.

One row per datagram that arrives:
    seq          sequence number from the header (empty if malformed)
    sender_ts    sender timestamp from the header (empty if malformed)
    arrival_ms   receiver monotonic clock in milliseconds
    size         datagram size in bytes, header included
    status       ok, reordered, late, duplicate, stale or malformed
"""

import csv
import os

FIELDS = ("seq", "sender_ts", "arrival_ms", "size", "status")


class PacketLogger:
    def __init__(self, path):
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self.path = path
        self._file = open(path, "w", newline="")
        self._writer = csv.writer(self._file)
        self._writer.writerow(FIELDS)
        self.rows = 0

    def log(self, seq, sender_ts, arrival_ms, size, status):
        self._writer.writerow((
            "" if seq is None else seq,
            "" if sender_ts is None else sender_ts,
            f"{arrival_ms:.3f}",
            size,
            status,
        ))
        # Flush every row so nothing is lost if the process is stopped.
        self._file.flush()
        self.rows += 1

    def close(self):
        if not self._file.closed:
            self._file.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
