"""Turn (song A slots, song B lines) into a playable pairing timeline.

Song A provides *slots*: the windows where A's own vocal lines are sung.
Song B provides *fills*: its lyric lines. A mapper assigns fills to slots and
times the words inside each slot. Any permutation of two processed songs is
just map_lyrics(A, B).

Phase 1 (now): sequential fill + syllable-weighted spreading.
Phase 2: section-aware fill (chorus -> chorus). Phase 3: map B's syllables
onto A's sung syllable onsets. Phase 4: compatibility scoring.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

from . import syllables
from .lyrics_model import Line, Lyrics


@dataclass
class Slot:
    start: float
    end: float
    syllables: int
    section_type: Optional[str] = None
    onsets: list[float] = field(default_factory=list)  # A's word starts, for phase 3


@dataclass
class PlacedWord:
    text: str
    start: float
    end: float


@dataclass
class PlacedLine:
    start: float
    end: float
    text: str
    words: list[PlacedWord]
    source_line_id: str
    slot_index: int


@dataclass
class Pairing:
    instrumental_id: str
    lyrics_id: str
    mapper: str
    lines: list[PlacedLine]

    def to_dict(self) -> dict:
        return asdict(self)


def slots_from(lyrics: Lyrics) -> list[Slot]:
    return [
        Slot(l.start, l.end, l.syllables, l.section.type if l.section else None,
             [w.start for w in l.words])
        for l in lyrics.lines
        if l.duration > 0.2
    ]


def time_words(text: str, slot: Slot) -> list[PlacedWord]:
    """Phase 1: spread words across the slot weighted by syllable count."""
    tokens = text.split()
    if not tokens:
        return []
    syl = [syllables.count(t) for t in tokens]
    total, t, out = sum(syl), slot.start, []
    span = slot.end - slot.start
    for tok, s in zip(tokens, syl):
        d = span * s / total
        out.append(PlacedWord(tok, round(t, 3), round(t + d, 3)))
        t += d
    return out


def sequential(slots: list[Slot], fills: list[Line]) -> list[tuple[int, Line]]:
    """B's lines in order into A's slots; loop B if it runs out, drop extras."""
    if not fills:
        return []
    return [(i, fills[i % len(fills)]) for i in range(len(slots))]


MAPPERS = {"sequential": sequential}


def map_lyrics(instrumental_id: str, a: Lyrics, lyrics_id: str, b: Lyrics,
               mapper: str = "sequential") -> Pairing:
    slots = slots_from(a)
    assignment = MAPPERS[mapper](slots, b.lines)
    lines = []
    for slot_idx, fill in assignment:
        slot = slots[slot_idx]
        lines.append(PlacedLine(slot.start, slot.end, fill.text, time_words(fill.text, slot),
                                fill.id, slot_idx))
    return Pairing(instrumental_id, lyrics_id, mapper, lines)
