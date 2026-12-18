# Adaptive Live Audio Streaming over UDP

Semester project for EE 347 Computer Networks, Fall 2026 (BSDS 3A), NUST SEECS.

A sender streams live or recorded audio over a LAN using UDP. The receiver
detects lost and late packets, smooths out jitter with a playout buffer, and
adapts the buffer size to network conditions. We compare the adaptive buffer
with fixed buffers under delay, jitter and loss created with Linux `tc/netem`.

The report is in [docs/report/report.md](docs/report/report.md) and the
Wireshark verification in [docs/wireshark.md](docs/wireshark.md).

## Team

| Member | Main area |
|---|---|
| Arqam Waheed | Sender, codec and packet timing |
| Muhammad Abdullah | Receiver, jitter buffer and live statistics |
| Syed Abdul Hasib | Feedback, jitter estimation, adaptation policy and experiments |

## Install

You need Python 3.10 or newer. Streaming works on Linux; the experiments also
need `tc/netem`, which is Linux only. On Ubuntu:

```bash
sudo apt install git python3-venv libportaudio2 libopus0
git clone https://github.com/Syed-Abdul-Hasib/Adaptive-Live-Audio-Streaming-over-UDP.git
cd Adaptive-Live-Audio-Streaming-over-UDP
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The repository is public. If you use an SSH key, you can also clone `git@github.com:Syed-Abdul-Hasib/Adaptive-Live-Audio-Streaming-over-UDP.git` instead.

`libportaudio2` is for the microphone and speaker, and `libopus0` for the Opus
codec. Without them you can still stream WAV files as PCM.

Run every command below from the `Adaptive-Live-Audio-Streaming-over-UDP` folder, and run
`source .venv/bin/activate` first in each new terminal.

## Stream audio

Make the test audio once. It is a 2-minute WAV file of speech-like sounds:

```bash
python3 -m experiments.make_audio
```

**On one machine**, start the receiver in one terminal:

```bash
python3 -m receiver.receiver --out speaker
```

and the sender in a second one:

```bash
python3 -m sender.sender experiments/test_audio.wav
```

You should hear the audio, and the receiver prints its statistics every
second. The sender stops at the end of the file. Stop the receiver with Ctrl+C
to see the totals. With no speaker, use `--out logs/received.wav` and play the
file afterwards.

**On two machines** on the same network, start the receiver the same way on
one of them, find its address with `hostname -I`, and give that address to the
sender on the other:

```bash
python3 -m sender.sender experiments/test_audio.wav --host 192.168.1.20
```

Audio goes to UDP port 5004 on the receiver, and feedback comes back to UDP
port 5005 on the sender. If nothing arrives, allow those ports in the firewall,
for example `sudo ufw allow 5004/udp` on the receiver and
`sudo ufw allow 5005/udp` on the sender.

### Sender options

| To do this | Use |
|---|---|
| Stream the microphone | `mic` in place of the WAV file; Ctrl+C to stop. Use headphones on one machine, to avoid an echo |
| Stream your own file | A 16 kHz, mono, 16-bit WAV file. To convert one: `ffmpeg -i in.mp3 -ar 16000 -ac 1 -c:a pcm_s16le out.wav` |
| Compress with Opus | `--codec opus`. The receiver picks the right decoder by itself. If Opus is missing, the sender says so and sends PCM |

### Adaptive and fixed buffers

The receiver decides how long to hold packets before playing them:

```bash
python3 -m receiver.receiver --out speaker                             # adaptive, 40 to 400 ms (default)
python3 -m receiver.receiver --out speaker --mode fixed --buffer 60    # fixed: 60, 100 or 200 ms
```

To hear the difference on one machine, add jitter to the loopback interface
while the audio plays, and remove it afterwards:

```bash
netem/netem.sh apply lo --delay 50 --jitter 50
netem/netem.sh clear lo
```

### Logs

Both programs write CSV logs to `logs/`, replacing those of the last run.

| File | Written by | One row for each |
|---|---|---|
| `sent.csv` | Sender | Packet sent |
| `feedback.csv` | Sender | Feedback report received |
| `packets.csv` | Receiver | Packet received, with its status (ok, late, duplicate and so on) |
| `intervals.csv` | Receiver | 500 ms interval: loss, late packets, jitter and buffer size |
| `adjustments.csv` | Receiver | Change of the buffer size |
| `playout.csv` | Receiver | 20 ms frame played |

## Folders

| Folder | Contents |
|---|---|
| `common/` | Settings and code used by both sides |
| `sender/` | Audio capture, encoding and sending |
| `receiver/` | Packet reception, jitter buffer and playout |
| `control/` | Feedback, jitter estimation and adaptation policy |
| `netem/` | Network impairment scripts |
| `experiments/` | Test scenarios and runners |
| `analysis/` | Result tables and graphs |
| `tests/` | Automated tests |
| `docs/` | Report and other documentation |

Shared settings such as the audio format, ports and buffer limits are in
`common/config.py`.

## Network impairments

`netem/netem.sh` adds delay, jitter, loss and duplication to packets leaving
an interface. Run it on the sender. It needs root, so it calls `sudo` itself.

```bash
netem/netem.sh apply enp0s3 --delay 50 --jitter 30 --loss 1
netem/netem.sh change enp0s3 --delay 50     # change rules mid-run
netem/netem.sh show enp0s3
netem/netem.sh clear enp0s3
```

Add `--dry-run` to print the `tc` commands without running them.

## Experiments

`experiments/run_all.py` runs scenarios S1 to S5 unattended. Each of the 10
conditions in `experiments/scenarios.csv` runs with the adaptive buffer and
fixed 60, 100 and 200 ms buffers, 3 times: 120 runs of 2 minutes, about
4 hours. Logs go to `results/<condition>/<mode>/rep<N>/`.

```bash
# 10-second rehearsal of every condition
python3 -m experiments.run_all --iface lo --seconds 10 --reps 1 --out results/rehearsal

