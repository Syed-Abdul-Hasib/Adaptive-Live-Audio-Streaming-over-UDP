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

The evaluation is section 8 of `docs/report/report.md`.
