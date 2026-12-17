import wave

import pytest

from receiver.jitter_buffer import BUFFERED, DUPLICATE, LATE, JitterBuffer
from receiver.playout import SILENCE, Playout, WavSink


def test_plays_in_order_after_initial_fill():
    jb = JitterBuffer(60)
    assert jb.push(0, b"a", 1000) == BUFFERED
    assert jb.push(1, b"b", 1020) == BUFFERED
    assert jb.due(1059) == []                     # still filling
    assert jb.due(1060) == [(0, b"a")]
    assert jb.due(1080) == [(1, b"b")]


def test_reordered_packets_play_in_sequence_order():
    jb = JitterBuffer(100)
    for seq, t in [(0, 0), (2, 40), (1, 45), (3, 60)]:
        jb.push(seq, seq, t)
    assert [s for s, _ in jb.due(160)] == [0, 1, 2, 3]
    assert jb.played == 4 and jb.interruptions == 0


def test_late_packet_is_dropped_and_counted():
    jb = JitterBuffer(60)
    jb.push(0, b"a", 0)                            # seq 1 is due at 80
    assert jb.push(1, b"b", 81) == LATE
    assert jb.late == 1
    assert jb.due(80) == [(0, b"a"), (1, None)]


def test_packet_after_its_frame_played_is_late():
    jb = JitterBuffer(60)
    jb.push(0, b"a", 0)
    jb.due(80)                                     # plays 0, then silence for 1
    assert jb.push(1, b"b", 70) == LATE           # its slot is gone


def test_duplicate_is_counted():
    jb = JitterBuffer(60)
    jb.push(0, b"a", 0)
    assert jb.push(0, b"a", 5) == DUPLICATE
    assert jb.duplicates == 1


def test_missing_frames_play_silence_and_count_one_interruption_per_run():
    jb = JitterBuffer(40)
    for seq in [0, 1, 4, 5, 7]:
        jb.push(seq, seq, seq * 20)
    frames = jb.due(40 + 7 * 20)
    assert [p for _, p in frames] == [0, 1, None, None, 4, 5, None, 7]
    assert jb.missing == 3
    assert jb.interruptions == 2


def test_silence_at_the_end_is_not_counted():
    jb = JitterBuffer(40)
    jb.push(0, 0, 0)
    jb.due(1000)
    assert jb.played == 1
    assert (jb.missing, jb.interruptions) == (0, 0)


def test_rejects_negative_delay():
    with pytest.raises(ValueError):
        JitterBuffer(-1)


@pytest.mark.parametrize("delay", [60, 100, 200])
def test_fixed_modes_set_the_playout_delay(delay):
    jb = JitterBuffer(delay)
    jb.push(0, b"a", 500)
    assert jb.next_play_time() == 500 + delay


def test_playout_writes_wav_with_silence_for_gaps(tmp_path):
    path = tmp_path / "logs" / "out.wav"   # the folder does not exist yet
    frame = b"\x01\x00" * 320
    pl = Playout(JitterBuffer(60), WavSink(str(path)))
    pl.play([(0, (0, frame)), (1, None), (2, (0, frame))])
    pl.sink.close()
    with wave.open(str(path), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
        assert w.readframes(w.getnframes()) == frame + SILENCE + frame


def test_grow_inserts_one_silence_frame_per_step():
    jb = JitterBuffer(40)
    for seq in range(10):
        jb.push(seq, seq, seq * 20)
    assert [p for _, p in jb.due(40)] == [0]
    jb.set_target(80)                              # two frames more
    assert jb.target_ms == 80
    frames = jb.due(40 + 5 * 20)
    assert frames == [(None, None), (None, None), (1, 1), (2, 2), (3, 3)]
    assert jb.current_ms == 80 and jb.grown == 2
    assert [(k, d) for _, k, d in jb.take_adjustments()] == [("grow", 60), ("grow", 80)]
    assert (jb.missing, jb.interruptions) == (0, 0)  # adjustments are not interruptions
    assert jb.play_time(4) == 4 * 20 + 80          # later deadlines moved back too


def test_shrink_skips_one_frame_per_step():
    jb = JitterBuffer(100)
    for seq in range(10):
        jb.push(seq, seq, seq * 20)
    jb.due(100)                                    # plays 0
    jb.set_target(60)
    frames = jb.due(100 + 2 * 20)
    assert frames == [(2, 2), (4, 4)]              # 1 and 3 skipped
    assert jb.current_ms == 60 and jb.skipped == 2
    assert [k for _, k, _ in jb.take_adjustments()] == ["shrink", "shrink"]
    assert jb.take_adjustments() == []


def test_playout_survives_undecodable_frames():
    from receiver.playout import Playout, SILENCE

    class Sink:
        def __init__(self):
            self.out = []

        def write(self, b):
            self.out.append(b)

    sink = Sink()
    p = Playout(JitterBuffer(60), sink)
    p.play([(0, (7, b"x")), (1, (0, b"\x01" * 640)), (2, (0, b"short"))], t_ms=0)
    assert sink.out == [SILENCE, b"\x01" * 640, SILENCE]
    assert p.decode_errors == 1
