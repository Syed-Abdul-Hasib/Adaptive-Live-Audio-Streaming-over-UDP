"""Recompute the table in docs/feasibility.md from the experiment results."""

import glob
import os

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONDITIONS = ("S1", "S2-j10", "S3-l1", "S3-l5", "S3-l10")


def run_stats(folder):
    sent = pd.read_csv(os.path.join(folder, "sent.csv"))
    pkts = pd.read_csv(os.path.join(folder, "packets.csv"))
    unique = pkts[pkts.status != "duplicate"].drop_duplicates("seq")
    delay = unique.merge(sent, on="seq").eval("arrival_ms - send_ms")
    gaps = np.diff(sent.send_ms.values)
    seconds = (sent.send_ms.iloc[-1] - sent.send_ms.iloc[0]) / 1000
    return {"rate": (len(sent) - 1) / seconds, "gap_p99": np.percentile(gaps, 99),
            "loss": 100 * (1 - len(unique) / len(sent)),
            "delay_mean": delay.mean(), "delay_sd": delay.std()}


def main():
    print("| Condition | Packets/s | Gap p99 (ms) | Loss % (range) | Delay mean ± SD (ms) |")
    print("|---|---|---|---|---|")
    for cond in CONDITIONS:
        runs = pd.DataFrame(run_stats(d) for d in sorted(glob.glob(os.path.join(ROOT, "results", cond, "*", "rep*"))))
        m = runs.mean()
        print(f"| {cond} | {m.rate:.3f} | {m.gap_p99:.2f} | {m.loss:.2f} ({runs.loss.min():.2f} to "
              f"{runs.loss.max():.2f}) | {m.delay_mean:.2f} ± {m.delay_sd:.2f} |")


if __name__ == "__main__":
    main()
