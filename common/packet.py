"""Audio packet: a 12-byte header followed by the encoded frame.

Header (network byte order, struct format !BBIIH):
    version/type  1 byte   high 4 bits version, low 4 bits packet type
    codec         1 byte
    sequence      4 bytes  increases by one per packet
    timestamp     4 bytes  sender timestamp of the frame
    length        2 bytes  payload length in bytes
"""

import struct

VERSION = 1

TYPE_AUDIO = 1
TYPE_PARITY = 2   # optional XOR error correction

CODEC_PCM = 0
CODEC_OPUS = 1

HEADER = struct.Struct("!BBIIH")
HEADER_SIZE = HEADER.size  # 12


def pack(seq, timestamp, payload, codec=CODEC_PCM, ptype=TYPE_AUDIO):
    """Build a packet from header fields and payload bytes."""
    return HEADER.pack((VERSION << 4) | ptype, codec, seq, timestamp, len(payload)) + payload


def unpack(data):
    """Split a packet into (ptype, codec, seq, timestamp, payload).

    Raises ValueError for short packets, wrong versions and wrong payload lengths.
    """
    if len(data) < HEADER_SIZE:
        raise ValueError(f"packet too short: {len(data)} bytes")
    vt, codec, seq, timestamp, length = HEADER.unpack_from(data)
    if vt >> 4 != VERSION:
        raise ValueError(f"unsupported version {vt >> 4}")
    payload = data[HEADER_SIZE:]
    if len(payload) != length:
        raise ValueError(f"payload length {len(payload)}, header says {length}")
    return vt & 0x0F, codec, seq, timestamp, payload
