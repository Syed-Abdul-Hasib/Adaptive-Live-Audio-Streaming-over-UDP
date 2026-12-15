import csv
import json
import struct
import wave

import pytest

from common import config, packet
from tests import check_run as cr

FRAME = config.FRAME_BYTES


def write_csv(path, fields, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        w.writerows(rows)


def write_wav(path, data):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(data)


def audio(frames):
    return b"".join(struct.pack("<h", (i * 37 + f) % 3000) * 320 for f, i in enumerate(range(frames)))


def make_run(tmp_path, n=50, lost=(), dups=(), played=None, gap_after=None, received_audio=None, meta=None):
    """A small run folder. Arrivals every 20 ms, with an optional 3 s gap after seq gap_after."""
    folder = tmp_path / "run"
    folder.mkdir()
    write_csv(folder / "sent.csv", ("seq", "timestamp", "send_ms"),
              [(s, s * 320, s * 20) for s in range(n)])
    rows, t = [], 1000.0
    for s in range(n):
        if s in lost:
            continue
        rows.append((s, s * 320, f"{t:.3f}", 652, "ok"))
        if s in dups:
            rows.append((s, s * 320, f"{t + 1:.3f}", 652, "duplicate"))
        t += 3000 if s == gap_after else 20
    write_csv(folder / "packets.csv", ("seq", "sender_ts", "arrival_ms", "size", "status"), rows)
    if played is None:
        played = [(float(r[2]) + 60, r[0], "played") for r in rows if r[4] == "ok"]
    write_csv(folder / "playout.csv", ("time_ms", "seq", "kind"), played)
    if received_audio is not None:
        write_wav(folder / "received.wav", received_audio)
    (folder / "meta.json").write_text(json.dumps(meta or {"seconds": 1}))
    return cr.Run(str(folder))


def test_accounting_counts_loss_at_the_end(tmp_path):
    status, detail = cr.check_accounting(make_run(tmp_path, lost={10, 48, 49}))
    assert status == cr.PASS
    assert "lost 3" in detail and "2 lost after the last arrival" in detail


def test_accounting_fails_on_a_packet_never_sent(tmp_path):
    run = make_run(tmp_path)
    run.packets.append({"seq": "999", "sender_ts": "0", "arrival_ms": "5000", "size": "652", "status": "ok"})
    assert cr.check_accounting(run)[0] == cr.FAIL


def test_loss_within_one_point_of_netem(tmp_path):
    run = make_run(tmp_path, n=200, lost=set(range(0, 200, 20)))     # 5%
    assert cr.check_loss_and_duplicates(run, expect_loss=5)[0] == cr.PASS
    assert cr.check_loss_and_duplicates(run, expect_loss=10)[0] == cr.FAIL


def test_loss_read_from_meta(tmp_path):
    run = make_run(tmp_path, n=100, lost={1, 2}, meta={"netem_applied": True, "netem": "delay=50 loss=2"})
    status, detail = cr.check_loss_and_duplicates(run)
    assert status == cr.PASS and "netem 2%" in detail


def test_duplicate_played_twice_fails(tmp_path):
    played = [(1000 + 20 * s, s, "played") for s in range(5)] + [(1100, 3, "played")]
    run = make_run(tmp_path, n=5, dups={3}, played=played)
    status, detail = cr.check_loss_and_duplicates(run)
    assert status == cr.FAIL and "1 frames played twice" in detail


def test_duplicates_that_do_not_play_twice_pass(tmp_path):
    status, detail = cr.check_loss_and_duplicates(make_run(tmp_path, dups={3, 7}))
    assert status == cr.PASS and "2 duplicates arrived, 0 frames played twice" in detail


def test_pcm_exact(tmp_path):
    original = audio(50)
    write_wav(tmp_path / "orig.wav", original)
    run = make_run(tmp_path, received_audio=original + bytes(2 * FRAME))   # trailing silence is fine
    assert cr.check_pcm_exact(run, str(tmp_path / "orig.wav"))[0] == cr.PASS


def test_pcm_one_wrong_sample_fails(tmp_path):
    original = audio(50)
    write_wav(tmp_path / "orig.wav", original)
    bad = bytearray(original)
    bad[1000] ^= 1
    status, detail = cr.check_pcm_exact(make_run(tmp_path, received_audio=bytes(bad)), str(tmp_path / "orig.wav"))
    assert status == cr.FAIL and "sample 500 differs" in detail


def test_pcm_skips_runs_with_loss(tmp_path):
    write_wav(tmp_path / "orig.wav", audio(50))
    played = [(0, s, "played" if s != 5 else "missing") for s in range(50)]
    run = make_run(tmp_path, lost={5}, played=played, received_audio=audio(50))
    assert cr.check_pcm_exact(run, str(tmp_path / "orig.wav"))[0] == cr.SKIP


def write_pcap(path, seqs, linktype=1):
    head = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 64, linktype)
    body = b""
    for s in seqs:
        payload = packet.pack(s, s * 320, bytes(FRAME))
        udp = struct.pack("!HHHH", 40000, config.AUDIO_PORT, 8 + len(payload), 0) + payload
        ip = bytes([0x45, 0]) + struct.pack("!H", 20 + len(udp)) + bytes(5) + bytes([17]) + bytes(10)
        frame = (bytes(12) + b"\x08\x00" if linktype == 1 else b"") + ip + udp
        snap = frame[:64]                                  # tcpdump -s 64
        body += struct.pack("<IIII", 0, 0, len(snap), len(frame)) + snap
    with open(path, "wb") as f:
        f.write(head + body)


@pytest.mark.parametrize("linktype", [1, 101])
def test_capture_matches_sender_log(tmp_path, linktype):
    run = make_run(tmp_path, lost={4})
    write_pcap(tmp_path / "run" / "capture.pcap", range(50), linktype)
    status, detail = cr.check_capture(run)
    assert status == cr.PASS and "sender log" in detail


def test_capture_matches_receiver_log(tmp_path):
    run = make_run(tmp_path, lost={4})
    write_pcap(tmp_path / "run" / "capture.pcap", [s for s in range(50) if s != 4])
    status, detail = cr.check_capture(run)
    assert status == cr.PASS and "receiver log" in detail


def test_capture_mismatch_fails(tmp_path):
    run = make_run(tmp_path, lost={4})
    write_pcap(tmp_path / "run" / "capture.pcap", [s for s in range(50) if s not in (4, 9)])
    assert cr.check_capture(run)[0] == cr.FAIL


def test_no_capture_is_skipped(tmp_path):
    assert cr.check_capture(make_run(tmp_path))[0] == cr.SKIP


def test_outage_recovery(tmp_path):
    status, detail = cr.check_outage(make_run(tmp_path, gap_after=20))
    assert status == cr.PASS and "3.0 s outage" in detail


def test_slow_outage_recovery_fails(tmp_path):
    run = make_run(tmp_path, gap_after=20)
    back = float(next(r for r in run.packets if r["seq"] == "21")["arrival_ms"])
    run.playout = [r for r in run.playout if float(r["time_ms"]) < back
                   or float(r["time_ms"]) > back + 1500]
    assert cr.check_outage(run)[0] == cr.FAIL


def test_no_outage_is_skipped(tmp_path):
    assert cr.check_outage(make_run(tmp_path))[0] == cr.SKIP


def test_main_exit_status(tmp_path, capsys):
    make_run(tmp_path, gap_after=20)
    assert cr.main([str(tmp_path)]) == 0
    assert "0 failed" in capsys.readouterr().out
