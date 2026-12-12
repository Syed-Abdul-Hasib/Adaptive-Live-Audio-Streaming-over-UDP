"""Fixed-delay jitter buffer.

The first packet that arrives sets the playout clock: it plays `delay_ms`
after it arrived, and every later sequence number plays 20 ms after the one
before it. A packet's deadline is its play time. One arriving after its
deadline is late: it is counted and dropped.

When a frame's turn comes and its packet is not there, silence plays in its
place. A run of one or more silent frames is one interruption. Silence at the
very end of a stream is not counted, because nothing shows whether the stream
ended or the packets were lost; it is counted once a later packet plays.
"""

import threading

from common import config

BUFFERED = "buffered"
LATE = "late"
DUPLICATE = "duplicate"


class JitterBuffer:
    def __init__(self, delay_ms, frame_ms=config.FRAME_MS):
        if delay_ms < 0:
            raise ValueError(f"delay must not be negative, got {delay_ms}")
        self.delay_ms = delay_ms
        self.frame_ms = frame_ms
        self.frames = {}          # seq -> payload, waiting to play
        self.base_seq = None
        self.start_ms = None      # play time of base_seq
        self.next_seq = None      # next sequence number to play
        self._lock = threading.Lock()

        self.buffered = 0
        self.played = 0
        self.late = 0
        self.duplicates = 0
        self.missing = 0          # silent frames inside the stream
        self.interruptions = 0    # runs of silent frames
        self._pending_silence = 0

    def play_time(self, seq):
        """Scheduled play time (deadline) of a sequence number, in ms."""
        return self.start_ms + (seq - self.base_seq) * self.frame_ms

    def push(self, seq, payload, arrival_ms):
        """Add an arriving packet; return buffered, late or duplicate."""
        with self._lock:
            if self.start_ms is None:
                self.base_seq = self.next_seq = seq
                self.start_ms = arrival_ms + self.delay_ms
            if seq < self.next_seq or arrival_ms > self.play_time(seq):
                self.late += 1
                return LATE
            if seq in self.frames:
                self.duplicates += 1
                return DUPLICATE
            self.frames[seq] = payload
            self.buffered += 1
            return BUFFERED

    def due(self, now_ms):
        """Return the frames whose play time has come, oldest first.

        Each item is (seq, payload), with payload None for a missing frame.
        """
        out = []
        with self._lock:
            if self.start_ms is None:
                return out
            while self.play_time(self.next_seq) <= now_ms:
                seq = self.next_seq
                payload = self.frames.pop(seq, None)
                if payload is None:
                    self._pending_silence += 1
                else:
                    self._commit_silence()
                    self.played += 1
                out.append((seq, payload))
                self.next_seq += 1
        return out

    def next_play_time(self):
        """Play time of the next frame, or None before the first packet."""
        with self._lock:
            return None if self.start_ms is None else self.play_time(self.next_seq)

    @property
    def depth(self):
        """Packets waiting to play."""
        return len(self.frames)

    def _commit_silence(self):
        if self._pending_silence:
            self.missing += self._pending_silence
            self.interruptions += 1
            self._pending_silence = 0
