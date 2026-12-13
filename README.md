# Adaptive Live Audio Streaming over UDP

Semester project for EE 347 Computer Networks, Fall 2026 (BSDS 3A), NUST SEECS.

A sender streams live or recorded audio over a LAN using UDP. The receiver
detects lost and late packets, smooths out jitter with a playout buffer, and
adapts the buffer size to network conditions. We compare the adaptive buffer
with fixed buffers under delay, jitter and loss created with Linux `tc/netem`.

The project is in development. So far the repository holds the folder
structure and shared settings.

## Team

| Member | Main area |
|---|---|
| Arqam Waheed | Sender, codec and packet timing |
| Muhammad Abdullah | Receiver, jitter buffer and live statistics |
| Syed Abdul Hasib | Feedback, jitter estimation, adaptation policy and experiments |

## Setup

You need Python 3. Experiments also need Linux for `tc/netem`.

```bash
git clone https://github.com/Syed-Abdul-Hasib/CN-Project.git
cd CN-Project
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Ubuntu, audio input and output also need PortAudio:

```bash
sudo apt install libportaudio2
```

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
