import csv
import socket
import threading
import time

from common import packet
from common.config import FRAME_BYTES
from receiver.logger import FIELDS, PacketLogger
from receiver.receiver import Receiver


def test_packets_reach_the_csv(tmp_path):
    path = tmp_path / "packets.csv"
    with PacketLogger(str(path)) as logger:
        rx = Receiver(logger, "127.0.0.1", 0)
        thread = threading.Thread(target=rx.run)
        thread.start()

        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for seq in range(5):
            tx.sendto(packet.pack(seq, seq * 320, bytes(FRAME_BYTES)), rx.address)
        tx.sendto(b"junk", rx.address)
        tx.close()

        deadline = time.monotonic() + 2
        while logger.rows < 6 and time.monotonic() < deadline:
            time.sleep(0.01)
        rx.stop()
        thread.join()
        rx.close()

    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    assert tuple(rows[0].keys()) == FIELDS
    ok = [r for r in rows if r["status"] == "ok"]
    assert [int(r["seq"]) for r in ok] == [0, 1, 2, 3, 4]
    assert [int(r["sender_ts"]) for r in ok] == [0, 320, 640, 960, 1280]
    assert all(int(r["size"]) == 652 for r in ok)
    assert [r["status"] for r in rows].count("malformed") == 1
    arrivals = [float(r["arrival_ms"]) for r in rows]
    assert arrivals == sorted(arrivals)


def test_interval_runs_policy_and_sends_feedback(tmp_path):
    from control import feedback
    from control.policy import AdaptivePolicy
    from receiver.jitter_buffer import JitterBuffer
    from receiver.stats import StatsLog

    fb_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    fb_sock.bind(("127.0.0.1", 0))
    fb_sock.settimeout(1)
    stats = StatsLog(str(tmp_path / "iv.csv"), str(tmp_path / "adj.csv"), out=None)
    with PacketLogger(str(tmp_path / "p.csv")) as logger:
        policy = AdaptivePolicy()
        rx = Receiver(logger, "127.0.0.1", 0, JitterBuffer(policy.target_ms), policy, stats,
                      feedback_port=fb_sock.getsockname()[1])
        # 25 packets with heavy jitter: arrivals swing 0-60 ms around the 20 ms grid.
        for seq in range(25):
            rx.handle(packet.pack(seq, seq * 320, bytes(FRAME_BYTES)),
                      1000 + seq * 20 + (60 if seq % 2 else 0), ("127.0.0.1", 9))
        rx.on_interval(1500)
        rx.close()
    stats.close()

    report = feedback.unpack(fb_sock.recv(64))
    fb_sock.close()
    assert report.highest_seq == 24
    assert report.jitter_ms > 10
    assert rx.last_decision.target_ms == 60          # one frame up from 40 ms
    with open(tmp_path / "iv.csv", newline="") as f:
        row = next(csv.DictReader(f))
    assert int(row["received"]) == 25 and int(row["target_ms"]) == 60


def test_sender_restart_starts_a_new_stream(tmp_path):
    from receiver.jitter_buffer import JitterBuffer
    buf = JitterBuffer(60)
    rx = Receiver(PacketLogger(str(tmp_path / "p.csv")), port=0, buffer=buf)
    frame = bytes(640)
    for seq in range(1000, 1500):
        rx.handle(packet.pack(seq, seq * 20, frame), seq * 20.0)
    t = 30000.0
    for seq in range(0, 10):          # sender restarted at seq 0
        rx.handle(packet.pack(seq, seq * 20, frame), t + seq * 20)
    assert rx.restarts == 1
    assert rx.tracker.highest == 9 and rx.tracker.lost == 0
    assert buf.base_seq == __import__("receiver.receiver").receiver.RESTART_PACKETS - 1
    rx.sock.close()


def test_one_stray_packet_does_not_hijack_the_stream(tmp_path):
    rx = Receiver(PacketLogger(str(tmp_path / "p.csv")), port=0)
    frame = bytes(640)
    for seq in range(100):
        rx.handle(packet.pack(seq, seq * 20, frame), seq * 20.0)
    rx.handle(packet.pack(4_000_000_000, 0, frame), 2000.0)
    rx.handle(packet.pack(100, 2000, frame), 2000.0)
    assert rx.restarts == 0 and rx.tracker.highest == 100 and rx.tracker.lost == 0
    rx.sock.close()


def test_unknown_codec_or_type_is_malformed(tmp_path):
    rx = Receiver(PacketLogger(str(tmp_path / "p.csv")), port=0)
    rx.handle(packet.pack(0, 0, bytes(640), codec=7), 0.0)
    rx.handle(packet.pack(1, 0, bytes(640), ptype=packet.TYPE_PARITY), 0.0)
    assert rx.malformed == 2 and rx.received == 0
    rx.sock.close()
