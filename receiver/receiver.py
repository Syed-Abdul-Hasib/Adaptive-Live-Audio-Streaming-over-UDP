"""Basic UDP receiver: unpacks audio packets and logs each one to CSV.

Run from the repository root:
    python3 -m receiver.receiver --log logs/packets.csv
Stop with Ctrl+C.
"""

import argparse
import socket
import threading
import time

from common import config, packet
from receiver.logger import PacketLogger
from receiver.tracker import LossTracker

RECV_BUFFER = 2048       # larger than any packet we send
POLL_TIMEOUT_S = 0.2     # lets Ctrl+C and stop() take effect quickly


def now_ms():
    """Monotonic clock in milliseconds; never jumps with the wall clock."""
    return time.monotonic_ns() / 1e6


class Receiver:
    def __init__(self, logger, host="0.0.0.0", port=config.AUDIO_PORT):
        self.logger = logger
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
            _ptype, _codec, seq, ts, _payload = packet.unpack(data)
        except ValueError:
            self.malformed += 1
            self.logger.log(None, None, arrival_ms, len(data), "malformed")
            return
        self.received += 1
        status = self.tracker.on_packet(seq)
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
    parser = argparse.ArgumentParser(description="Receive audio packets over UDP and log them.")
    parser.add_argument("--host", default="0.0.0.0", help="address to bind (default: all)")
    parser.add_argument("--port", type=int, default=config.AUDIO_PORT)
    parser.add_argument("--log", default="logs/packets.csv", help="per-packet CSV path")
    args = parser.parse_args()

    with PacketLogger(args.log) as logger:
        rx = Receiver(logger, args.host, args.port)
        print(f"Listening on {args.host}:{args.port}, logging to {args.log}. Ctrl+C to stop.")
        try:
            rx.run()
        except KeyboardInterrupt:
            pass
        finally:
            rx.close()
        t = rx.tracker
        print(f"\nStopped. {rx.received} packets, {rx.malformed} malformed, "
              f"{logger.rows} rows written to {args.log}.")
        print(f"Expected {t.expected}, lost {t.lost} ({100 * t.loss_rate:.2f}%), "
              f"duplicates {t.duplicates}, reordered {t.reordered}.")


if __name__ == "__main__":
    main()
