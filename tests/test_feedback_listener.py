import csv
import io
import socket
import time

from common import config, packet
from control import feedback
from sender.feedback_listener import FeedbackListener
from sender.sender import Sender


def make_listener(**kw):
    log = io.StringIO()
    return FeedbackListener(port=0, host="127.0.0.1", log_file=log, **kw), log


def test_classifies_and_logs_reports():
    fl, log = make_listener()
    assert fl.handle(feedback.pack(100, 0.05, 0.01, 12, 80), 0) == "ok"
    assert fl.handle(b"\x00" * 5, 10) == "malformed"
    assert fl.handle(feedback.pack(90, 0.5, 0.5, 99, 99), 20) == "old"
    assert fl.latest == feedback.Feedback(100, 0.05, 0.01, 12.0, 80.0)
    assert fl.handle(feedback.pack(125, 0.0, 0.0, 5, 60), 500) == "ok"
    assert fl.latest.highest_seq == 125
    fl.sock.close()
    rows = list(csv.DictReader(io.StringIO(log.getvalue())))
    assert [r["status"] for r in rows] == ["ok", "malformed", "old", "ok"]
    assert rows[1]["highest_seq"] == ""


def test_keeps_last_values_after_timeout():
    fl, _ = make_listener(timeout_ms=2000)
    fl.handle(feedback.pack(100, 0.1, 0.0, 10, 80), 1000)
    fl.check_timeout(2900)
    assert not fl.timed_out
    fl.check_timeout(3100)
    assert fl.timed_out and fl.latest.highest_seq == 100
    fl.handle(feedback.pack(150, 0.0, 0.0, 10, 60), 3200)
    assert not fl.timed_out and fl.latest.highest_seq == 150
    fl.sock.close()


def test_reports_over_udp_do_not_disturb_pacing():
    fl, _ = make_listener()
    fl.start()
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(1)
    fb_tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    fb_tx.sendto(feedback.pack(3, 0.0, 0.0, 4, 60), ("127.0.0.1", fl.port))
    fb_tx.sendto(b"junk", ("127.0.0.1", fl.port))
    tx = Sender("127.0.0.1", rx.getsockname()[1])
    start = time.monotonic()
    tx.run([bytes(config.FRAME_BYTES)] * 10)  # no more feedback arrives during the run
    elapsed = time.monotonic() - start
    tx.close()
    fl.stop()
    got = [packet.unpack(rx.recv(2048))[2] for _ in range(10)]
    rx.close()
    fb_tx.close()
    assert got == list(range(10))
    assert 0.17 < elapsed < 0.3
    assert fl.counts == {"ok": 1, "malformed": 1, "old": 0}
