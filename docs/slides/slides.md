---
marp: true
paginate: true
title: Adaptive Live Audio Streaming over UDP
---

# Adaptive Live Audio Streaming over UDP

EE 347 Computer Networks, Fall 2026 (BSDS 3A), NUST SEECS

Arqam Waheed · Muhammad Abdullah · Syed Abdul Hasib

<!-- Presenter: Hasib (slides 1-3), Arqam (4-6), Abdullah (7-10), all (11-13) -->

---

## The problem

- Live audio must arrive **on time**: a late packet is as useless as a lost one
- Retransmission is too slow, so the receiver **holds packets briefly** before playing
- That holding area is the **jitter buffer**
  - too small: packets miss their turn and the audio breaks up
  - too large: the conversation lags
- Our idea: **change the buffer size as the network changes**

---

## What we built

```
 WAV / mic ──► Sender ──UDP 5004──► Receiver ──► speaker / WAV
                  ▲                    │
                  └────UDP 5005────────┘
                   feedback every 500 ms
```

- Python 3, plain UDP sockets, 16 kHz mono speech, 20 ms frames (50 packets/s)
- PCM, or Opus with automatic fallback to PCM
- Linux `tc/netem` adds delay, jitter, loss and outages on purpose

---

## Packet formats

**Audio** (12-byte header + 640-byte PCM frame = 652 bytes)

| version/type | codec | sequence | timestamp | length |
|---|---|---|---|---|
| 1 B | 1 B | 4 B | 4 B | 2 B |

**Feedback** (13 bytes, type 3): highest sequence, loss, late rate, jitter, buffer size

---

## Sender

- Paces packets on a monotonic clock: 6000 packets in 120.05 s, 2 ms drift
- Reads a WAV file or the microphone
- Listens for feedback; if none arrives for 2 s it warns and keeps sending

---

## Checking the packets in Wireshark

- Captured the real traffic for S1 to S5
- Every captured sequence number matches the sender or receiver log
- Header fields decode to the values we designed

---

## Receiver: lost, late, repeated, reordered

- Loss counted the RFC 3550 way: expected (first to highest) minus received
- Every packet logged as **ok, reordered, late, duplicate, stale** or **malformed**
- Jitter estimated as in RFC 3550, averaged every 500 ms

---

## The jitter buffer

- First packet starts the **playout clock**; each later frame plays 20 ms after the last
- A packet arriving after its play time is **late**: counted and dropped
- A missing frame plays as silence; a run of silence is one **interruption**
- Size changes **one frame at a time**: grow = one extra silent frame, shrink = skip one frame

---

## The adaptive policy

- Every 500 ms: target = **delay variation + 4 × jitter**, between 40 and 200+ ms
- Grows as soon as more delay is needed
- Shrinks only when more than one frame plus 30 ms too large (avoids audible flapping)
- Extra correction if more than 2% of packets are late
- Settles within about 4 s after jitter starts or stops

---

## Experiments

- 10 conditions × 4 buffer modes × 3 repeats = **120 runs of 120 s** (about 4 hours)
- Modes: **adaptive**, fixed **60**, **100**, **200** ms

| Scenario | Network |
|---|---|
| S1 | Clean |
| S2 | 50 ms delay, jitter 10 / 30 / 50 / 100 ms |
| S3 | 30 ms jitter with 1 / 5 / 10% loss |
| S4 | 50 ms jitter added at 30 s, removed at 60 s |
| S5 | Every packet dropped for 3 s at 60 s |

---

## Results: jitter (average of 3 runs)

| Jitter | Mode | Late packets | Interruptions | Avg buffer |
|---|---|---|---|---|
| 50 ms | adaptive | 0.31% | 10 | 190 ms |
| 50 ms | fixed 60 | 9.67% | 418 | 60 ms |
| 100 ms | adaptive | **0.41%** | **18** | 306 ms |
| 100 ms | fixed 60 | 39.9% | 1430 | 60 ms |
| 100 ms | fixed 100 | 18.8% | 879 | 100 ms |
| 100 ms | fixed 200 | 0% | 0 | 200 ms |

Adaptive stays near **40 ms on a clean network** (S1) and only pays for delay when it needs it.

---

## Results: changes and outages

- **S4** (jitter on, then off): adaptive averaged **79 ms** of buffer with 1 interruption;
  fixed 200 avoids interruptions but always adds 200 ms
- **S5** (3 s outage): every mode recovers; playback resumes within 1 s of packets returning
- **S3** (random loss): loss shows up as interruptions in every mode; a buffer cannot replace lost data
- All 120 runs checked automatically: sent = received + lost, no frame played twice,
  clean runs are **sample-exact**

---

## Conclusions

- An adaptive buffer gives **low delay when the network is calm** and
  **few late packets when it is not**
- Fixed buffers force a choice: small and broken (60 ms) or always slow (200 ms)
- Limits: tested on one machine over loopback with netem; parity packets and
  Opus bit-rate switching were not built
- Next: forward error correction for loss, tests on real Wi-Fi

**Live demo** (docs/demo.md): clean stream → add jitter → buffer grows → remove it → outage → recovery

---

# Questions?

github.com/Syed-Abdul-Hasib/CN-Project
