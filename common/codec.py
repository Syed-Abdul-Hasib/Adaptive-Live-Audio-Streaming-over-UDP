"""Audio codecs behind one small interface.

A codec has an `id` (the header's codec field), `encode(pcm) -> bytes` and
`decode(payload) -> pcm`, where pcm is one frame of 16-bit little-endian samples.
"""

from common import packet


class PcmCodec:
    """Raw PCM: the payload is the frame itself."""

    id = packet.CODEC_PCM
    name = "pcm"

    def encode(self, pcm):
        return pcm

    def decode(self, payload):
        return payload


CODECS = {PcmCodec.name: PcmCodec}


def get_codec(name):
    """Return a codec instance by name, e.g. "pcm"."""
    try:
        return CODECS[name]()
    except KeyError:
        raise ValueError(f"unknown codec {name!r}; choose from {', '.join(CODECS)}") from None
