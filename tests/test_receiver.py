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
