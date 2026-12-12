"""Feedback packet sent by the receiver to the sender every 500 ms.

Layout (network byte order, struct format !BIHHHH, 13 bytes):
    version/type   1 byte   high 4 bits version, low 4 bits packet type
    highest seq    4 bytes  highest sequence number received so far
    loss           2 bytes  loss in the last interval, per mille (0 to 1000)
    late           2 bytes  late packets in the last interval, per mille
    jitter         2 bytes  current interarrival jitter estimate, ms
    buffer         2 bytes  current jitter buffer target, ms

Rates are passed in and returned as fractions (0.05 means 5%). On the wire
they are rounded to whole per mille, so a round trip is accurate to 0.0005.
Jitter and buffer values above 65535 ms are sent as 65535.
"""

import struct
from typing import NamedTuple

from common.packet import VERSION

# Audio uses type 1 and parity type 2 (common/packet.py), so feedback takes 3.
TYPE_FEEDBACK = 3

FORMAT = struct.Struct("!BIHHHH")
SIZE = FORMAT.size  # 13

U16_MAX = 0xFFFF
U32_MAX = 0xFFFFFFFF


class Feedback(NamedTuple):
    highest_seq: int
    loss_rate: float
    late_rate: float
    jitter_ms: float
    buffer_ms: float


def _permille(name, rate):
    if not 0.0 <= rate <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1, got {rate}")
    return round(rate * 1000)


def _ms(name, value):
    if value < 0:
        raise ValueError(f"{name} must not be negative, got {value}")
    return min(round(value), U16_MAX)


def pack(highest_seq, loss_rate, late_rate, jitter_ms, buffer_ms):
    """Build a feedback packet. Raises ValueError for out-of-range values."""
    if not 0 <= highest_seq <= U32_MAX:
        raise ValueError(f"highest_seq out of range: {highest_seq}")
    return FORMAT.pack(
        (VERSION << 4) | TYPE_FEEDBACK,
        highest_seq,
        _permille("loss_rate", loss_rate),
        _permille("late_rate", late_rate),
        _ms("jitter_ms", jitter_ms),
        _ms("buffer_ms", buffer_ms),
    )


def unpack(data):
    """Parse a feedback packet into a Feedback.

    Raises ValueError for a wrong size, version or type, or a rate above 1000.
    """
    if len(data) != SIZE:
        raise ValueError(f"feedback must be {SIZE} bytes, got {len(data)}")
    vt, seq, loss, late, jitter, buffer = FORMAT.unpack(data)
    if vt >> 4 != VERSION:
        raise ValueError(f"unsupported version {vt >> 4}")
    if vt & 0x0F != TYPE_FEEDBACK:
        raise ValueError(f"not a feedback packet (type {vt & 0x0F})")
    if loss > 1000 or late > 1000:
        raise ValueError(f"rate above 1000 per mille (loss {loss}, late {late})")
    return Feedback(seq, loss / 1000, late / 1000, float(jitter), float(buffer))
