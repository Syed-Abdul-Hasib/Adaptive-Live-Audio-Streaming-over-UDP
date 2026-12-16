# Adaptive Live Audio Streaming over UDP

EE 347 Computer Networks, Fall 2026 (BSDS 3A), NUST SEECS

Arqam Waheed, Muhammad Abdullah, Syed Abdul Hasib

> **Draft.** Sections 6 and 8 are still to be written. Search for `TODO`.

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

> **TODO (Abdullah, turn 19).** Write this section here. Suggested contents:
> telling lost, late, repeated and reordered packets apart; the playout clock
> and each packet's deadline; growing with a silent frame and shrinking by
> skipping one; interruptions and adjustments counted separately; the adaptive
> policy (`control/policy.py`).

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
