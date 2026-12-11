import pytest

from common import packet
from common.config import FRAME_BYTES


def test_round_trip():
    payload = bytes(range(256)) * 2
    data = packet.pack(42, 2**32 - 1, payload, codec=packet.CODEC_OPUS)
    assert packet.unpack(data) == (packet.TYPE_AUDIO, packet.CODEC_OPUS, 42, 2**32 - 1, payload)


def test_pcm_frame_size():
    assert packet.HEADER_SIZE == 12
    assert len(packet.pack(0, 0, bytes(FRAME_BYTES))) == 652


def test_short_packet():
    with pytest.raises(ValueError, match="short"):
        packet.unpack(bytes(11))


def test_wrong_version():
    data = bytearray(packet.pack(1, 1, b"abc"))
    data[0] = (2 << 4) | packet.TYPE_AUDIO
    with pytest.raises(ValueError, match="version"):
        packet.unpack(bytes(data))


@pytest.mark.parametrize("data", [
    packet.pack(1, 1, b"abcd")[:-1],   # payload cut short
    packet.pack(1, 1, b"abcd") + b"x",  # extra bytes
])
def test_wrong_length(data):
    with pytest.raises(ValueError, match="length"):
        packet.unpack(data)
