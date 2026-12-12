"""Make the 2-minute test WAV that every experiment streams.

Speech-like and deterministic: voiced syllables (a gliding pitch with harmonics) at about
4 per second, in phrases separated by short pauses, so lost or late packets are audible
and the file is the same on every machine.

    python3 -m experiments.make_audio            # writes experiments/test_audio.wav
"""

import argparse
import wave

import numpy as np

from common import config

DEFAULT_PATH = "experiments/test_audio.wav"


def make(seconds=120, seed=347):
    rng = np.random.default_rng(seed)
    rate = config.SAMPLE_RATE
    out = np.zeros(seconds * rate)
    pos = 0
    while pos < len(out):
        # One phrase of 4-12 syllables, then a 0.2-0.6 s pause
        for _ in range(rng.integers(4, 13)):
            n = int(rate * rng.uniform(0.15, 0.3))
            t = np.arange(n) / rate
            f0 = np.linspace(rng.uniform(110, 220), rng.uniform(110, 220), n)
            phase = 2 * np.pi * np.cumsum(f0) / rate
            voice = sum(np.sin(k * phase) / k for k in range(1, 8))
            env = np.sin(np.pi * t / t[-1]) ** 2
            seg = voice * env * rng.uniform(0.4, 1.0)
            out[pos:pos + n] = seg[:len(out) - pos]
            pos += n
            if pos >= len(out):
                break
        pos += int(rate * rng.uniform(0.2, 0.6))
    out += rng.normal(0, 0.003, len(out))  # faint noise floor, like a real recording
    out *= 0.5 / np.abs(out).max()          # peak at half scale, so no clipping
    return (out * 32767).astype("<i2").tobytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", default=DEFAULT_PATH)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args()
    with wave.open(args.path, "wb") as w:
        w.setnchannels(config.CHANNELS)
        w.setsampwidth(config.SAMPLE_WIDTH)
        w.setframerate(config.SAMPLE_RATE)
        w.writeframes(make(args.seconds))
    print(f"Wrote {args.seconds} s of test audio to {args.path}")


if __name__ == "__main__":
    main()
