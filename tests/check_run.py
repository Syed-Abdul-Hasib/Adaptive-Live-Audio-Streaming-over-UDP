"""Five correctness checks on the logs of one or more experiment runs.

    python3 tests/check_run.py results/S1/adaptive/rep1
    python3 tests/check_run.py results            # every run folder below it

A run folder is what experiments/run_all.py writes: sent.csv, packets.csv,
intervals.csv, adjustments.csv, playout.csv, received.wav and meta.json.
A packet capture (*.pcap, or --pcap) is used if present.

Checks:
  1 accounting   sent = unique received + lost, from the sender log, so
                 packets lost at the very end count too; the receiver's own
                 totals agree with its packet log
  2 loss-dups    measured loss within 1 percentage point of the netem loss;
                 no packet ever plays twice, also when netem duplicates them
  3 pcm-exact    on a clean run, the received WAV matches the original
                 sample by sample after lining up the start
  4 capture      sequence numbers in the packet capture match the logs
  5 outage       playback resumes within 1 second after an outage

A check that does not apply to a run (for example the outage check on a run
without an outage) is reported as SKIP with the reason. The exit status is 1
if any check FAILs.
"""

import argparse
import csv
import glob
import json
import os
import struct
import sys
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from common import config  # noqa: E402

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
LOSS_TOLERANCE_PP = 1.0
RESUME_LIMIT_MS = 1000
OUTAGE_MIN_MS = 1000       # an arrival gap this long counts as an outage


# ---------- reading the logs ----------

def read_csv(folder, name):
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        return None
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def read_meta(folder):
    try:
        with open(os.path.join(folder, "meta.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def netem_value(text, key):
    for part in (text or "").split():
        k, _, v = part.partition("=")
        if k == key:
            return float(v)
    return 0.0


class Run:
    def __init__(self, folder):
        self.folder = folder
        self.meta = read_meta(folder)
        self.sent = read_csv(folder, "sent.csv")
        self.packets = read_csv(folder, "packets.csv")
        self.intervals = read_csv(folder, "intervals.csv")
        self.adjustments = read_csv(folder, "adjustments.csv")
        self.playout = read_csv(folder, "playout.csv")

    @property
    def sent_seqs(self):
        return [int(r["seq"]) for r in self.sent]

    def received_seqs(self, statuses=None):
        return [int(r["seq"]) for r in self.packets
                if r["seq"] != "" and (statuses is None or r["status"] in statuses)]


# ---------- check 1: accounting ----------

def check_accounting(run):
    if run.sent is None or run.packets is None:
        return SKIP, "needs sent.csv and packets.csv"
    sent = set(run.sent_seqs)
    if len(sent) != len(run.sent):
        return FAIL, f"sender log repeats sequence numbers ({len(run.sent)} rows, {len(sent)} unique)"
    received = set(run.received_seqs())
    phantom = received - sent
    if phantom:
        return FAIL, f"{len(phantom)} received sequence numbers were never sent, e.g. {sorted(phantom)[:5]}"
    lost = sent - received
    if len(sent) != len(received) + len(lost):
        return FAIL, f"sent {len(sent)} != unique received {len(received)} + lost {len(lost)}"
    tail = 0
    if received:
        tail = sum(1 for s in lost if s > max(received))
    detail = (f"sent {len(sent)} = unique received {len(received)} + lost {len(lost)}"
              + (f" ({tail} lost after the last arrival)" if tail else ""))
    if run.intervals:
        counted = sum(int(r["received"]) for r in run.intervals)
        accepted = len(set(run.received_seqs({"ok", "reordered", "late"})))
        if counted != accepted:
            return FAIL, f"{detail}; but the receiver's intervals count {counted} packets, its log {accepted}"
        detail += f"; receiver totals agree ({counted})"
    return PASS, detail


# ---------- check 2: loss against netem, and duplicates ----------

def check_loss_and_duplicates(run, expect_loss=None):
    if run.sent is None or run.packets is None:
        return SKIP, "needs sent.csv and packets.csv"
    parts, failed = [], False

    sent = set(run.sent_seqs)
    received = set(run.received_seqs())
    measured = 100 * len(sent - received) / len(sent) if sent else 0.0
    loss = expect_loss
    if loss is None and run.meta.get("netem_applied"):
        if not any("loss" in str(e) for e in run.meta.get("events", [])):
            loss = netem_value(run.meta.get("netem"), "loss")
    if loss is None:
        parts.append(f"loss {measured:.2f}% (no fixed netem loss to compare with)")
    else:
        ok = abs(measured - loss) <= LOSS_TOLERANCE_PP
        failed |= not ok
        parts.append(f"loss {measured:.2f}% vs netem {loss:g}% ({'within' if ok else 'NOT within'} "
                     f"{LOSS_TOLERANCE_PP:g} pp)")

    dup_arrivals = sum(1 for r in run.packets if r["status"] == "duplicate")
    if run.playout is None:
        parts.append(f"{dup_arrivals} duplicates arrived; no playout.csv to check playback")
    else:
        played = [int(r["seq"]) for r in run.playout if r["kind"] == "played"]
        twice = len(played) - len(set(played))
        failed |= twice > 0
        parts.append(f"{dup_arrivals} duplicates arrived, {twice} frames played twice")

    if loss is None and run.playout is None:
        return SKIP, "; ".join(parts)
    return (FAIL if failed else PASS), "; ".join(parts)


# ---------- check 3: clean PCM output matches the original ----------

def default_wav(run):
    seconds = run.meta.get("seconds", 120)
    if seconds == 120:
        return os.path.join(ROOT, "experiments", "test_audio.wav")
    # Rehearsal WAVs sit in the results root: <out>/<condition>/<mode>/rep<N>
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(run.folder))),
                        f"test_audio_{seconds}s.wav")


