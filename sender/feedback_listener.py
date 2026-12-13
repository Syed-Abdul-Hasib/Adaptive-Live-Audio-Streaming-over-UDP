"""Receives the receiver's feedback reports on a background thread.

The audio loop never waits on this: it runs in its own daemon thread and only
swaps in a new Feedback value, which the sender can read at any time.
Every datagram is logged, including the ones it ignores, with a status:
    ok         accepted, now the latest values
    malformed  wrong size, version, type or range
    old        highest seq below the last accepted report (reordered or stale)
If nothing valid arrives for FEEDBACK_TIMEOUT_MS the last values are kept and
`timed_out` turns True until the next good report.
"""

import csv
import socket
import threading

from common import config
from control import feedback
from sender.sender import now_ms

LOG_FIELDS = ("recv_ms", "status", "highest_seq", "loss_rate", "late_rate", "jitter_ms", "buffer_ms")


class FeedbackListener:
    def __init__(self, port=config.FEEDBACK_PORT, host="0.0.0.0", log_file=None,
                 timeout_ms=config.FEEDBACK_TIMEOUT_MS):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, port))
        self.sock.settimeout(0.2)  # wake up regularly to check for stop and timeout
        self.timeout_ms = timeout_ms
        self.latest = None          # last accepted Feedback, kept through silences
        self.last_ok_ms = None
        self.timed_out = False
        self.counts = {"ok": 0, "malformed": 0, "old": 0}
        self._writer = csv.writer(log_file) if log_file else None
        if self._writer:
            self._writer.writerow(LOG_FIELDS)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="feedback", daemon=True)

    @property
    def port(self):
        return self.sock.getsockname()[1]

    def start(self):
        self._thread.start()
        return self

    def stop(self):
        self._stop.set()
        self._thread.join()
        self.sock.close()

    def handle(self, data, t_ms):
        """Classify one datagram, update the latest values, log it. Returns the status."""
        try:
            fb = feedback.unpack(data)
        except ValueError:
            fb, status = None, "malformed"
        else:
            status = "old" if self.latest and fb.highest_seq < self.latest.highest_seq else "ok"
        if status == "ok":
            self.latest, self.last_ok_ms = fb, t_ms
            if self.timed_out:
                print(f"feedback resumed (seq {fb.highest_seq})")
            self.timed_out = False
        self.counts[status] += 1
        if self._writer:
            self._writer.writerow((f"{t_ms:.3f}", status, *(fb or ("",) * len(feedback.Feedback._fields))))
        return status

    def check_timeout(self, t_ms):
        if self.last_ok_ms is not None and not self.timed_out and t_ms - self.last_ok_ms > self.timeout_ms:
            self.timed_out = True
            print(f"no feedback for {self.timeout_ms} ms, keeping last values {tuple(self.latest)}")

    def _loop(self):
        while not self._stop.is_set():
            try:
                data = self.sock.recv(2048)
            except socket.timeout:
                data = None
            except OSError:  # socket closed under us
                break
            t = now_ms()
            if data is not None:
                self.handle(data, t)
            self.check_timeout(t)
