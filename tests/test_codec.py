import math
import struct
import sys

import pytest

from common import codec, config, packet


def tone():
    n = config.SAMPLES_PER_FRAME
    return struct.pack(f"<{n}h", *(int(8000 * math.sin(2 * math.pi * 440 * i / config.SAMPLE_RATE)) for i in range(n)))


def test_pcm_round_trip():
    c = codec.get_codec("pcm")
    assert c.id == packet.CODEC_PCM
    assert c.decode(c.encode(tone())) == tone()


def test_opus_round_trip():
    pytest.importorskip("opuslib")
    c = codec.get_codec("opus", fallback=False)
    assert c.id == packet.CODEC_OPUS
    frames = [c.decode(c.encode(tone())) for _ in range(5)]  # let the decoder settle
    assert all(len(f) == config.FRAME_BYTES for f in frames)
    assert len(c.encode(tone())) < config.FRAME_BYTES // 4


def test_missing_opus_falls_back_to_pcm(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "opuslib", None)  # makes `import opuslib` fail
    c = codec.get_codec("opus")
    assert c.id == packet.CODEC_PCM
    assert "falling back to PCM" in capsys.readouterr().err
    with pytest.raises(RuntimeError, match="Opus is not available"):
        codec.get_codec("opus", fallback=False)


def test_unknown_codec():
    with pytest.raises(ValueError, match="unknown codec"):
        codec.get_codec("mp3")
