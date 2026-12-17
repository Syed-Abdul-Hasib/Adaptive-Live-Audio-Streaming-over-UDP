"""Draw the four report graphs from the experiment results.

    python3 -m analysis.plots          # writes docs/report/figures/*.png

1 late_vs_jitter.png      late packet rate against jitter, every buffer mode
2 delay_vs_jitter.png     buffering delay against jitter: the delay/quality trade-off
3 s4_timeline.png         S4: jitter and the adaptive buffer target over time
4 s5_outage.png           S5: playback around the 3 s outage
"""

import glob
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from analysis.analyse import MODE_LABEL, MODES, RESULTS, ROOT, all_runs  # noqa: E402

FIGURES = os.path.join(ROOT, "docs", "report", "figures")
COLOR = {"adaptive": "#c2185b", "fixed60": "#90a4ae", "fixed100": "#546e7a", "fixed200": "#263238"}
MARKER = {"adaptive": "o", "fixed60": "s", "fixed100": "^", "fixed200": "D"}
JITTER = {"S1": 0, "S2-j10": 10, "S2-j30": 30, "S2-j50": 50, "S2-j100": 100}

plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.alpha": 0.3, "figure.dpi": 150})


def jitter_plot(runs, column, ylabel, title, name):
    data = runs[runs.condition.isin(JITTER)].copy()
    data["jitter"] = data.condition.map(JITTER)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    for m in MODES:
        d = data[data["mode"] == m]
        ax.scatter(d.jitter, d[column], color=COLOR[m], alpha=0.35, s=18, marker=MARKER[m])
        mean = d.groupby("jitter")[column].mean()
        ax.plot(mean.index, mean.values, color=COLOR[m], marker=MARKER[m], lw=2.2 if m == "adaptive" else 1.5,
                label=MODE_LABEL[m])
    ax.set_xlabel("netem jitter (ms), with 50 ms delay; 0 = clean network (S1)")
    ax.set_ylabel(ylabel)
    ax.set_title(title, loc="left", fontsize=12)
    ax.set_xticks(list(JITTER.values()))
    ax.legend(frameon=False)
    fig.text(0.99, 0.01, "Lines: mean of 3 runs. Dots: single runs.", ha="right", fontsize=8, color="#555")
    fig.tight_layout()
    fig.savefig(os.path.join(FIGURES, name))
    plt.close(fig)


def s4_timeline():
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(7, 5), sharex=True, height_ratios=[1, 1.4])
    for i, d in enumerate(sorted(glob.glob(os.path.join(RESULTS, "S4", "adaptive", "rep*")))):
        iv = pd.read_csv(os.path.join(d, "intervals.csv"))
        t = iv.time_ms / 1000
        kw = {"alpha": 0.85, "lw": 1.4, "label": f"Run {i + 1}"}
        top.plot(t, iv.jitter_ms, color=COLOR["adaptive"], **{**kw, "alpha": 0.3 + 0.25 * i})
        bottom.step(t, iv.target_ms, where="post", color=COLOR["adaptive"], **{**kw, "alpha": 0.3 + 0.25 * i})
    for ax in (top, bottom):
        ax.axvspan(30, 60, color="#ffe082", alpha=0.35, lw=0)
    for ms in (60, 100, 200):
        bottom.axhline(ms, color=COLOR[f"fixed{ms}"], ls="--", lw=1)
        bottom.text(121, ms, f"fixed {ms}", va="center", fontsize=8, color=COLOR[f"fixed{ms}"])
    top.set_ylabel("Jitter (ms)")
    top.set_title("S4: 50 ms jitter added at 30 s and removed at 60 s (shaded)", loc="left", fontsize=12)
    bottom.set_ylabel("Adaptive buffer target (ms)")
    bottom.set_xlabel("Time (s)")
    bottom.set_xlim(0, 120)
    bottom.legend(frameon=False, loc="center right")
    fig.tight_layout()
    fig.savefig(os.path.join(FIGURES, "s4_timeline.png"))
    plt.close(fig)


def playback_series(folder, bin_ms=100):
    """Share of 20 ms slots that played audio, per bin, on the stream's clock."""
    pkts = pd.read_csv(os.path.join(folder, "packets.csv"))
    play = pd.read_csv(os.path.join(folder, "playout.csv"))
    t0 = pkts.arrival_ms.iloc[0]
    play["t"] = (play.time_ms - t0) / 1000
    play["ok"] = (play.kind == "played").astype(float)
    play["bin"] = (play.t * 1000 // bin_ms) * bin_ms / 1000
    return play.groupby("bin").ok.mean()


def s5_outage():
    fig, ax = plt.subplots(figsize=(7, 3.8))
    for i, m in enumerate(("adaptive", "fixed200")):
        folder = os.path.join(RESULTS, "S5", m, "rep1")
        s = playback_series(folder)
        s = s[(s.index >= 57) & (s.index <= 67)]
        ax.step(s.index, s.values * 100 - i * 2, where="post", color=COLOR[m], lw=1.8, label=MODE_LABEL[m])
        meta = json.load(open(os.path.join(folder, "meta.json")))
        start, end = meta["events_applied"][0][0], meta["events_applied"][1][0]
    ax.axvspan(start, end, color="#ffcdd2", alpha=0.5, lw=0, label="All packets dropped")
    ax.set_ylim(-8, 108)
    ax.set_ylabel("Frames played (%)")
    ax.set_xlabel("Time (s)")
    ax.set_title("S5: playback stops during the outage and resumes when packets return", loc="left", fontsize=12)
    ax.legend(frameon=False, loc="lower left")
    fig.text(0.99, 0.01, "Run 1 of each mode; 100 ms bins. Fixed 200 ms drawn 2 points lower to keep it visible.",
             ha="right", fontsize=8, color="#555")
    fig.tight_layout()
    fig.savefig(os.path.join(FIGURES, "s5_outage.png"))
    plt.close(fig)


def main():
    os.makedirs(FIGURES, exist_ok=True)
    runs = all_runs()
    jitter_plot(runs, "late_pct", "Late packets (% of received)",
                "Late packets as jitter grows", "late_vs_jitter.png")
    jitter_plot(runs, "buffer_delay_ms", "Mean buffering delay (ms)",
                "Delay each packet waits in the buffer", "delay_vs_jitter.png")
    s4_timeline()
    s5_outage()
    print(f"Wrote 4 graphs to {os.path.relpath(FIGURES, ROOT)}")


if __name__ == "__main__":
    main()
