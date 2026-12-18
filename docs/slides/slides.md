---
marp: true
paginate: true
title: Adaptive Live Audio Streaming over UDP
---

# Adaptive Live Audio Streaming over UDP

EE 347 Computer Networks, Fall 2026 (BSDS 3A), NUST SEECS

Arqam Waheed · Muhammad Abdullah · Syed Abdul Hasib

https://github.com/Syed-Abdul-Hasib/Adaptive-Live-Audio-Streaming-over-UDP

<!-- Presenter: Hasib (slides 1-3), Arqam (4-6), Abdullah (7-10), all (11-16) -->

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

- Every 500 ms: target = **delay variation + 4 × jitter**, between 40 and 400 ms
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

## Results: late packets as jitter grows

![h:440](../report/figures/late_vs_jitter.png)

Each fixed buffer works until jitter outgrows it, then fails fast. Adaptive stays **under 0.5%** at every level.

---

## Results: the price is delay

![h:440](../report/figures/delay_vs_jitter.png)

Adaptive is **fastest on a calm network** (40 ms) but cautious under jitter: 104 ms at 30 ms jitter, where fixed 60 ms needed 47 ms.

---

<style scoped>table{font-size:21px}p{font-size:24px}</style>

## Results: 50 and 100 ms jitter (average of 3 runs)

| Jitter | Buffer | Late packets | Interruptions | Buffer setting |
|---|---|---|---|---|
| 50 ms | adaptive | 0.31% | 10 | 190 ms (varies) |
| 50 ms | fixed 60 | 9.67% | 418 | 60 ms |
| 50 ms | fixed 100 | 0% | 0 | 100 ms |
| 50 ms | fixed 200 | 0% | 0 | 200 ms |
| 100 ms | adaptive | **0.41%** | **18** | 306 ms (varies) |
| 100 ms | fixed 60 | 39.9% | 1430 | 60 ms |
| 100 ms | fixed 100 | 18.8% | 879 | 100 ms |
| 100 ms | fixed 200 | 0% | 0 | 200 ms |

Fixed 60 ms at 50 ms jitter: 0%, 0% and **29%** late in its three runs. A fixed buffer depends on the first packet's luck.

---

## Results: jitter on, then off (S4)

![h:430](../report/figures/s4_timeline.png)

Grows to 180 ms within **3 to 3.5 s**, back to 40 ms within **3.5 to 4 s** (goal: 5 s)

---

## Results: outage and loss

<style scoped>li{font-size:24px}</style>

![h:300](../report/figures/s5_outage.png)

- **S5**: playback resumes 40 ms (adaptive) to 200 ms (fixed 200) after packets return
- **S3**: loss causes the same interruptions in every mode; a buffer cannot replace lost data
- All 120 runs checked: sent = received + lost, no frame played twice, clean runs **sample-exact**

---

## Conclusions

- Adaptive needs **no advance knowledge** of the network: 40 ms when calm, under 0.5% late under jitter, settles within 4 s
- A fixed buffer **chosen for the conditions** can match or beat it, but too small collapses and too big is always slow
- Our formula is cautious: about 1.5 times the delay it needs; a smaller factor than 4 could cut it
- Limits: one machine over loopback, netem's even jitter, PCM only, no listening test

**Live demo** (docs/demo.md): clean stream → add jitter → buffer grows → remove it → outage → recovery

---

# Questions?

https://github.com/Syed-Abdul-Hasib/Adaptive-Live-Audio-Streaming-over-UDP