# Full experiment
python3 -m experiments.run_all --iface lo
```

It asks for your sudo password once, for netem. Finished runs are skipped,
so after a crash run the same command again. Use `--dry-run` to see the plan,
and `--ssh` with `--receiver` to run the receiver on a second machine.

The results of the full experiment are in `results/`, and the machine it ran
on is described in [docs/environment.md](docs/environment.md).

## Tests

```bash
python3 -m pytest                       # unit tests
python3 tests/check_run.py results      # five correctness checks on every experiment run
python3 docs/captures/verify.py         # packet captures against the logs
```

`check_run.py` reports one known failure, `S3-l10/adaptive/rep3`. It is random
variation in the loss, explained in [docs/environment.md](docs/environment.md).

## Results and analysis

The 120 experiment runs are in `results/`, and `docs/environment.md` describes
how they were made. To rebuild the results table and the report's graphs:

```bash
python3 -m analysis.analyse      # analysis/out/: runs.csv, summary.csv, results_table.md
python3 -m analysis.plots        # docs/report/figures/*.png
```

The full project report follows. It is the same text as
`docs/report/report.md`.

---

# Project report

EE 347 Computer Networks, Fall 2026 (BSDS 3A), NUST SEECS

Arqam Waheed, Muhammad Abdullah, Syed Abdul Hasib

Code, logs and results: <https://github.com/Syed-Abdul-Hasib/Adaptive-Live-Audio-Streaming-over-UDP>

## 1. Introduction

Live audio has to arrive on time. A packet that comes after its moment to play
is as useless as one that never came, so the usual answer to loss, sending the
data again, often does not help. The receiver instead holds each packet for a
short time before playing it, which hides differences in network delay. This
holding area is the jitter buffer, and its size is a compromise: too small and
packets miss their turn, too large and the conversation lags.

We built a sender and a receiver that stream speech over UDP, and a receiver
buffer that changes its size as the network changes. We compare it with fixed
buffers of 60, 100 and 200 ms under delay, jitter, loss and a short outage, all
created in a controlled way with Linux `tc/netem`.

## 2. Background

**UDP and TCP.** TCP delivers every byte in order, so one lost segment holds
back everything behind it until it has been sent again. For live audio that
wait is worse than a 20 ms gap. UDP delivers each datagram on its own or not
at all, and leaves the application to number packets, notice loss and decide
when to play. That work is what this project is about.

**Delay, jitter and loss.** One-way delay matters for conversation: ITU-T
G.114 advises keeping it below about 150 ms, and says network planning should
not go above 400 ms. Jitter is the variation in delay between packets. Packets sent
exactly 20 ms apart arrive unevenly, and with enough jitter they arrive out of
order.

**Measuring jitter.** RFC 3550, the RTP standard, defines a running estimate.
For each packet, the transit time is its arrival time minus its sender
timestamp, and D is the change in transit time since the packet before:

    J = J + (|D| - J) / 16

Only differences are used, so the two clocks need not agree. We use this
estimate as it stands. We do not use RTP itself: our header keeps only the
parts of RTP's that we need.

**Adaptive playout.** Ramjee et al. (1994) set the playout delay from a running
average of network delay and its variation, and so follow the network instead
of guessing one value for it. Our policy follows the same idea.

**Codec.** Uncompressed speech at 16 kHz and 16 bits needs 256 kbit/s. Opus
(RFC 6716) is built for interactive audio, supports 20 ms frames and needs a
small fraction of that.

## 3. Architecture

```
        SENDER                                              RECEIVER
 +--------------------+                              +---------------------+
 | WAV file or mic    |                              | Loss, duplicate and |
 | 20 ms frames       |                              | reorder tracking    |
 +---------+----------+                              +----------+----------+
           |                                                    |
 +---------v----------+     audio, UDP port 5004     +----------v----------+
 | PCM or Opus        |     50 packets/s             | Jitter buffer       |
 | header, paced send +------------------------------> adaptive or fixed   |
 +--------------------+                              +----------+----------+
                                                                |
 +--------------------+     feedback, UDP port 5005  +----------v----------+
 | Feedback listener  <------------------------------+ Playout: speaker    |
 | (own thread), log  |     every 500 ms             | or WAV file         |
 +--------------------+                              +---------------------+
