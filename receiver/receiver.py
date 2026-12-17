"""UDP receiver: logs every packet, plays audio through an adaptive or fixed
jitter buffer, and every 500 ms updates the statistics, runs the buffer policy
and sends a feedback report to the sender.

Run from the repository root:
    python3 -m receiver.receiver --out speaker                      # adaptive
    python3 -m receiver.receiver --mode fixed --buffer 100 --out logs/received.wav
    python3 -m receiver.receiver                                    # no audio output
Stop with Ctrl+C.
"""

import argparse
import os
import socket
import threading
import time

from common import config, packet
from control import feedback
from control.jitter import JitterEstimator
from control.policy import make_policy
from receiver import jitter_buffer
from receiver.logger import PacketLogger
from receiver.tracker import LossTracker

RECV_BUFFER = 2048       # larger than any packet we send
POLL_TIMEOUT_S = 0.02    # keeps the 500 ms interval on time when packets stop
RESTART_PACKETS = 5      # consecutive far-off sequence numbers that mean a new stream
MAX_BACK = 100           # packets (2 s) a reordered packet may be behind; older ones are far off
KNOWN_CODECS = (packet.CODEC_PCM, packet.CODEC_OPUS)


def now_ms():
    """Monotonic clock in milliseconds; never jumps with the wall clock."""
    return time.monotonic_ns() / 1e6


class Receiver:
    def __init__(self, logger, host="0.0.0.0", port=config.AUDIO_PORT, buffer=None,
                 policy=None, stats=None, feedback_port=config.FEEDBACK_PORT,
                 interval_ms=config.FEEDBACK_INTERVAL_MS):
        self.logger = logger
        self.buffer = buffer      # JitterBuffer, or None to only log
        self.policy = policy      # AdaptivePolicy or FixedPolicy, or None
        self.stats = stats        # StatsLog, or None
        self.feedback_port = feedback_port
        self.interval_ms = interval_ms
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, port))
        self.sock.settimeout(POLL_TIMEOUT_S)
        self.received = 0
        self.malformed = 0
        self.feedback_sent = 0
        self.tracker = LossTracker()
        self.jitter = JitterEstimator()
        self.sender_host = None   # learned from the first audio packet
        self.last_decision = None
        self._next_interval = None
        self._late_mark = 0
        self._start_ms = None
        self._jump = []           # far-off sequence numbers seen in a row
        self.restarts = 0
        self._stop = threading.Event()

    @property
    def address(self):
        return self.sock.getsockname()

    def handle(self, data, arrival_ms, addr=None):
        try:
            ptype, codec_id, seq, ts, payload = packet.unpack(data)
        except ValueError:
            ptype = None
        if ptype != packet.TYPE_AUDIO or codec_id not in KNOWN_CODECS:
            self.malformed += 1
            self.logger.log(None, None, arrival_ms, len(data), "malformed")
            return
        if self._far_off(seq):
            self.logger.log(seq, ts, arrival_ms, len(data), "stale")
            return
        if self.sender_host is None and addr:
            self.sender_host = addr[0]
        if self._next_interval is None:
            self._start_ms = arrival_ms
            self._next_interval = arrival_ms + self.interval_ms
        self.received += 1
        status = self.tracker.on_packet(seq)
        if status in ("ok", "reordered"):
            self.jitter.update(ts, arrival_ms)
            if self.buffer is not None and \
                    self.buffer.push(seq, (codec_id, payload), arrival_ms) == jitter_buffer.LATE:
                status = "late"
        self.logger.log(seq, ts, arrival_ms, len(data), status)

    def _far_off(self, seq):
        """True for a sequence number too far from the stream to belong to it.

        One such packet is dropped, so a stray datagram cannot hijack the
        stream. RESTART_PACKETS of them in a row, each following the one
        before, mean the sender restarted: start counting a new stream.
        """
        hi = self.tracker.highest
        if hi is None or -MAX_BACK <= seq - hi <= self.tracker.window:
            self._jump.clear()
            return False
        if self._jump and not 0 < seq - self._jump[-1] <= 10:
            self._jump.clear()
        self._jump.append(seq)
        if len(self._jump) < RESTART_PACKETS:
            return True
        print(f"New stream detected (sequence {hi} -> {self._jump[0]}); restarting playout.")
        self.restarts += 1
        self.tracker = LossTracker()
        self.jitter = JitterEstimator()
        if self.buffer is not None:
            self.buffer.restart()
        for s in self._jump[:-1]:
            self.tracker.on_packet(s)
        self._jump.clear()
        return False

    def on_interval(self, t_ms):
        """Every 500 ms: statistics, policy, buffer target and feedback."""
        iv = self.tracker.end_interval()
        avg = self.jitter.interval_average()
        late = 0
        if self.buffer is not None:
            late, self._late_mark = self.buffer.late - self._late_mark, self.buffer.late
        late_rate = min(1.0, late / iv.received) if iv.received else 0.0

        buffer_ms = target_ms = formula_ms = 0
        if self.buffer is not None:
            if self.policy is not None:
                self.last_decision = self.policy.update(avg.delay_var_ms, avg.jitter_ms, late_rate)
                self.buffer.set_target(self.last_decision.target_ms)
                formula_ms = self.last_decision.formula_ms
            buffer_ms, target_ms = self.buffer.current_ms, self.buffer.target_ms

        self.send_feedback(late_rate, avg.jitter_ms, buffer_ms, iv.loss_rate)

        if self.stats is not None:
            b = self.buffer
            self.stats.interval({
                "time_ms": t_ms - self._start_ms, "received": iv.received, "expected": iv.expected,
                "lost": iv.lost, "loss_rate": iv.loss_rate, "late": late, "late_rate": late_rate,
                "duplicates": iv.duplicates, "reordered": iv.reordered,
                "jitter_ms": avg.jitter_ms, "delay_var_ms": avg.delay_var_ms,
                "formula_ms": formula_ms, "target_ms": target_ms, "buffer_ms": buffer_ms,
                "depth": b.depth if b else 0, "grown": b.grown if b else 0,
                "skipped": b.skipped if b else 0, "missing": b.missing if b else 0,
                "interruptions": b.interruptions if b else 0,
            })
            if b is not None:
                self.stats.adjustments([(t - self._start_ms, k, d) for t, k, d in b.take_adjustments()])

    def send_feedback(self, late_rate, jitter_ms, buffer_ms, loss_rate):
        if self.sender_host is None or self.tracker.highest is None:
            return
        data = feedback.pack(self.tracker.highest, loss_rate, late_rate, jitter_ms, buffer_ms)
        try:
            self.sock.sendto(data, (self.sender_host, self.feedback_port))
            self.feedback_sent += 1
        except OSError:
            pass  # the sender may not be listening; feedback is best effort

    def run(self):
        while not self._stop.is_set():
            try:
                data, addr = self.sock.recvfrom(RECV_BUFFER)
            except socket.timeout:
                data = None
            t = now_ms()
            if data is not None:
                self.handle(data, t, addr)
            while self._next_interval is not None and t >= self._next_interval:
                self.on_interval(self._next_interval)
                self._next_interval += self.interval_ms

    def stop(self):
        self._stop.set()

    def close(self):
        self.sock.close()


