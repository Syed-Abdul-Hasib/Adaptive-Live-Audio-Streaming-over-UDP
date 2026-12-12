import socket
import sys
import time
import types
import wave

import pytest

from common import config, packet
from experiments import make_audio
from sender.audio_source import MicSource, WavSource
from sender.sender import Sender


def write_wav(path, n_samples, rate=config.SAMPLE_RATE, channels=1):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * n_samples * channels)


def test_wav_split_into_padded_frames(tmp_path):
    path = tmp_path / "a.wav"
    write_wav(path, config.SAMPLES_PER_FRAME * 2 + 10)
    frames = list(WavSource(str(path)).frames())
    assert len(frames) == 3
    assert all(len(f) == config.FRAME_BYTES for f in frames)
    assert frames[2].endswith(b"\x00" * (config.FRAME_BYTES - 20))


def test_wrong_format_rejected(tmp_path):
    path = tmp_path / "b.wav"
    write_wav(path, 100, rate=44100)
    with pytest.raises(ValueError, match="16000 Hz"):
        WavSource(str(path))


def test_sends_paced_packets():
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(1)
    tx = Sender("127.0.0.1", rx.getsockname()[1])
    frames = [bytes(config.FRAME_BYTES)] * 10
    start = time.monotonic()
    tx.run(frames)
    elapsed = time.monotonic() - start
    tx.close()
    got = [packet.unpack(rx.recv(2048)) for _ in frames]
    rx.close()
    assert [p[2] for p in got] == list(range(10))
    assert [p[3] for p in got] == [i * config.SAMPLES_PER_FRAME for i in range(10)]
    assert 0.17 < elapsed < 0.3  # 9 gaps of 20 ms


class FakeStream:
    def __init__(self, **kw):
        self.blocksize = kw["blocksize"]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def read(self, n):
        return b"\x02\x00" * n, False


def fake_sounddevice(check_error=None):
    def check_input_settings(**kw):
        if check_error:
            raise check_error

    return types.SimpleNamespace(check_input_settings=check_input_settings, RawInputStream=FakeStream)


def test_mic_missing_portaudio_gives_clear_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", None)  # makes the import fail
    with pytest.raises(RuntimeError, match="libportaudio2"):
        MicSource()


def test_mic_without_input_device_gives_clear_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sounddevice(ValueError("No input device")))
    with pytest.raises(RuntimeError, match="No usable microphone"):
        MicSource()


def test_mic_yields_20ms_frames(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sounddevice())
    frames = MicSource().frames()
    assert [len(next(frames)) for _ in range(3)] == [config.FRAME_BYTES] * 3


def test_test_audio_is_deterministic():
    a, b = make_audio.make(seconds=2), make_audio.make(seconds=2)
    assert a == b and len(a) == 2 * config.SAMPLE_RATE * config.SAMPLE_WIDTH
