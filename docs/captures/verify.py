"""Compare each packet capture with the sender's and receiver's logs.

    python3 docs/captures/verify.py

Prints the tables used in docs/wireshark.md. Exits with 1 if any capture
disagrees with its logs.
"""

import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, ROOT)

from common import config, packet  # noqa: E402
from control import feedback  # noqa: E402
from tests.check_run import Run, check_capture, read_capture, read_csv, PASS  # noqa: E402

CLOCK_TOLERANCE_MS = 20    # one frame; capture and log stamp the same packet at slightly different points


def clock_spread(capture_ms, log_ms):
    """Largest disagreement between two clocks after removing their constant offset."""
    offsets = sorted(c - l for c, l in zip(capture_ms, log_ms))
    middle = offsets[len(offsets) // 2]
    return max(abs(o - middle) for o in offsets)


def verify(path):
    folder = os.path.dirname(path)
    run = Run(folder)
    packets = list(read_capture(path))
    audio = [p for p in packets if p[1] == config.AUDIO_PORT]
    reports = [p for p in packets if p[1] == config.FEEDBACK_PORT]
    problems = []

    # Header fields of every audio packet
    seqs = []
    for _t, _port, size, payload in audio:
        vt, codec, seq, ts, length = packet.HEADER.unpack_from(payload)
        seqs.append(seq)
        want = ((packet.VERSION << 4) | packet.TYPE_AUDIO, packet.CODEC_PCM,
                seq * config.SAMPLES_PER_FRAME, config.FRAME_BYTES)
        if (vt, codec, ts, length) != want or size != 20 + 8 + packet.HEADER_SIZE + length:
            problems.append(f"bad header in packet {seq}")

    # Sequence numbers, and arrival order and time, against the receiver's log
    status, detail = check_capture(run, path)
    if status != PASS:
        problems.append(detail)
    if seqs != run.received_seqs():
        problems.append("audio packets are in a different order in packets.csv")
    audio_diff = clock_spread([p[0] * 1000 for p in audio],
                              [float(r["arrival_ms"]) for r in run.packets])
    send = [float(r["send_ms"]) for r in run.sent]
    sent_rate = (len(send) - 1) / (send[-1] - send[0]) * 1000
    # Rate on the wire from the capture alone: sequence numbers count lost packets too.
    wire_rate = (max(seqs) - min(seqs)) / (audio[-1][0] - audio[0][0])

    # Feedback against the sender's log, which stops when the sender does
    logged = read_csv(folder, "feedback.csv")
    captured = [feedback.unpack(p[3]) for p in reports]
    if [f.highest_seq for f in captured[:len(logged)]] != [int(r["highest_seq"]) for r in logged]:
        problems.append("feedback reports differ from feedback.csv")
    fb_diff = clock_spread([p[0] * 1000 for p in reports], [float(r["recv_ms"]) for r in logged])
    during = reports[:len(logged)]
    gaps = [(b[0] - a[0]) * 1000 for a, b in zip(during, during[1:])]
    if max(audio_diff, fb_diff) > CLOCK_TOLERANCE_MS:
        problems.append(f"capture and log times differ by {max(audio_diff, fb_diff):.1f} ms")
    if abs(wire_rate - sent_rate) > 0.5:
        problems.append(f"{wire_rate:.2f} packets/s captured, {sent_rate:.2f} logged")

    audio_bytes, fb_bytes = sum(p[2] for p in audio), sum(p[2] for p in during)
    return {
        "name": run.meta["condition"], "sent": len(run.sent), "captured": len(audio),
        "received": len(run.packets), "sent_rate": sent_rate, "wire_rate": wire_rate,
        "audio_diff": audio_diff, "reports": len(during), "logged": len(logged),
        "after": len(reports) - len(during), "gap": sorted(gaps)[len(gaps) // 2],
        "gap_min": min(gaps), "gap_max": max(gaps), "fb_diff": fb_diff,
        "audio_bytes": audio_bytes, "fb_bytes": fb_bytes,
        "share": 100 * fb_bytes / (audio_bytes + fb_bytes), "problems": problems,
    }


def main():
    paths = sorted(glob.glob(os.path.join(HERE, "*", "*", "*", "*.pcap")))
    if not paths:
        sys.exit("no captures found; run docs/captures/capture.sh first")
    rows = [verify(p) for p in paths]
    print("| Scenario | Sent (log) | Captured | Received (log) | Sent/s (log) | Sent/s (capture) | Time difference, max |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['name']} | {r['sent']} | {r['captured']} | {r['received']} | {r['sent_rate']:.2f} | "
              f"{r['wire_rate']:.2f} | {r['audio_diff']:.2f} ms |")
    print("\n| Scenario | Reports captured | Reports logged | Gap, median | Gap, min to max | Time difference, max |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['name']} | {r['reports']} (+{r['after']} after the sender stopped) | {r['logged']} | "
              f"{r['gap']:.1f} ms | {r['gap_min']:.0f} to {r['gap_max']:.0f} ms | {r['fb_diff']:.2f} ms |")
    print("\n| Scenario | Audio bytes | Feedback bytes | Feedback share |")
    print("|---|---|---|---|")
    for r in rows:
        print(f"| {r['name']} | {r['audio_bytes']} | {r['fb_bytes']} | {r['share']:.2f}% |")
    bad = [r for r in rows if r["problems"]]
    for r in bad:
        print(f"\nFAIL {r['name']}: {'; '.join(r['problems'][:5])}")
    print(f"\n{len(rows) - len(bad)} of {len(rows)} captures agree with the logs")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
