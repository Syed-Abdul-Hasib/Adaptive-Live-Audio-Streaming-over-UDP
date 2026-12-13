"""Playout: takes frames from the jitter buffer every 20 ms and plays them.

Frames go to the speaker or to a WAV file. Missing frames play as silence.
"""

import threading
import time
import wave

from common import codec, config

SILENCE = bytes(config.FRAME_BYTES)


def now_ms():
    return time.monotonic_ns() / 1e6


def decoder_for(codec_id):
    """Codec instance for a header codec id."""
    for cls in codec.CODECS.values():
        if cls.id == codec_id:
            return cls()
    raise ValueError(f"unknown codec id {codec_id}")


class WavSink:
    def __init__(self, path):
        self.path = path
        self._w = wave.open(path, "wb")
        self._w.setnchannels(config.CHANNELS)
        self._w.setsampwidth(config.SAMPLE_WIDTH)
        self._w.setframerate(config.SAMPLE_RATE)

    def write(self, pcm):
        self._w.writeframes(pcm)

    def close(self):
        self._w.close()


class NullSink:
    """Plays nothing; used when only statistics are wanted."""

    def write(self, pcm):
        pass

    def close(self):
        pass


class SpeakerSink:
    def __init__(self):
        try:
            import sounddevice as sd
        except (ImportError, OSError) as e:
            raise RuntimeError(
                f"Speaker output needs sounddevice and PortAudio ({e}). "
                "Use --out file.wav instead, or install them.") from e
        self._stream = sd.RawOutputStream(samplerate=config.SAMPLE_RATE, channels=config.CHANNELS,
                                          dtype="int16", blocksize=config.SAMPLES_PER_FRAME)
        self._stream.start()

    def write(self, pcm):
        self._stream.write(pcm)

    def close(self):
        self._stream.stop()
        self._stream.close()


class Playout:
    """Plays due frames from a JitterBuffer on its own thread."""

    def __init__(self, buffer, sink):
        self.buffer = buffer
        self.sink = sink
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._decoders = {}

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join()
        self.sink.close()

    def play(self, frames):
        for _seq, item in frames:
            if item is None:
                self.sink.write(SILENCE)
            else:
                codec_id, payload = item
                dec = self._decoders.get(codec_id) or self._decoders.setdefault(codec_id, decoder_for(codec_id))
                self.sink.write(dec.decode(payload))

    def _run(self):
        while not self._stop.is_set():
            target = self.buffer.next_play_time()
            if target is None:          # nothing has arrived yet
                time.sleep(0.005)
                continue
            wait = target - now_ms()
            if wait > 0:
                # Wake in small steps so stop() is never held up for long.
                time.sleep(min(wait, 50) / 1000)
                continue
            self.play(self.buffer.due(now_ms()))
