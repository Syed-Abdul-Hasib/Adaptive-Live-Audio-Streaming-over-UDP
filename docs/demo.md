# Demo

About 5 minutes. Two Linux machines on the same network, set up as in the
[README](../README.md#install). The receiver machine needs a speaker; the
sender machine can use a microphone or the test WAV.

## Before the demo

On both machines:

```bash
cd Adaptive-Live-Audio-Streaming-over-UDP && source .venv/bin/activate
git pull
python3 -m experiments.make_audio      # once, makes experiments/test_audio.wav
```

Find the receiver's address with `hostname -I`, and the sender's network
interface with `ip -br addr` (for example `enp0s3` or `wlan0`). Allow the ports:
`sudo ufw allow 5004/udp` on the receiver and `sudo ufw allow 5005/udp` on the
sender.

## Run it

1. **Receiver machine:** start the receiver and leave this terminal on screen.

   ```bash
   python3 -m receiver.receiver --out speaker
   ```

   Every second it prints loss, late rate, jitter and the buffer size.

2. **Sender machine:** start the scripted demo, giving the receiver address,
   the interface, and optionally `mic` instead of the WAV:

   ```bash
   sudo -E env PATH="$PATH" experiments/demo.sh 192.168.1.20 enp0s3
   ```

3. Talk through what happens, pointing at the receiver's statistics:

   | Time | What the script does | What to show |
   |---|---|---|
   | 0–20 s | Clean stream | Clear audio, no loss, buffer at its minimum (about 40 ms) |
   | 20 s | Adds 50 ms delay with 50 ms jitter | Jitter rises; buffer grows towards 200 ms within a few seconds; audio stays clear after a brief glitch |
   | 45 s | Removes the jitter | Buffer shrinks back one frame at a time, so delay goes back down |
   | 60 s | Drops every packet for 3 s | Silence and loss jump to 100% for that interval |
   | 63 s | Restores the network | Audio returns within 1 s |
   | 80 s | Stops | Press Ctrl+C on the receiver to show the totals |

4. Optional, for comparison: repeat with a fixed buffer,
   `python3 -m receiver.receiver --out speaker --mode fixed --buffer 60`.
   During the jitter phase the audio breaks up, because 60 ms cannot absorb it.

If the script is stopped early it clears the netem rules itself. If it is
killed, clear them by hand: `sudo netem/netem.sh clear enp0s3`.

## On one machine

Without a second machine, use the loopback interface, which netem also shapes:

```bash
python3 -m receiver.receiver --out speaker          # terminal 1
sudo -E env PATH="$PATH" experiments/demo.sh 127.0.0.1 lo   # terminal 2
```

## If something goes wrong

| Problem | Fix |
|---|---|
| No audio, no statistics | Wrong address or firewall; check `hostname -I` and the `ufw` rules |
| Statistics but no sound | Check the speaker; or use `--out logs/demo.wav` and play the file |
| `netem.sh: ... Operation not permitted` | Run the demo with `sudo` |
| Opus warning on the sender | `libopus0` is missing; the demo uses PCM anyway |

## Rehearsal

Simulated on one Mac in two terminals (receiver and sender), because no second
machine was available. A relay script played the `demo.sh` timeline in place of
netem, which only runs on Linux. Results: 6000 packets sent; the buffer grew
from 40 to 260 ms after the jitter started and went back to 40 ms after it
stopped; audio resumed 39 ms after the 3 s outage; all applicable checks in
`tests/check_run.py` passed. On 18 Dec it was run again with real netem on
the Ubuntu laptop (see the recordings below). It has still **not** been run on
two separate machines.

## Backup recording

If the live demo fails, play [docs/media/demo-voice.mp4](media/demo-voice.mp4)
(1 min 28 s): the full `demo.sh` timeline with real tc/netem on the Ubuntu
laptop, streaming a recording of Hasib's voice narrating the demo. It was made
on 18 Dec 2026 the same way as the recording described below, and the sound is
what the receiver played. The receiver's summary shows 151 packets lost: the
3 s outage plus one. The short pauses at about 20 s and 45 s are in the
narration itself; the silence at 60 to 63 s is the outage.

An earlier recording made on one Mac with a relay script is also available: [docs/media/demo-backup.mp4](media/demo-backup.mp4)
(2 min 15 s). It shows the receiver and sender windows during the full demo
timeline: clean stream, jitter at 20 s, jitter removed at 45 s, a 3 s outage at
60 s and recovery. It was recorded on one Mac with the relay script, as
described under Rehearsal.

## Recording with real netem

[docs/media/demo-netem.mp4](media/demo-netem.mp4) (1 min 29 s) is a screen
recording of the full `demo.sh` timeline with **real tc/netem**, made on 18 Dec
2026 on the Ubuntu laptop. Receiver and sender ran on the same machine over
`lo`, so this is still not a two-machine run. The left pane is the receiver,
playing to the speaker; the right pane is `demo.sh`. The sound is what the
speaker played, recorded from the system output, and the 3 s silence is the
outage.

What it shows:

- Clean stream: buffer at its 40 ms minimum, no interruptions.
- Jitter on at 20 s: the buffer grows to 220 to 240 ms within about 4 s.
- Jitter off at 45 s: the buffer shrinks back to 40 ms within about 4 s.
- Outage at 60 s: the receiver's summary shows exactly 150 packets lost (3 s),
  and playback resumes as soon as packets return.

Two things in it need explaining if anyone asks:

- **Late packets after 45 s.** `demo.sh` keeps the 50 ms base delay when it
  removes the jitter, but the playout clock started on a clean network with no
  delay. The buffer shrinks to 40 ms, every packet is then about 10 ms late,
  and the late-rate correction adds a frame (60 ms). After 5 quiet seconds it
  removes that frame and the same happens again. The policy reacts to delay
  variation, not to a change in base delay, which only the late-rate correction
  catches. The S4 experiment did not show this because its 50 ms base delay was
  there from the start.
- **The running "lost" count.** During jitter the live count rises by a few
  packets that arrive out of order later (12 in this run). The final summary,
  which counts them correctly, shows 150 lost: only the outage.
