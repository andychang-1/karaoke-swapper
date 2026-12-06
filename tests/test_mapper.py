from karaoke.lyrics_model import Line, Lyrics, Word
from karaoke.mapper import map_lyrics
from karaoke.pipeline.lyrics import parse_lrc, spread_words, windows_from_transcript


def _song(lines):
    return Lyrics("test", [Line(f"l{i}", s, e, t, spread_words(t, s, e)) for i, (s, e, t) in enumerate(lines)])


A = _song([(10, 14, "one two three"), (15, 18, "four five"), (20, 24, "six seven eight nine")])
B = _song([(5, 8, "hello darkness my old friend"), (9, 12, "I've come to talk with you again")])


def test_sequential_fills_a_slots_with_b_lines_and_loops():
    p = map_lyrics("a", A, "b", B)
    assert [l.text for l in p.lines] == [B.lines[0].text, B.lines[1].text, B.lines[0].text]
    assert [(l.start, l.end) for l in p.lines] == [(10, 14), (15, 18), (20, 24)]


def test_words_stay_inside_slot_and_in_order():
    for line in map_lyrics("a", A, "b", B).lines:
        assert line.words[0].start == line.start
        assert abs(line.words[-1].end - line.end) < 1e-2
        starts = [w.start for w in line.words]
        assert starts == sorted(starts)


def test_any_permutation_works_in_reverse():
    p = map_lyrics("b", B, "a", A)
    assert [l.text for l in p.lines] == ["one two three", "four five"]


def test_parse_lrc():
    lrc = "[00:01.00]first\n[00:03.50]\n[00:04.00]second"
    assert parse_lrc(lrc, 10) == [(1.0, 3.5, "first"), (4.0, 10, "second")]


def test_windows_from_transcript_locates_lines():
    segs = [{"words": [{"word": w, "start": i, "end": i + 0.5} for i, w in
                       enumerate("hello darkness my old friend ive come to talk".split())]}]
    w = windows_from_transcript("Hello darkness, my old friend\nI've come to talk with you again", segs)
    assert w[0][:2] == (0, 4.5)
    assert w[1][0] >= 5


def test_karaoke_video_warp_is_piecewise_linear():
    from karaoke.pipeline.karaoke_video import apply
    warp = [[0, 5], [10, 15], [20, 27]]
    assert apply(warp, 5) == 10
    assert apply(warp, 15) == 21
    assert apply(None, 3, offset=1.5) == 4.5
    assert apply(warp, 25) == 33  # extrapolates past the end
