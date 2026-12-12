"""Audio sources that yield one 20 ms frame of PCM at a time."""

import wave

from common import config


class WavSource:
    """Reads a 16 kHz mono 16-bit WAV file in 20 ms frames.

    The last partial frame is padded with silence so every frame is FRAME_BYTES long.
    """

    def __init__(self, path):
        self.path = path
        with wave.open(path, "rb") as w:
            fmt = (w.getframerate(), w.getnchannels(), w.getsampwidth())
        want = (config.SAMPLE_RATE, config.CHANNELS, config.SAMPLE_WIDTH)
        if fmt != want:
            raise ValueError(
                f"{path}: need {want[0]} Hz, {want[1]} channel, {8 * want[2]}-bit audio; "
                f"got {fmt[0]} Hz, {fmt[1]} channel(s), {8 * fmt[2]}-bit")

    def frames(self):
        with wave.open(self.path, "rb") as w:
            while True:
                data = w.readframes(config.SAMPLES_PER_FRAME)
                if not data:
                    return
                yield data.ljust(config.FRAME_BYTES, b"\x00")
