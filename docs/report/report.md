# Adaptive Live Audio Streaming over UDP

EE 347 Computer Networks, Fall 2026 (BSDS 3A), NUST SEECS

Arqam Waheed, Muhammad Abdullah, Syed Abdul Hasib

> **Draft.** Section 8 is still to be written. Search for `TODO`.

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
2. **Not chasing noise.** The jitter estimate moves around even on a steady
   network, and every change of size is audible. So the target grows as soon as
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
The details are in [docs/wireshark.md](../wireshark.md).

![Audio packets in Wireshark](../captures/header.png)

*Figure 1. Audio packets leave 20 ms apart, and the header holds the expected
fields.*

![Feedback reports in Wireshark](../captures/feedback.png)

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

> **TODO (Hasib, turn 21).** Write this section here. Suggested contents: the
> test set-up (`docs/environment.md`), scenarios S1 to S5, the graphs and
> results table, whether objectives O1 to O6 were met, and limitations.
> Results are in `results/`.

## 9. Changes from the proposal

| Change | Proposal | What we built | Why |
|---|---|---|---|
| Faster shrink rule | The buffer shrinks by one 20 ms frame after every 5 quiet seconds | The buffer moves by up to one frame every 500 ms towards `delay variation + 4 x jitter`. It grows as soon as more delay is needed, and shrinks only when it is more than one frame plus 30 ms too large. The 5-second rule now applies only to an extra correction, added when more than 2% of packets are late | Going from 160 to 40 ms would have taken about 30 s, but objective O5 asks the buffer to settle within 5 s. In simulation the new rule took 3.5 s. The 30 ms margin prevents constant small changes, each of which can be heard |
| Feedback packet type | Types 1 (audio) and 2 (parity) | Feedback packets are type 3 | Feedback needed its own number, so that it cannot be mistaken for audio or parity |

The optional parts, parity packets that rebuild lost audio and switching the
Opus bit rate from feedback, were not built.

> **TODO (all).** Check this table against the proposal before submission.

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