def check_pcm_exact(run, wav_path=None):
    received_path = os.path.join(run.folder, "received.wav")
    if not os.path.exists(received_path) or run.playout is None:
        return SKIP, "needs received.wav and playout.csv"
    kinds = [r["kind"] for r in run.playout]
    if "played" not in kinds:
        return FAIL, "nothing was played"
    last_played = len(kinds) - 1 - kinds[::-1].index("played")
    gaps = sum(1 for k in kinds[:last_played] if k != "played")
    if gaps:
        return SKIP, f"not a clean run: {gaps} silence or adjustment frames during playback"
    if run.sent is not None and run.packets is not None and \
            len(set(run.sent_seqs) - set(run.received_seqs())) > 0:
        return SKIP, "not a clean run: packets were lost"

    wav_path = wav_path or default_wav(run)
    if not os.path.exists(wav_path):
        return SKIP, f"original WAV not found ({wav_path}); pass --wav"
    with wave.open(wav_path, "rb") as w:
        original = w.readframes(w.getnframes())
    with wave.open(received_path, "rb") as w:
        received = w.readframes(w.getnframes())
    # Pad the original's last partial frame the way the sender does.
    if len(original) % config.FRAME_BYTES:
        original += bytes(config.FRAME_BYTES - len(original) % config.FRAME_BYTES)

    # Line up the start: the first frame played is the sender's frame number `first`.
    first = int(next(r["seq"] for r in run.playout if r["kind"] == "played"))
    expected = original[first * config.FRAME_BYTES:]
    if received[:len(expected)] == expected:
        return PASS, (f"{len(expected) // config.SAMPLE_WIDTH} samples identical"
                      + (f" from frame {first}" if first else ""))
    n = min(len(received), len(expected)) // config.SAMPLE_WIDTH
    a = struct.unpack(f"<{n}h", received[:n * 2])
    b = struct.unpack(f"<{n}h", expected[:n * 2])
    bad = next((i for i in range(n) if a[i] != b[i]), n)
    if bad == n:
        return FAIL, f"output ends early: {len(received)} of {len(expected)} bytes"
    return FAIL, f"sample {bad} differs ({a[bad]} vs {b[bad]}), frame {first + bad // config.SAMPLES_PER_FRAME}"


# ---------- check 4: packet capture ----------

