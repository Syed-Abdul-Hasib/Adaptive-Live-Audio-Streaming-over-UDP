import pytest

from common import packet
from control import feedback


def test_size_is_13_bytes():
    assert feedback.SIZE == 13
    assert len(feedback.pack(1, 0.0, 0.0, 0, 40)) == 13


def test_round_trip():
    fb = feedback.unpack(feedback.pack(123456, 0.05, 0.012, 17.4, 120))
    assert fb.highest_seq == 123456
    assert fb.loss_rate == pytest.approx(0.05)
    assert fb.late_rate == pytest.approx(0.012)
    assert fb.jitter_ms == 17
    assert fb.buffer_ms == 120


def test_limits_round_trip():
    fb = feedback.unpack(feedback.pack(2**32 - 1, 1.0, 1.0, 0, 0))
    assert fb == (2**32 - 1, 1.0, 1.0, 0.0, 0.0)


def test_rates_round_to_whole_per_mille():
    fb = feedback.unpack(feedback.pack(0, 0.0004, 0.0006, 0, 0))
    assert fb.loss_rate == 0.0
    assert fb.late_rate == pytest.approx(0.001)


def test_large_jitter_saturates():
    assert feedback.unpack(feedback.pack(0, 0, 0, 100_000, 70_000)).jitter_ms == 65535


@pytest.mark.parametrize("args", [
    (-1, 0, 0, 0, 0),
    (2**32, 0, 0, 0, 0),
    (0, 1.5, 0, 0, 0),
    (0, 0, -0.1, 0, 0),
    (0, 0, 0, -1, 0),
    (0, 0, 0, 0, -20),
])
def test_pack_rejects_out_of_range(args):
    with pytest.raises(ValueError):
        feedback.pack(*args)


def test_rejects_wrong_size():
    data = feedback.pack(1, 0, 0, 0, 40)
    with pytest.raises(ValueError):
        feedback.unpack(data[:-1])
    with pytest.raises(ValueError):
        feedback.unpack(data + b"\0")


def test_rejects_wrong_version():
    data = bytearray(feedback.pack(1, 0, 0, 0, 40))
    data[0] = (2 << 4) | feedback.TYPE_FEEDBACK
    with pytest.raises(ValueError):
        feedback.unpack(bytes(data))


def test_rejects_audio_packet_type():
    data = bytearray(feedback.pack(1, 0, 0, 0, 40))
    data[0] = (packet.VERSION << 4) | packet.TYPE_AUDIO
    with pytest.raises(ValueError):
        feedback.unpack(bytes(data))


def test_type_differs_from_audio_and_parity():
    assert feedback.TYPE_FEEDBACK not in (packet.TYPE_AUDIO, packet.TYPE_PARITY)


def test_rejects_rate_above_1000_per_mille():
    data = feedback.FORMAT.pack((packet.VERSION << 4) | feedback.TYPE_FEEDBACK, 1, 1001, 0, 0, 40)
    with pytest.raises(ValueError):
        feedback.unpack(data)
