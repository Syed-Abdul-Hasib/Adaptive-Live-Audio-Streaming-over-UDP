import socket
import time
import wave

import pytest

from common import config, packet
from sender.audio_source import WavSource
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
