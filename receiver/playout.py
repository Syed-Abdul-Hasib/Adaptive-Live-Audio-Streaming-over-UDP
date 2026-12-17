"""Playout: takes frames from the jitter buffer every 20 ms and plays them.

Frames go to the speaker or to a WAV file. Missing frames play as silence.
Every frame can also be logged to a playout CSV, one row per 20 ms slot:
    time_ms  receiver monotonic clock when the frame was played
    seq      sequence number, empty for a silence frame inserted to grow the buffer
    kind     played, missing (silence for a lost or late packet) or grow
The correctness checks (tests/check_run.py) use it to see that no packet
plays twice and how fast playback resumes after an outage.
"""

import csv
import os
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
        if os.path.dirname(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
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

    def __init__(self, buffer, sink, log_path=None):
        self.buffer = buffer
        self.sink = sink
        self._log_file = self._log = None
        if log_path:
            if os.path.dirname(log_path):
                os.makedirs(os.path.dirname(log_path), exist_ok=True)
            self._log_file = open(log_path, "w", newline="")
            self._log = csv.writer(self._log_file)
            self._log.writerow(("time_ms", "seq", "kind"))
        self._unflushed = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._decoders = {}
        self.decode_errors = 0

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join()
        self.sink.close()
        if self._log_file:
            self._log_file.close()

    def play(self, frames, t_ms=None):
        t = f"{now_ms() if t_ms is None else t_ms:.3f}"
        for seq, item in frames:
            if self._log:
                kind = "grow" if seq is None else ("missing" if item is None else "played")
                self._log.writerow((t, "" if seq is None else seq, kind))
            if item is None:
                self.sink.write(SILENCE)
            else:
                self.sink.write(self._decode(*item))

    def _decode(self, codec_id, payload):
        """Decode one frame; a frame that cannot be decoded plays as silence,
        so one bad packet (or a missing codec library) cannot stop playback."""
        try:
            dec = self._decoders.get(codec_id) or self._decoders.setdefault(codec_id, decoder_for(codec_id))
            pcm = dec.decode(payload)
        except Exception as exc:
            self.decode_errors += 1
            if self.decode_errors == 1:
                print(f"playout: cannot decode codec {codec_id} ({exc}); playing silence")
            return SILENCE
        return pcm if len(pcm) == len(SILENCE) else SILENCE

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
            t = now_ms()
            self.play(self.buffer.due(t), t)
            if self._log_file:
                self._unflushed += 1
                if self._unflushed >= 50:      # about once a second
                    self._log_file.flush()
                    self._unflushed = 0
