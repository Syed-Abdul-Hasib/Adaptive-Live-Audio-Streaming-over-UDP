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


class MicSource:
    """Reads the default microphone in 20 ms blocks of 16 kHz mono 16-bit PCM.

    Raises RuntimeError with a readable message when PortAudio or an input device is missing.
    """

    def __init__(self):
        try:
            import sounddevice as sd
        except (ImportError, OSError) as e:  # OSError: sounddevice installed but PortAudio is not
            raise RuntimeError(
                f"Microphone input needs sounddevice and PortAudio ({e}). "
                "Run 'pip install sounddevice' and, on Ubuntu, 'sudo apt install libportaudio2'.") from e
        try:
            sd.check_input_settings(channels=config.CHANNELS, dtype="int16",
                                    samplerate=config.SAMPLE_RATE)
        except Exception as e:  # PortAudioError or ValueError: no device, or it can't do 16 kHz mono
            raise RuntimeError(f"No usable microphone ({e}). Plug one in or set it as the default input.") from e
        self.sd = sd

    def frames(self):
        with self.sd.RawInputStream(samplerate=config.SAMPLE_RATE, channels=config.CHANNELS, dtype="int16",
                                    blocksize=config.SAMPLES_PER_FRAME) as stream:
            while True:
                data, overflowed = stream.read(config.SAMPLES_PER_FRAME)
                if overflowed:
                    print("warning: microphone overflow, some input audio was dropped")
                yield bytes(data)
