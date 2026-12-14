"""Audio codecs behind one small interface.

A codec has an `id` (the header's codec field), `encode(pcm) -> bytes` and
`decode(payload) -> pcm`, where pcm is one frame of 16-bit little-endian samples.
"""

import sys

from common import config, packet


class PcmCodec:
    """Raw PCM: the payload is the frame itself."""

    id = packet.CODEC_PCM
    name = "pcm"

    def encode(self, pcm):
        return pcm

    def decode(self, payload):
        return payload


class OpusCodec:
    """Opus at 16 kHz mono, one 20 ms frame per packet (opuslib + system libopus)."""

    id = packet.CODEC_OPUS
    name = "opus"

    def __init__(self):
        try:
            import opuslib
        except Exception as e:  # ImportError, or opuslib failing to find libopus
            raise RuntimeError(f"Opus is not available ({e}); install libopus and `pip install opuslib`") from None
        self._enc = opuslib.Encoder(config.SAMPLE_RATE, config.CHANNELS, opuslib.APPLICATION_VOIP)
        self._dec = opuslib.Decoder(config.SAMPLE_RATE, config.CHANNELS)

    def encode(self, pcm):
        return self._enc.encode(pcm, config.SAMPLES_PER_FRAME)

    def decode(self, payload):
        return self._dec.decode(payload, config.SAMPLES_PER_FRAME)


CODECS = {PcmCodec.name: PcmCodec, OpusCodec.name: OpusCodec}


def get_codec(name, fallback=True):
    """Return a codec instance by name, e.g. "pcm" or "opus".

    If Opus cannot be loaded and fallback is on, say so and use PCM instead.
    """
    try:
        cls = CODECS[name]
    except KeyError:
        raise ValueError(f"unknown codec {name!r}; choose from {', '.join(CODECS)}") from None
    try:
        return cls()
    except RuntimeError as e:
        if not fallback:
            raise
        print(f"warning: {e}; falling back to PCM", file=sys.stderr)
        return PcmCodec()
