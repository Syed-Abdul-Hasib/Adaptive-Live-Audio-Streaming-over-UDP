"""UDP receiver: unpacks audio packets, logs each one to CSV and plays them
through a fixed jitter buffer.

Run from the repository root:
    python3 -m receiver.receiver --buffer 100 --out speaker
    python3 -m receiver.receiver --buffer 100 --out logs/received.wav
    python3 -m receiver.receiver                 # log only, no playout
Stop with Ctrl+C.
"""

import argparse
import socket
import threading
import time

from common import config, packet
from receiver import jitter_buffer
from receiver.logger import PacketLogger
from receiver.tracker import LossTracker

RECV_BUFFER = 2048       # larger than any packet we send
POLL_TIMEOUT_S = 0.2     # lets Ctrl+C and stop() take effect quickly


def now_ms():
    """Monotonic clock in milliseconds; never jumps with the wall clock."""
    return time.monotonic_ns() / 1e6


class Receiver:
    def __init__(self, logger, host="0.0.0.0", port=config.AUDIO_PORT, buffer=None):
        self.logger = logger
        self.buffer = buffer      # JitterBuffer, or None to only log
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, port))
        self.sock.settimeout(POLL_TIMEOUT_S)
        self.received = 0
        self.malformed = 0
        self.tracker = LossTracker()
        self._stop = threading.Event()

    @property
    def address(self):
        return self.sock.getsockname()

    def handle(self, data, arrival_ms):
        try:
            _ptype, codec_id, seq, ts, payload = packet.unpack(data)
        except ValueError:
            self.malformed += 1
            self.logger.log(None, None, arrival_ms, len(data), "malformed")
            return
        self.received += 1
        status = self.tracker.on_packet(seq)
        if self.buffer is not None and status in ("ok", "reordered"):
            if self.buffer.push(seq, (codec_id, payload), arrival_ms) == jitter_buffer.LATE:
                status = "late"
        self.logger.log(seq, ts, arrival_ms, len(data), status)

    def run(self):
        while not self._stop.is_set():
            try:
                data, _addr = self.sock.recvfrom(RECV_BUFFER)
            except socket.timeout:
                continue
            self.handle(data, now_ms())

    def stop(self):
        self._stop.set()

    def close(self):
        self.sock.close()


def main():
    parser = argparse.ArgumentParser(description="Receive audio over UDP, log it and play it.")
    parser.add_argument("--host", default="0.0.0.0", help="address to bind (default: all)")
    parser.add_argument("--port", type=int, default=config.AUDIO_PORT)
    parser.add_argument("--log", default="logs/packets.csv", help="per-packet CSV path")
    parser.add_argument("--buffer", type=int, default=100, choices=config.FIXED_BUFFER_MS,
                        help="fixed jitter buffer delay in ms (default 100)")
    parser.add_argument("--out", help="'speaker', or a WAV file path; leave out to only log")
    args = parser.parse_args()

    with PacketLogger(args.log) as logger:
        jb = pl = None
        if args.out:
            from receiver.playout import Playout, SpeakerSink, WavSink
            jb = jitter_buffer.JitterBuffer(args.buffer)
            pl = Playout(jb, SpeakerSink() if args.out == "speaker" else WavSink(args.out))
        rx = Receiver(logger, args.host, args.port, jb)
        where = f", playing to {args.out} with a {args.buffer} ms buffer" if pl else ""
        print(f"Listening on {args.host}:{args.port}, logging to {args.log}{where}. Ctrl+C to stop.")
        if pl:
            pl.start()
        try:
            rx.run()
        except KeyboardInterrupt:
            pass
        finally:
            rx.close()
            if pl:
                pl.stop()
        t = rx.tracker
        print(f"\nStopped. {rx.received} packets, {rx.malformed} malformed, "
              f"{logger.rows} rows written to {args.log}.")
        print(f"Expected {t.expected}, lost {t.lost} ({100 * t.loss_rate:.2f}%), "
              f"duplicates {t.duplicates}, reordered {t.reordered}.")
        if jb:
            print(f"Played {jb.played} frames, late {jb.late}, missing {jb.missing}, "
                  f"interruptions {jb.interruptions}.")


if __name__ == "__main__":
    main()