```

The sender cuts audio into 20 ms frames, encodes each one, adds a 12-byte
header and sends one packet per frame. The receiver checks the header, works
out from the sequence number whether the packet is new, repeated or out of
order, and puts it in the jitter buffer. A separate playout thread takes one
frame every 20 ms, and plays silence if the frame is not there.

Every 500 ms the receiver averages the jitter and delay variation it measured,
gives them to the buffer policy with the late-packet rate, and sends the same
picture to the sender in a feedback packet. **The adaptation happens at the
receiver.** The sender logs feedback and keeps the latest report, but does not
change what it sends.

| Folder | Role |
|---|---|
| `common/` | Packet format, codecs, and settings shared by both sides |
| `sender/` | Audio sources, paced sending, feedback listener |
| `receiver/` | Packet tracking, jitter buffer, playout, statistics |
| `control/` | Feedback format, jitter estimate, buffer policy |

The programs use the standard Python library for networking and threads, and
both sides log with the monotonic clock, which never jumps when the system
time is corrected.

## 4. Packet format

All fields are in network byte order. The version is 1 in both packets.

### 4.1 Audio packet (12-byte header)

| Offset | Size | Field | Use |
|---|---|---|---|
| 0 | 4 bits | Version | Packets with another version are rejected |
| 0 | 4 bits | Type | 1 is audio. 2 is reserved for parity packets, which we did not build |
| 1 | 1 byte | Codec | 0 is PCM, 1 is Opus. The receiver picks the decoder from it |
| 2 | 4 bytes | Sequence number | Goes up by one per packet. Shows loss, repeats and reordering |
| 6 | 4 bytes | Timestamp | Counts audio samples, so it goes up by 320 per 20 ms frame. Used to measure jitter |
| 10 | 2 bytes | Payload length | Must match the bytes that follow, or the packet is rejected |

A PCM frame is 320 samples of 2 bytes, so the payload is 640 bytes and the
packet 652. With the UDP (8) and IP (20) headers it takes 680 bytes on the
network, far below the usual 1500-byte limit, so packets are never split.

| Codec | Payload | IP packet | Rate with headers | Header share |
|---|---|---|---|---|
| PCM | 640 bytes | 680 bytes | 272 kbit/s | 5.9% |
| Opus | 44 bytes on average | 84 bytes | 34 kbit/s | 47% |

The Opus row was measured on our test audio with the encoder's default
settings. Opus cuts the traffic to about an eighth, and then nearly half of
what is left is headers. That is the price of sending a packet every 20 ms:
longer frames would save headers but add delay.

### 4.2 Feedback packet (13 bytes)

| Offset | Size | Field |
|---|---|---|
| 0 | 4 + 4 bits | Version, and type 3 |
| 1 | 4 bytes | Highest sequence number received |
| 5 | 2 bytes | Loss in the last interval, per mille |
| 7 | 2 bytes | Late packets in the last interval, per mille |
| 9 | 2 bytes | Jitter, ms |
| 11 | 2 bytes | Buffer size now, ms |

Rates are sent as whole numbers out of 1000, which avoids floating-point
formats on the wire.

## 5. Sender

**Audio sources.** The sender reads a 16 kHz mono 16-bit WAV file or the
microphone, and both give 20 ms frames through the same interface. A file in
another format is refused with a message that says what is needed, and the last
partial frame is filled with silence. Every experiment streams the same
generated 2-minute file, so runs can be compared.

**Pacing.** Packets must leave 20 ms apart. Sleeping for 20 ms after each send
would drift, because the time spent encoding and sending, and every late
wake-up, adds to the total. The sender instead works out each target from the
start of the stream:

    target(n) = start + n x 20 ms

and sleeps only until then. A late packet does not delay the next one. In all
120 experiment runs the sender sent all 6000 packets of the 2-minute stream.

**Codecs.** A codec is a small class with an id, `encode` and `decode`. PCM
sends the samples as they are. Opus uses the system's `libopus` through
`opuslib`. If it cannot be loaded, the sender prints a warning and uses PCM,
and the codec field in each header keeps the receiver correct either way. The
experiments use PCM, so that the received audio can be compared with the
original sample by sample.

**Feedback.** A background thread listens on port 5005, so waiting for feedback
never delays audio. It ignores reports that are malformed or older than the
last one accepted, and logs them with the reason. If no report arrives for 2
seconds, it keeps the last values and marks them as timed out.

## 6. Receiver and jitter buffer

The receiver listens on port 5004. Each packet is checked (version, type and
payload length), logged with its arrival time, and then passed to three parts:
a loss tracker, the jitter estimator and the jitter buffer. Every 500 ms the
receiver closes an interval: it writes one row of statistics, runs the buffer
policy, sets the new buffer target and sends a feedback packet to the sender.

### 6.1 Lost, late, repeated and reordered packets

These four cases look alike from the outside, since each one means some audio
did not arrive as planned. The receiver tells them apart from the sequence
number and the arrival time.

| Case | How it is detected | Where |
|---|---|---|
| Lost | A sequence number between the first and the highest seen never arrives | `receiver/tracker.py` |
| Repeated | The sequence number was already received | `receiver/tracker.py` |
| Reordered | It is lower than the highest seen, but was not received before, so it fills a gap | `receiver/tracker.py` |
| Late | It arrives after its play time, or after its slot has already played | `receiver/jitter_buffer.py` |

Loss is counted as in RFC 3550: packets expected (from the first to the highest
sequence number) minus unique packets received. A reordered packet therefore
stops counting as lost once it arrives. Repeats are remembered for the last
3000 sequence numbers (60 s of audio); anything older than that is put aside
as stale rather than guessed at. Packets lost at the very end of a stream leave
no gap that a later packet could reveal, so for those we rely on the sender's
log.

Lost and late are different problems. A lost packet never comes; a late one
comes but is useless, because its moment has passed. Only lateness depends on
the buffer, so the policy reacts to the late rate and not to the loss rate.

### 6.2 The playout clock and deadlines

The first packet to arrive starts the playout clock. It plays `delay` ms after
it arrived, and every later sequence number plays one frame (20 ms) after the
one before it:

    play_time(seq) = start + (seq - first_seq + offset) x 20 ms

This play time is the packet's deadline. A packet that arrives before it waits
in the buffer; one that arrives after it is counted as late and dropped. The
playout thread wakes at each play time and takes every frame that is due. If a
frame's packet is not there, a frame of silence plays in its place, so the
output never falls behind the clock.

Because the clock is fixed by the first packet, a first packet that happens to
be slow makes every later deadline a little more generous, and a fast one makes
them tighter. The adaptive policy corrects for this within a few intervals.

### 6.3 Changing the buffer size while playing

The buffer size can change during a stream, but only by one frame at a time.
`offset` in the formula above counts the frames added or removed so far.

- **Growing** plays one frame of silence in the next slot. Every later frame
  moves back by 20 ms, so each packet gets 20 ms more time to arrive.
- **Shrinking** skips one frame and plays the next one in its slot. Every later
  frame moves forward by 20 ms.

Each step is a single 20 ms change, which is hard to hear in speech, while a
jump of several frames at once would be. A large change of target is spread
over several slots, one frame per slot. The buffer never shrinks below one
frame.

### 6.4 Interruptions and adjustments

We count two kinds of event and keep them apart:

- An **interruption** is a run of one or more silent frames that played because
  the packet was missing (lost or late). Five missing frames in a row are one
  interruption, not five. Silence at the very end of a stream is not counted,
  because nothing shows whether the stream ended or packets were lost; it is
  counted once a later packet plays.
- An **adjustment** is a frame of silence added, or a frame skipped, on purpose
  to change the buffer size.

Both are audible, but they mean different things: interruptions show that the
buffer was too small, and adjustments are the cost of adapting. If they were
counted together, the adaptive buffer would be blamed for its own changes.
Interruptions go into the interval statistics (`intervals.csv`), and each
adjustment is logged with its time, kind and new size (`adjustments.csv`).

### 6.5 The adaptive policy

Every 500 ms the receiver passes three values to the policy in
`control/policy.py`: the mean delay variation and the jitter over the interval
(from `control/jitter.py`), and the late rate. The policy returns a buffer
target, which changes by at most one frame per interval.

The base target follows the proposal (section 4.1):

    target = max(40 ms, delay_var + 4 x jitter)

rounded up to whole frames and kept between 40 and 400 ms. On top of it a
late-rate correction adds one frame whenever more than 2% of packets in an
interval were late, and removes one after 5 seconds below 0.5%. If the formula
target falls by two or more frames, conditions have changed and the correction
is cleared.

Two details differ from the proposal:

1. **Shrinking faster.** In the proposal the buffer shrank by one frame per 5
   quiet seconds, so going from 160 ms down to 40 ms took about 30 s and missed
   objective O5 (settle within 5 s). Here the formula part follows conditions
   directly, and only the correction uses the slow 5-second rule. In simulation
   at 50 ms jitter the target settled from 160 ms to 40 ms within 3.5 s.
2. **Not chasing noise.** The jitter estimate moves around even when the delay
   is constant, and every change of size is audible. So the target grows as soon as
   more delay is wanted, but shrinks only when the wanted delay is more than one
   frame plus 30 ms below it. In simulation this cut the number of changes from
   about 23 to 10 per 25 s.

The fixed buffers used as baselines (60, 100 and 200 ms) go through the same
interface with a policy that never changes its target, so both kinds of run use
exactly the same receiver code.

## 7. Checking the packets in Wireshark

The sender's and receiver's logs are written by our own code, so a mistake in
that code could hide itself. We therefore captured one 60-second run of each
scenario with Wireshark's capture tool and compared the captures with the logs.
The details are in [docs/wireshark.md](docs/wireshark.md).

![Audio packets in Wireshark](docs/captures/header.png)

*Figure 1. Audio packets leave 20 ms apart, and the header holds the expected
fields.*

![Feedback reports in Wireshark](docs/captures/feedback.png)

*Figure 2. The receiver reports back about every 500 ms.*

In all five captures:

- the sequence numbers in the capture are the ones in the receiver's log, in
  the same order;
- the sender's rate, worked out from the capture alone, is 49.98 to 50.02
  packets per second;
- every header field has the expected value;
- the median gap between feedback reports is 498 to 504 ms;
- feedback takes 0.24% of the traffic with PCM. Opus packets are smaller, so
  with Opus we estimate about 1.9%.

## 8. Evaluation

### 8.1 Set-up

All 120 runs ran unattended on one laptop on 16 December 2026, with sender and
receiver on the loopback interface (`docs/environment.md`). netem impaired
every packet leaving the interface, so feedback was impaired along with audio.
Each run streamed the same 2-minute test file with PCM: 6000 packets.

There were 10 network conditions (`experiments/scenarios.csv`), each run with
the adaptive buffer and fixed buffers of 60, 100 and 200 ms, 3 times:

| Scenario | Network | Question |
|---|---|---|
| S1 | No impairment | Does streaming work, and what is the base delay? |
| S2 | 50 ms delay with 10, 30, 50 or 100 ms jitter | How do adaptive and fixed buffers compare as jitter grows? |
| S3 | 50 ms delay, 30 ms jitter, 1, 5 or 10% loss | Is loss measured correctly, and what does it do to playback? |
| S4 | 50 ms delay; 50 ms jitter from 30 s to 60 s | How fast does the adaptive buffer grow and shrink? |
| S5 | No impairment, but every packet dropped from 60 s to 63 s | Does playback recover after an outage? |

The same logs also answered the feasibility question from the proposal
(`docs/feasibility.md`). The sender kept exactly 50 packets per second, and
netem produced the delay, jitter and loss it was set to.

Sender and receiver used the same clock, so delays are exact. Per run we
measured:

- **loss**: packets never received, as a share of packets sent;
- **late packets**: packets that arrived after their play time, as a share of
  packets received;
- **interruptions**: runs of silence caused by missing packets (section 6.4);
- **buffering delay**: the mean time from a packet's arrival to its playout;
- **adjustments**: frames added or skipped by the adaptive buffer on purpose.

`python3 -m analysis.analyse` builds the table below from `results/`, and
`python3 -m analysis.plots` draws Figures 3 to 6.

### 8.2 Correctness

Abdullah's checks (`tests/check_run.py`) ran on all 120 runs: 302 passed,
1 failed and 297 did not apply.

- In every run, packets sent = unique packets received + packets lost, and the
  receiver's totals agreed with its packet log.
- No frame ever played twice.
- Every clean run (51) played back exactly the samples that were sent.
- Every S5 run resumed playback within 1 second of packets returning.
- Measured loss was within 1 percentage point of the netem setting in 119 of
  120 runs. The exception measured 11.12% at a 10% setting. With 6000 packets,
  random loss varies by about ±0.4 points, so this is expected in about one
  run in a hundred. We kept the run instead of repeating it until it passed.

### 8.3 Results

Averages over 3 runs:

| Condition | Buffer | Loss % | Late % | Interruptions | Buffering delay (ms) | Adjustments |
|---|---|---:|---:|---:|---:|---:|
| S1 | Adaptive | 0.00 | 0.00 | 0.0 | 39.9 | 0.0 |
| S1 | Fixed 60 ms | 0.00 | 0.01 | 0.3 | 59.9 | 0.0 |
| S1 | Fixed 100 ms | 0.00 | 0.00 | 0.0 | 99.9 | 0.0 |
| S1 | Fixed 200 ms | 0.00 | 0.00 | 0.0 | 199.9 | 0.0 |
| S2-j10 | Adaptive | 0.00 | 0.00 | 0.0 | 38.7 | 0.7 |
| S2-j10 | Fixed 60 ms | 0.00 | 0.00 | 0.0 | 60.7 | 0.0 |
| S2-j10 | Fixed 100 ms | 0.00 | 0.00 | 0.0 | 97.8 | 0.0 |
| S2-j10 | Fixed 200 ms | 0.00 | 0.00 | 0.0 | 204.6 | 0.0 |
| S2-j30 | Adaptive | 0.01 | 0.08 | 3.7 | 103.7 | 16.7 |
| S2-j30 | Fixed 60 ms | 0.01 | 0.00 | 0.0 | 46.8 | 0.0 |
| S2-j30 | Fixed 100 ms | 0.00 | 0.00 | 0.0 | 81.7 | 0.0 |
| S2-j30 | Fixed 200 ms | 0.00 | 0.00 | 0.0 | 187.9 | 0.0 |
| S2-j50 | Adaptive | 0.01 | 0.31 | 10.3 | 165.9 | 49.3 |
| S2-j50 | Fixed 60 ms | 0.01 | 9.67 | 417.7 | 62.1 | 0.0 |
| S2-j50 | Fixed 100 ms | 0.01 | 0.00 | 0.0 | 96.8 | 0.0 |
| S2-j50 | Fixed 200 ms | 0.02 | 0.00 | 0.0 | 172.9 | 0.0 |
| S2-j100 | Adaptive | 0.02 | 0.41 | 18.0 | 277.6 | 103.3 |
| S2-j100 | Fixed 60 ms | 0.01 | 39.92 | 1430.0 | 49.9 | 0.0 |
| S2-j100 | Fixed 100 ms | 0.01 | 18.82 | 879.0 | 73.6 | 0.0 |
| S2-j100 | Fixed 200 ms | 0.01 | 0.00 | 0.0 | 180.2 | 0.0 |
| S3-l1 | Adaptive | 0.92 | 0.04 | 56.0 | 132.2 | 18.7 |
| S3-l1 | Fixed 60 ms | 1.01 | 0.00 | 58.7 | 54.8 | 0.0 |
| S3-l1 | Fixed 100 ms | 0.89 | 0.00 | 53.3 | 108.2 | 0.0 |
| S3-l1 | Fixed 200 ms | 0.92 | 0.00 | 54.7 | 183.8 | 0.0 |
| S3-l5 | Adaptive | 5.01 | 0.05 | 289.7 | 113.0 | 14.7 |
| S3-l5 | Fixed 60 ms | 5.16 | 0.00 | 292.0 | 40.1 | 0.0 |
| S3-l5 | Fixed 100 ms | 4.79 | 0.00 | 271.3 | 78.5 | 0.0 |
| S3-l5 | Fixed 200 ms | 5.19 | 0.00 | 294.3 | 186.7 | 0.0 |
| S3-l10 | Adaptive | 10.19 | 0.02 | 546.3 | 122.3 | 13.0 |
| S3-l10 | Fixed 60 ms | 10.08 | 0.00 | 547.3 | 53.4 | 0.0 |
| S3-l10 | Fixed 100 ms | 9.68 | 0.00 | 523.3 | 82.8 | 0.0 |
| S3-l10 | Fixed 200 ms | 9.72 | 0.00 | 522.3 | 191.4 | 0.0 |
| S4 | Adaptive | 0.00 | 0.02 | 1.0 | 79.3 | 23.3 |
| S4 | Fixed 60 ms | 0.00 | 0.00 | 0.0 | 59.9 | 0.0 |
| S4 | Fixed 100 ms | 0.00 | 0.00 | 0.0 | 99.9 | 0.0 |
| S4 | Fixed 200 ms | 0.00 | 0.00 | 0.0 | 200.0 | 0.0 |
| S5 | Adaptive | 2.43 | 0.00 | 1.0 | 39.7 | 0.0 |
| S5 | Fixed 60 ms | 2.51 | 0.00 | 1.0 | 59.9 | 0.0 |
| S5 | Fixed 100 ms | 2.51 | 0.00 | 1.0 | 99.8 | 0.0 |
| S5 | Fixed 200 ms | 2.51 | 0.02 | 1.7 | 199.9 | 0.0 |

Feedback took 0.24% of all bytes sent, the same figure the Wireshark captures
gave (section 7).

![Late packets against jitter](docs/report/figures/late_vs_jitter.png)

*Figure 3. Late packets as jitter grows. A fixed buffer works until jitter
outgrows it, then fails quickly: 60 ms fails at 50 ms jitter and 100 ms at
100 ms jitter. The adaptive buffer stays under 0.5% at every level.*

**Late packets (Figure 3).** The adaptive buffer kept late packets at or below
0.41% at every jitter level, never needing to know the right size in advance.
Each fixed buffer worked until jitter outgrew it: fixed 60 ms reached 9.7% late
at 50 ms jitter and 39.9% at 100 ms, and fixed 100 ms reached 18.8% at 100 ms.
Fixed 200 ms had no late packets at any level, but it is always slow.

The fixed results also depend on luck. A fixed buffer's playout clock starts
from the first packet (section 6.2), so a slow first packet gives every later
packet extra time. At 50 ms jitter, fixed 60 ms had no late packets in two runs
and 29% in the third. The adaptive buffer measures the network and corrects
for this, and its three runs ranged only from 0% to 0.52%.

![Buffering delay against jitter](docs/report/figures/delay_vs_jitter.png)

*Figure 4. How long packets wait in the buffer. The adaptive buffer is the
fastest on a calm network, but uses more delay than it needs once jitter
reaches 30 ms.*

**Delay (Figure 4).** On a clean network the adaptive buffer used its 40 ms
minimum, less than any fixed buffer. As jitter grew, it bought its low late
rate with delay. At 30 ms jitter packets waited 104 ms on average, while fixed
60 ms managed with 47 ms and no late packets. At 100 ms jitter they waited
278 ms, against 180 ms for fixed 200 ms, which also had no late packets. The
formula `delay variation + 4 x jitter` is cautious. For netem's even spread of
delays, a buffer as wide as the spread is enough, and the formula asks for
about 1.5 times that: about 155 ms for the 100 ms spread of 50 ms jitter. A
smaller factor than 4 would lower the delay, at some risk of more late packets.

![S4 timeline](docs/report/figures/s4_timeline.png)

*Figure 5. S4: the adaptive buffer grows when jitter starts at 30 s and returns
to 40 ms after it stops at 60 s. The dashed lines show the fixed buffers.*

**Changing conditions (Figure 5).** When 50 ms of jitter started, the buffer
reached its working level of 180 ms within 3 to 3.5 s in all three runs. It
then stayed between 180 and 220 ms, with 6 to 9 adjustments in 30 s. When the
jitter stopped, it was back at 40 ms within 3.5 to 4 s, and it averaged 79 ms
over the whole run. It had one interruption per run, in the first seconds of
jitter, before it had grown.

The fixed buffers had no interruptions at all in S4. The stream began on a
constant 50 ms delay, so their playout clocks started from a typical packet, and
netem's jitter never made a packet more than 50 ms later than that, which even
60 ms covers. This shows the adaptive buffer reacting correctly, but in this
scenario it was not needed, and it held more delay than the conditions called
for.

![S5 outage](docs/report/figures/s5_outage.png)

*Figure 6. S5: no packets arrive for 3 s, and playback resumes as soon as they
return.*

**Outage (Figure 6).** In every mode the outage caused one interruption, and
playback resumed as soon as the first packets after the outage reached their
play time: 40 ms later with the adaptive buffer, and 60, 100 and 200 ms later
with the fixed buffers. No mode needed a restart.

**Loss (S3).** Random loss caused about the same number of interruptions in
every mode, because a buffer cannot replace a packet that never arrives. Here
the adaptive buffer only added delay (113 to 132 ms, because the 30 ms jitter
was also present). Repairing loss needs redundancy, such as the parity packets
we did not build.

**The cost of adapting.** Each adjustment is a 20 ms gap or skip. The adaptive
buffer made about 49 adjustments in 2 minutes at 50 ms jitter and 103 at
100 ms jitter, which is one every 1 to 2.5 seconds. That is far fewer than the
interruptions of an undersized fixed buffer, but we did not test how audible
they are with listeners.

### 8.4 Objectives

| # | Objective | Result | Met? |
|---|---|---|---|
| O1 | Continuous streaming on a clean network: no interruptions, under 0.5% loss over 2 minutes | No loss in any S1 run. No interruptions with the adaptive, 100 ms and 200 ms buffers; fixed 60 ms had one in one of its three runs | Yes |
| O2 | Lost, duplicate and out-of-order packets counted correctly: within 1% of netem, and matching the sender log exactly | Accounting matched the sender log exactly in 120 of 120 runs. Loss was within 1 point of netem in 119 of 120; the exception was 1.12 points off, which is random variation | Yes, with one statistical exception |
| O3 | Fewer late packets than the fixed baseline at 50 ms jitter | 0.31% against 9.67% for fixed 60 ms. But fixed 100 and 200 ms had none | Partly: better than 60 ms, not better than 100 or 200 ms |
| O4 | Lower delay than the fixed baseline on a clean network | 40 ms buffering delay, against 60, 100 and 200 ms | Yes |
| O5 | Buffer settles within 5 s after jitter is added or removed | Grew to its working level in 3 to 3.5 s, and returned to 40 ms in 3.5 to 4 s | Yes |
| O6 | Playback resumes within 1 s after a 3 s outage | Resumed after 40 ms (adaptive) to 201 ms (fixed 200 ms) | Yes |

The adaptive buffer's real advantage is that it does not need to know the
network in advance. It is the fastest when the network is calm, it settles
within seconds when conditions change, and it avoids the collapse of a fixed
buffer that is too small. A fixed buffer chosen for the conditions can do as
well or better, but only if someone knows the conditions beforehand.

### 8.5 Limitations

- **One machine.** Sender and receiver shared a laptop and the loopback
  interface, not two hosts on a LAN as the proposal planned. This made delays
  exact, but leaves out real network cards and Wi-Fi. netem on loopback also
  delayed the feedback.
- **Artificial jitter.** netem spreads delays evenly. Real networks have
  bursts and longer tails, which may suit the formula's caution better.
- **Three runs per case.** This is enough to see the large differences, but not
  to estimate small ones precisely. The fixed buffers in particular depend on
  the first packet's delay.
- **PCM only.** The experiments used PCM so that output could be checked sample
  by sample. Opus works, but was not part of the measurements.
- **Change in base delay.** The policy reacts to delay variation, not to a
  change in the base delay. In the live demo the 50 ms delay stays after the
  jitter is removed, but the playout clock started without it. The buffer
  shrinks to 40 ms, packets arrive about 10 ms late, and only the late-rate
  correction adds a frame, which it removes again after 5 quiet seconds. S4
  did not show this because its base delay was there from the start.
- **No listening test.** We counted interruptions and adjustments, but did not
  measure how they sound to people.

### 8.6 Program output

Figures 7 and 8 are screenshots of the programs running, taken from the
recording of the live demo (`experiments/demo.sh`, described in
`docs/demo.md`). It ran with real netem on the Ubuntu laptop, with the sender and
receiver on the same machine over `lo`. The left pane prints the receiver's
status once a second; the right pane is the demo script.

![Receiver and demo script during the live demo](docs/report/figures/demo_output.png)

*Figure 7. The live demo at 67 s. From 0 to 20 s the network is clean and the
buffer stays at 40 ms. Jitter starts at 20 s and the buffer grows to 220 to
240 ms. The jitter stops at 45 s and the buffer returns to 40 to 60 ms. All
packets are dropped from 60 to 63 s, and the receiver carries on when they
return.*

![Receiver summary at the end of the demo](docs/report/figures/demo_summary.png)

*Figure 8. The receiver's summary when the demo ends: 3946 packets expected,
151 lost (3.83%), 15 buffer increases and 15 decreases, final buffer 40 ms.*

The running "lost" count in Figure 7 (174) is higher than the final count
(151) because some packets reordered by the jitter arrive after the count has
moved on. The summary counts them correctly; the 150 packets of the 3 s
outage make up almost all of the loss. The late packets after 45 s come from
the base delay change described in section 8.5.

## 9. Changes from the proposal

| Change | Proposal | What we built | Why |
|---|---|---|---|
| Faster shrink rule | The buffer shrinks by one 20 ms frame after every 5 quiet seconds | The buffer moves by up to one frame every 500 ms towards `delay variation + 4 x jitter`. It grows as soon as more delay is needed, and shrinks only when it is more than one frame plus 30 ms too large. The 5-second rule now applies only to an extra correction, added when more than 2% of packets are late | Going from 160 to 40 ms would have taken about 30 s, but objective O5 asks the buffer to settle within 5 s. In simulation the new rule took 3.5 s. The 30 ms margin prevents constant small changes, each of which can be heard |
| Packet types | 0 audio, 1 feedback, 2 parity | 1 audio, 2 parity (not built), 3 feedback | Audio was numbered 1 when the packet format was written; feedback then took 3, so no two kinds share a number |
| Timestamp | Sender capture time in ms | Count of audio samples, 320 per 20 ms frame, as in RTP | Samples are exact and do not depend on the sender's clock; the receiver converts them to ms |
| Delay variation average | Ramjee et al., reacting over about 10 s | The same moving average, but reacting over about 0.6 s, and averaged over each 500 ms interval | The slow version could not meet O5, and single readings were too noisy |
| Test set-up | Two hosts or VMs on a LAN | One laptop, over the loopback interface | Only one Linux machine was available for 4 hours of unattended runs. Delays could then be measured exactly, but real network hardware was left out (section 8.5) |
| Feasibility test | A separate test in week 1 | Answered from the full experiment's logs (`docs/feasibility.md`) | The test was not written up in week 1; the experiment logs answer the same question with more data |

The optional parts were not built: parity packets that rebuild lost audio,
switching the Opus bit rate from feedback, and up to three receivers.

## References

1. H. Schulzrinne, S. Casner, R. Frederick, V. Jacobson, "RTP: A Transport
   Protocol for Real-Time Applications", RFC 3550, 2003.
2. R. Ramjee, J. Kurose, D. Towsley, H. Schulzrinne, "Adaptive Playout
   Mechanisms for Packetized Audio Applications in Wide-Area Networks", IEEE
   INFOCOM, 1994.
3. J.-M. Valin, K. Vos, T. Terriberry, "Definition of the Opus Audio Codec",
   RFC 6716, 2012.
4. ITU-T Recommendation G.114, "One-way transmission time", 2003.
5. Linux manual page `tc-netem(8)`.