def main():
    from receiver.playout import NullSink, Playout, SpeakerSink, WavSink
    from receiver.stats import StatsLog

    parser = argparse.ArgumentParser(description="Receive audio over UDP, adapt the jitter buffer and play it.")
    parser.add_argument("--host", default="0.0.0.0", help="address to bind (default: all)")
    parser.add_argument("--port", type=int, default=config.AUDIO_PORT)
    parser.add_argument("--mode", default="adaptive", choices=("adaptive", "fixed"))
    parser.add_argument("--buffer", type=int, default=100, choices=config.FIXED_BUFFER_MS,
                        help="delay in ms for fixed mode (default 100)")
    parser.add_argument("--out", help="'speaker', or a WAV file path; leave out for no audio output")
    parser.add_argument("--feedback-port", type=int, default=config.FEEDBACK_PORT,
                        help="sender's feedback port")
    parser.add_argument("--log", default="logs/packets.csv", help="per-packet CSV path")
    parser.add_argument("--stats", default="logs/intervals.csv", help="per-interval CSV path")
    parser.add_argument("--adjust-log", default="logs/adjustments.csv", help="buffer adjustment CSV path")
    parser.add_argument("--playout-log", help="playout CSV path (default: playout.csv next to --log)")
    parser.add_argument("--quiet", action="store_true", help="no live statistics on the console")
    args = parser.parse_args()

    policy = make_policy(args.mode, args.buffer)
    jb = jitter_buffer.JitterBuffer(policy.target_ms)
    if args.out == "speaker":
        sink = SpeakerSink()
    elif args.out:
        sink = WavSink(args.out)
    else:
        sink = NullSink()
    playout_log = args.playout_log or os.path.join(os.path.dirname(args.log), "playout.csv")
    pl = Playout(jb, sink, playout_log)
    stats = StatsLog(args.stats, args.adjust_log, out=None if args.quiet else print)

    with PacketLogger(args.log) as logger:
        rx = Receiver(logger, args.host, args.port, jb, policy, stats, args.feedback_port)
        mode = "an adaptive buffer" if args.mode == "adaptive" else f"a fixed {args.buffer} ms buffer"
        out = f"playing to {args.out}" if args.out else "no audio output"
        print(f"Listening on {args.host}:{args.port} with {mode}, {out}. Ctrl+C to stop.")
        pl.start()
        try:
            rx.run()
        except KeyboardInterrupt:
            pass
        finally:
            rx.close()
            pl.stop()
            stats.close()
        t = rx.tracker
        print(f"\nStopped. {rx.received} packets, {rx.malformed} malformed, "
              f"{logger.rows} rows written to {args.log}.")
        print(f"Expected {t.expected}, lost {t.lost} ({100 * t.loss_rate:.2f}%), "
              f"duplicates {t.duplicates}, reordered {t.reordered}.")
        print(f"Played {jb.played} frames, late {jb.late}, missing {jb.missing}, "
              f"interruptions {jb.interruptions}, adjustments {jb.grown} grow / {jb.skipped} shrink, "
              f"final buffer {jb.current_ms} ms. Feedback reports sent: {rx.feedback_sent}.")


if __name__ == "__main__":
    main()
