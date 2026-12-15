"""Paced UDP audio sender: one packet every 20 ms, logged to CSV.

Run from the repository root, with a WAV file or the microphone as the source:
    python3 -m sender.sender experiments/test_audio.wav --host 127.0.0.1 --log logs/sent.csv
    python3 -m sender.sender mic --host 127.0.0.1 --log logs/sent.csv
Feedback reports from the receiver are taken on --feedback-port and logged to --feedback-log.
Stop with Ctrl+C.
"""

import argparse
import csv
import os
import socket
import time

from common import codec, config, packet

LOG_FIELDS = ("seq", "timestamp", "send_ms")


def now_ms():
    """Monotonic clock in milliseconds, the same clock the receiver logs with."""
    return time.monotonic_ns() / 1e6


class Sender:
    def __init__(self, host="127.0.0.1", port=config.AUDIO_PORT, codec_name="pcm"):
        self.dest = (host, port)
        self.codec = codec.get_codec(codec_name)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sent = 0

    def run(self, frames, log_writer=None):
        """Send each frame at start + seq * 20 ms.

        Targets are absolute, so a late wake-up is not carried into later packets
        the way a fixed sleep after each send would drift.
        """
        start = now_ms()
        for seq, pcm in enumerate(frames):
            target = start + seq * config.FRAME_MS
            delay = target - now_ms()
            if delay > 0:
                time.sleep(delay / 1000)
            ts = (seq * config.SAMPLES_PER_FRAME) & 0xFFFFFFFF  # RTP-style sample clock
            self.sock.sendto(packet.pack(seq, ts, self.codec.encode(pcm), codec=self.codec.id), self.dest)
            if log_writer:
                log_writer.writerow((seq, ts, f"{now_ms():.3f}"))
            self.sent += 1

    def close(self):
        self.sock.close()


def main():
    from sender.audio_source import MicSource, WavSource
    from sender.feedback_listener import FeedbackListener

    parser = argparse.ArgumentParser(description="Send audio over UDP at a steady 50 packets per second.")
    parser.add_argument("source", help="16 kHz mono 16-bit WAV file, or 'mic' for the microphone")
    parser.add_argument("--host", default="127.0.0.1", help="receiver address")
    parser.add_argument("--port", type=int, default=config.AUDIO_PORT)
    parser.add_argument("--codec", default="pcm", choices=sorted(codec.CODECS))
    parser.add_argument("--log", default="logs/sent.csv", help="per-packet CSV path")
    parser.add_argument("--feedback-port", type=int, default=config.FEEDBACK_PORT, help="port for receiver feedback")
    parser.add_argument("--feedback-log", default="logs/feedback.csv", help="feedback report CSV path")
    args = parser.parse_args()

    try:
        if args.source == "mic":
            source = MicSource()
        else:
            source = WavSource(args.source)
    except (RuntimeError, ValueError, OSError) as e:  # OSError: missing or unreadable WAV
        parser.exit(1, f"error: {e}\n")
    for path in (args.log, args.feedback_log):
        if os.path.dirname(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
    tx = Sender(args.host, args.port, args.codec)
    with open(args.log, "w", newline="") as f, open(args.feedback_log, "w", newline="") as fb_file:
        try:
            listener = FeedbackListener(args.feedback_port, log_file=fb_file).start()
        except OSError as e:
            parser.exit(1, f"error: cannot listen for feedback on port {args.feedback_port}: {e}\n")
        writer = csv.writer(f)
        writer.writerow(LOG_FIELDS)
        print(f"Sending {args.source} ({tx.codec.name}) to {args.host}:{args.port}, logging to {args.log}. Ctrl+C to stop.")
        try:
            tx.run(source.frames(), writer)
        except KeyboardInterrupt:
            pass
        finally:
            tx.close()
            listener.stop()
    print(f"\nStopped. {tx.sent} packets sent. Feedback reports: {listener.counts}")


if __name__ == "__main__":
    main()
