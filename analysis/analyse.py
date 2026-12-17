"""Turn the experiment logs into per-run metrics and the results table.

    python3 -m analysis.analyse            # writes analysis/out/ and prints the table

Per run (results/<condition>/<mode>/rep<N>/):
    loss_pct          packets never received / packets sent (sender log)
    late_pct          packets that missed their playout deadline / unique received
    interruptions     runs of one or more silent frames inside the stream
    missing_frames    20 ms slots played as silence because a packet was lost or late
    adjustments       buffer changes (silence inserted to grow, frames skipped to shrink)
    buffer_delay_ms   mean time from a packet's arrival to its playout
    e2e_delay_ms      mean time from sending to playout (same clock on one machine)
    jitter_ms         mean RFC 3550 jitter over the run
    feedback_pct      feedback bytes as a share of all bytes, with UDP/IP headers

Sender and receiver ran on one machine, so their monotonic clocks are the same
clock and the delays above are exact.
"""

import glob
import json
import os

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "results")
OUT = os.path.join(ROOT, "analysis", "out")
MODES = ("adaptive", "fixed60", "fixed100", "fixed200")
MODE_LABEL = {"adaptive": "Adaptive", "fixed60": "Fixed 60 ms", "fixed100": "Fixed 100 ms", "fixed200": "Fixed 200 ms"}
CONDITIONS = ("S1", "S2-j10", "S2-j30", "S2-j50", "S2-j100", "S3-l1", "S3-l5", "S3-l10", "S4", "S5")
UDP_IP_HEADERS = 28        # 20-byte IPv4 + 8-byte UDP
FEEDBACK_BYTES = 13


def run_folders():
    return sorted(glob.glob(os.path.join(RESULTS, "*", "*", "rep*")))


def run_metrics(folder):
    meta = json.load(open(os.path.join(folder, "meta.json")))
    sent = pd.read_csv(os.path.join(folder, "sent.csv"))
    pkts = pd.read_csv(os.path.join(folder, "packets.csv"))
    play = pd.read_csv(os.path.join(folder, "playout.csv"))
    iv = pd.read_csv(os.path.join(folder, "intervals.csv"))
    fb = pd.read_csv(os.path.join(folder, "feedback.csv"))

    unique = pkts[pkts.status.isin(["ok", "reordered", "late"])].drop_duplicates("seq")
    played = play[play.kind == "played"].merge(unique[["seq", "arrival_ms"]], on="seq")
    played = played.merge(sent[["seq", "send_ms"]], on="seq")
    last = iv.iloc[-1]
    audio_bytes = len(sent) * (pkts["size"].iloc[0] + UDP_IP_HEADERS)
    fb_bytes = len(fb) * (FEEDBACK_BYTES + UDP_IP_HEADERS)
    return {
        "condition": meta["condition"], "scenario": meta["scenario"], "mode": meta["mode"], "rep": meta["rep"],
        "sent": len(sent), "received": len(unique),
        "loss_pct": 100 * (1 - len(unique) / len(sent)),
        "late_pct": 100 * (unique.status == "late").sum() / max(1, len(unique)),
        "interruptions": int(last.interruptions), "missing_frames": int(last.missing),
        "adjustments": int(last.grown + last.skipped),
        "buffer_delay_ms": (played.time_ms - played.arrival_ms).mean(),
        "e2e_delay_ms": (played.time_ms - played.send_ms).mean(),
        "jitter_ms": iv.jitter_ms[iv.received > 0].mean(),
        "feedback_pct": 100 * fb_bytes / (audio_bytes + fb_bytes),
    }


def all_runs():
    return pd.DataFrame(run_metrics(f) for f in run_folders())


def summary(runs):
    cols = ["loss_pct", "late_pct", "interruptions", "missing_frames", "adjustments",
            "buffer_delay_ms", "e2e_delay_ms", "jitter_ms"]
    s = runs.groupby(["condition", "mode"])[cols].mean().reset_index()
    s["condition"] = pd.Categorical(s.condition, CONDITIONS, ordered=True)
    s["mode"] = pd.Categorical(s["mode"], MODES, ordered=True)
    return s.sort_values(["condition", "mode"]).reset_index(drop=True)


def markdown_table(s):
    lines = ["| Condition | Buffer | Loss % | Late % | Interruptions | Buffering delay (ms) | Adjustments |",
             "|---|---|---:|---:|---:|---:|---:|"]
    for r in s.itertuples():
        lines.append(f"| {r.condition} | {MODE_LABEL[r.mode]} | {r.loss_pct:.2f} | {r.late_pct:.2f} | "
                     f"{r.interruptions:.1f} | {r.buffer_delay_ms:.1f} | {r.adjustments:.1f} |")
    return "\n".join(lines)


def main():
    os.makedirs(OUT, exist_ok=True)
    runs = all_runs()
    runs.to_csv(os.path.join(OUT, "runs.csv"), index=False, float_format="%.4f")
    s = summary(runs)
    s.to_csv(os.path.join(OUT, "summary.csv"), index=False, float_format="%.4f")
    table = markdown_table(s)
    with open(os.path.join(OUT, "results_table.md"), "w") as f:
        f.write(table + "\n")
    print(table)
    print(f"\n{len(runs)} runs. Feedback overhead: {runs.feedback_pct.mean():.2f}% of bytes.")


if __name__ == "__main__":
    main()
