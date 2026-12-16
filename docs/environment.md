# Experiment environment

The full experiment (turn 20) ran on one machine, with sender and receiver
both on the loopback interface `lo`. Netem impaired every packet leaving `lo`,
so the audio stream and the feedback reports were both affected.

| Item | Value |
|---|---|
| Machine | Laptop, Intel Core i5-10210U (4 cores, 8 threads), 6.8 GiB RAM |
| Operating system | Ubuntu 26.04.1 LTS, Linux 7.0.0-48-generic |
| Python | 3.14.4, packages from `requirements.txt` in `.venv` |
| Network emulation | `tc` from iproute2 6.19.0, netem on `lo` |
| Code | Commit `f5b7471`, plus the `run_all.py` change committed just before these results (it only affects re-runs, and no run was repeated) |
| Started | 16 Dec 2026, 10:57 |
| Finished | 16 Dec 2026, 15:04 (about 4 hours 7 minutes) |
| Command | `python3 -m experiments.run_all --iface lo` |

## What ran

10 conditions from `experiments/scenarios.csv` x 4 buffer modes (adaptive,
fixed 60, 100 and 200 ms) x 3 repeats = 120 runs of 120 s each, streaming
`experiments/test_audio.wav` with the PCM codec. All 120 runs completed:
6000 packets sent in every run. The runner's console output is in
`results/run_log.txt`.

Each run folder, `results/<condition>/<mode>/rep<N>/`, holds the CSV logs and
`meta.json`. The received audio (`received.wav`) is kept locally but not in
git, because together the files are about 450 MB.

## Correctness checks

`python3 tests/check_run.py results` gave 302 passed, 1 failed and 297 skipped.

| Check | Passed | Failed | Skipped |
|---|---|---|---|
| 1 Accounting | 120 | 0 | 0 |
| 2 Loss and duplicates | 119 | 1 | 0 |
| 3 PCM exact | 51 | 0 | 69 (runs with loss or late packets) |
| 4 Packet capture | 0 | 0 | 120 (no captures in these runs; see turn 15) |
| 5 Outage recovery | 12 | 0 | 108 (only S5 has an outage) |

The one failure is `S3-l10/adaptive/rep3`: measured loss 11.12% against the
10% netem setting, 0.12 points outside the 1-point tolerance. This is random
variation, not a fault: with 6000 packets at 10% loss, the measured rate
varies by about ±0.4 points (one standard deviation), so a result 1.1 points
away is expected in roughly 1 run in 100. We kept the run rather than
repeating it, because repeating runs until they pass would bias the results.