def read_capture(path):
    """Yield (time_s, dst_port, ip_bytes, payload) for each UDP packet in a classic pcap file.

    Ethernet, Linux cooked, loopback or raw IP. ip_bytes is the full size from
    the IP header; payload may be cut short by the capture's snap length.
    """
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 24:
        raise ValueError("file too short for a pcap header")
    magic = data[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        endian = "<"
    elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        endian = ">"
    else:
        raise ValueError("not a pcap file (pcapng is not supported; save as pcap)")
    tick = 1e-9 if b"\x3c" in magic else 1e-6
    linktype = struct.unpack(endian + "I", data[20:24])[0] & 0xFFFF
    link_len = {1: 14, 0: 4, 113: 16, 276: 20, 101: 0, 228: 0}.get(linktype)
    if link_len is None:
        raise ValueError(f"unsupported link type {linktype}")
    pos = 24
    while pos + 16 <= len(data):
        sec, frac, incl = struct.unpack(endian + "III", data[pos:pos + 12])
        frame = data[pos + 16:pos + 16 + incl]
        pos += 16 + incl
        ip = frame[link_len:]
        if len(ip) < 20 or ip[0] >> 4 != 4 or ip[9] != 17:
            continue
        udp = ip[(ip[0] & 0x0F) * 4:]
        if len(udp) < 8:
            continue
        yield (sec + frac * tick, struct.unpack("!H", udp[2:4])[0],
               struct.unpack("!H", ip[2:4])[0], udp[8:])


def capture_seqs(path, port=config.AUDIO_PORT):
    """Audio sequence numbers in a pcap file, in capture order."""
    return [struct.unpack("!I", payload[2:6])[0]
            for _t, dst, _size, payload in read_capture(path) if dst == port and len(payload) >= 6]


def check_capture(run, pcap_path=None):
    paths = [pcap_path] if pcap_path else sorted(glob.glob(os.path.join(run.folder, "*.pcap")))
    if not paths:
        return SKIP, "no packet capture in this run"
    if run.sent is None or run.packets is None:
        return SKIP, "needs sent.csv and packets.csv"
    seqs = []
    for p in paths:
        try:
            seqs += capture_seqs(p)
        except (OSError, ValueError) as e:
            return FAIL, f"{os.path.basename(p)}: {e}"
    if not seqs:
        return FAIL, "no audio packets found in the capture"
    captured = set(seqs)
    sent, received = set(run.sent_seqs), set(run.received_seqs())
    lo, hi = min(captured), max(captured)
    sent_part = {s for s in sent if lo <= s <= hi}
    recv_part = {s for s in received if lo <= s <= hi}
    if captured == sent_part:
        return PASS, f"{len(captured)} captured packets match the sender log (seq {lo}-{hi})"
    if captured == recv_part:
        return PASS, f"{len(captured)} captured packets match the receiver log (seq {lo}-{hi})"
    return FAIL, (f"capture has {len(captured)} sequence numbers in {lo}-{hi}; sender log "
                  f"{len(sent_part)}, receiver log {len(recv_part)}; "
                  f"{len(captured - sent_part)} not sent, {len(recv_part - captured)} received but not captured")


# ---------- check 5: recovery after an outage ----------

def check_outage(run):
    if run.packets is None or run.playout is None:
        return SKIP, "needs packets.csv and playout.csv"
    arrivals = sorted(float(r["arrival_ms"]) for r in run.packets if r["seq"] != "")
    outages = [(a, b) for a, b in zip(arrivals, arrivals[1:]) if b - a >= OUTAGE_MIN_MS]
    if not outages:
        return SKIP, "no outage in this run"
    played = [float(r["time_ms"]) for r in run.playout if r["kind"] == "played"]
    results, failed = [], False
    for start, end in outages:
        resume = next((t for t in played if t >= end), None)
        if resume is None:
            failed = True
            results.append(f"{(end - start) / 1000:.1f} s outage: playback never resumed")
            continue
        delay = resume - end
        failed |= delay > RESUME_LIMIT_MS
        results.append(f"{(end - start) / 1000:.1f} s outage: playback resumed {delay:.0f} ms after packets returned")
    return (FAIL if failed else PASS), "; ".join(results)


# ---------- running ----------

CHECKS = (
    ("1 accounting", lambda run, a: check_accounting(run)),
    ("2 loss-dups", lambda run, a: check_loss_and_duplicates(run, a.expect_loss)),
    ("3 pcm-exact", lambda run, a: check_pcm_exact(run, a.wav)),
    ("4 capture", lambda run, a: check_capture(run, a.pcap)),
    ("5 outage", lambda run, a: check_outage(run)),
)


def find_runs(paths):
    found = []
    for p in paths:
        for dirpath, _dirs, files in os.walk(p):
            if "packets.csv" in files:
                found.append(dirpath)
    return sorted(found)


def check_folder(folder, args):
    run = Run(folder)
    out = []
    for name, fn in CHECKS:
        try:
            status, detail = fn(run, args)
        except Exception as e:  # a broken log must not hide the other checks
            status, detail = FAIL, f"{type(e).__name__}: {e}"
        out.append((name, status, detail))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description="Run the five correctness checks on run folders.")
    p.add_argument("paths", nargs="+", help="run folders, or folders that contain them")
    p.add_argument("--wav", help="original WAV for the PCM check (default: from meta.json)")
    p.add_argument("--pcap", help="packet capture for the capture check (default: *.pcap in the folder)")
    p.add_argument("--expect-loss", type=float, help="loss %% to compare with when meta.json has none")
    args = p.parse_args(argv)

    runs = find_runs(args.paths)
    if not runs:
        p.exit(2, "no run folders found (looking for packets.csv)\n")
    totals = {PASS: 0, FAIL: 0, SKIP: 0}
    failed_runs = []
    for folder in runs:
        print(folder)
        for name, status, detail in check_folder(folder, args):
            totals[status] += 1
            print(f"  {status}  {name:13s} {detail}")
            if status == FAIL and folder not in failed_runs:
                failed_runs.append(folder)
    print(f"\n{len(runs)} run(s): {totals[PASS]} passed, {totals[FAIL]} failed, {totals[SKIP]} skipped")
    for folder in failed_runs:
        print(f"  repeat: {folder}")
    return 1 if failed_runs else 0


if __name__ == "__main__":
    sys.exit(main())
