# Feasibility test

The proposal planned a Week 1 test: send timestamped UDP packets at
50 packets per second, add delay and loss with tc/netem on Linux, and check
that the receiver sees what netem was set to do. This write-up answers that
question with the logs of the full experiment (turn 20, 16 Dec 2026, see
`docs/environment.md`), rather than a separate early run.

Sender and receiver ran on one machine over `lo`, so both logs use the same
monotonic clock and the one-way delay can be measured directly as
`arrival_ms - send_ms`. Each row below averages the 12 runs of a condition
(4 buffer modes x 3 repeats), 6000 packets each.

## Results

| Condition | netem setting | Packets per second | Gap between sends, 99th percentile | Measured loss (range) | Measured delay, mean ± SD |
|---|---|---|---|---|---|
| S1 | none | 50.000 | 20.43 ms | 0.00% (0.00 to 0.00) | 0.20 ± 0.23 ms |
| S2-j10 | delay 50 ms, jitter 10 ms | 50.000 | 20.38 ms | 0.00% (0.00 to 0.00) | 50.35 ± 5.81 ms |
| S3-l1 | delay 50, jitter 30, loss 1% | 50.000 | 20.42 ms | 0.93% (0.70 to 1.08) | 50.23 ± 17.27 ms |
| S3-l5 | delay 50, jitter 30, loss 5% | 50.000 | 20.43 ms | 5.03% (4.63 to 5.37) | 50.39 ± 17.30 ms |
| S3-l10 | delay 50, jitter 30, loss 10% | 50.000 | 20.41 ms | 9.91% (9.12 to 11.12) | 50.20 ± 17.29 ms |

## What this shows

- **The sender keeps 50 packets per second.** Scheduling against absolute
  target times gives a mean gap of exactly 20.000 ms between sends, with 99%
  of gaps under 20.5 ms and the largest 21.2 ms, so Python's timing is good
  enough.
- **netem adds the delay it is set to.** With 50 ms delay the measured mean is
  50.2 to 50.4 ms. netem's jitter is uniform, so ±10 ms and ±30 ms should give
  standard deviations of 10/√3 = 5.77 ms and 30/√3 = 17.32 ms; we measured
  5.81 ms and 17.27 to 17.30 ms.
- **netem drops the share of packets it is set to.** The average loss is within
  0.1 points of each setting. Single runs vary more, as expected for random
  loss: at 10% one run measured 11.12% (see `docs/environment.md`).
- **On a clean link, nothing is lost and delay is about 0.2 ms.** The
  occasional slightly negative value (lowest -0.09 ms) is because the sender
  logs its send time just after the packet leaves.

So the plan is feasible: UDP, Python timing and netem on Linux behave as
the design assumes.

Recompute this table with:

```bash
.venv/bin/python docs/feasibility.py
```
