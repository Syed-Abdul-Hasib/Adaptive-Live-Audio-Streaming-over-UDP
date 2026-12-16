# Checking the packets in Wireshark

We captured one run of each scenario and compared the captures with the logs
written by our programs. **All five captures agree with the logs** on the
packet rate, the sequence numbers and the feedback timing.

## How the captures were made

```bash
docs/captures/capture.sh            # all five scenarios, about 6 minutes
python3 docs/captures/verify.py     # compare them with the logs
```

| Item | Value |
|---|---|
| Runs | S1, S2 (30 ms jitter), S3 (5% loss), S4 and S5, adaptive buffer, PCM, 60 s each |
| Started by | `experiments/run_all.py --only`, which halves the event times of S4 and S5 to fit 60 s |
| Capture tool | `dumpcap`, Wireshark's own capture program, on `lo` |
| Saved per packet | First 64 bytes: all the headers and a few bytes of audio |
| Date | 16 Dec 2026 |

The script runs everything in a private network namespace, which has its own
loopback interface. It needs no `sudo`, and no other traffic gets into the
capture. `dumpcap -s 64` saves the same data as `tcpdump -s 64`; we used it
because `tcpdump` cannot start inside the namespace.

Netem acts on packets as they leave, before they are captured. A capture on
`lo` therefore shows what reached the receiver: lost packets are missing from
it, and delayed packets appear at their delayed time.

Each folder in `docs/captures/` holds the capture and the logs of the same
run. Wireshark does not know our packet formats, so we wrote a small plug-in
that names the fields:

```bash
wireshark -X lua_script:docs/captures/cn_audio.lua docs/captures/S1/adaptive/rep1/S1.pcap
```

## Packet rate and sequence numbers

| Scenario | Sent (log) | Captured | Received (log) | Sent per second (log) | Sent per second (capture) | Largest time difference |
|---|---|---|---|---|---|---|
| S1 | 3000 | 3000 | 3000 | 50.00 | 50.00 | 0.29 ms |
| S2, 30 ms jitter | 3000 | 3000 | 3000 | 50.00 | 49.98 | 11.63 ms |
| S3, 5% loss | 3000 | 2846 | 2846 | 50.00 | 50.02 | 2.88 ms |
| S4 | 3000 | 3000 | 3000 | 50.00 | 50.00 | 2.40 ms |
| S5 | 3000 | 2925 | 2925 | 50.00 | 50.00 | 1.77 ms |

- The sequence numbers in each capture are the ones in `packets.csv`, in the
  same order.
- The rate from the capture is the rise in sequence number divided by the
  time, so it counts lost packets as well.
- The time difference compares the capture's arrival time of each packet with
  the receiver's log, after removing the constant offset between their clocks.
  It stays below one 20 ms frame.

## Header fields

![Audio packets in Wireshark](captures/header.png)

`verify.py` checks the header of every captured audio packet: version 1, type
1, codec 0 (PCM), a timestamp of 320 x the sequence number, a payload length of
640, and an IP packet of 680 bytes. All of them match.

The S5 capture shows the outage directly. Netem dropped every packet for 1.5
seconds, and 75 sequence numbers are missing:

![The outage in S5](captures/outage.png)

## Feedback timing

![Feedback reports in Wireshark](captures/feedback.png)

| Scenario | Reports captured | Reports logged | Median gap | Shortest to longest gap | Largest time difference |
|---|---|---|---|---|---|
| S1 | 120 | 120 | 500.0 ms | 480 to 520 ms | 0.08 ms |
| S2, 30 ms jitter | 119 | 119 | 498.4 ms | 445 to 566 ms | 0.62 ms |
| S3, 5% loss | 112 | 112 | 504.3 ms | 447 to 1030 ms | 1.17 ms |
| S4 | 119 | 119 | 500.0 ms | 418 to 591 ms | 0.27 ms |
| S5 | 117 | 117 | 500.0 ms | 500 to 2000 ms | 0.25 ms |

Netem on `lo` affects the feedback too. Jitter spreads the gaps around 500 ms,
and a lost report shows as a gap of about 1000 ms. In S5, three reports in a
row were lost during the outage, which gives the 2000 ms gap.

The captures also hold 2 or 3 reports from after the sender stopped. The
receiver was still running, but nothing was left to log them, so the table
leaves them out.

## Feedback overhead

| Scenario | Audio bytes | Feedback bytes | Feedback share of all traffic |
|---|---|---|---|
| S1 | 2,040,000 | 4,920 | 0.24% |
| S2, 30 ms jitter | 2,040,000 | 4,879 | 0.24% |
| S3, 5% loss | 1,935,280 | 4,592 | 0.24% |
| S4 | 2,040,000 | 4,879 | 0.24% |
| S5 | 1,989,000 | 4,797 | 0.24% |

Sizes include the IP and UDP headers: 680 bytes per audio packet and 41 per
report. Feedback costs 82 bytes per second, whatever the codec. With Opus,
whose packets average about 84 bytes on our test audio, we estimate the share
at about 1.9%. We did not capture an Opus run.

## One repeated run

The S4 capture was made twice. In the first run the capture held all 3000
packets, but the receiver logged only 2970. The receiver program had stopped
for 2.5 seconds, about 11.5 seconds into the run, while packets kept arriving
on time. They waited in the socket's buffer until it was full, and 30 were then
dropped inside the receiving computer. We did not find out what stopped the
program. None of the S1 to S4 runs in `results/` has a pause in arrivals longer
than 300 ms, so we treated it as a one-off and repeated the run.

It is a useful reminder that a packet can reach the computer and still not
reach the program, and the logs alone cannot show where it was lost.
