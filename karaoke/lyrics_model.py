"""Lyrics data model shared by the pipeline, the mapper and the player.

Stored per song as library/songs/<id>/lyrics.json. Fields that later phases
fill in (section types, syllables) are present from day one.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

import json
from pathlib import Path


@dataclass
class Word:
    text: str
    start: float
    end: float
    syllables: int = 1


@dataclass
class Section:
    id: str
    type: Optional[str] = None  # "verse" | "chorus" | "bridge" | ... (phase 2)
    index: int = 0


@dataclass
class Line:
    id: str
    start: float
    end: float
    text: str
    words: list[Word] = field(default_factory=list)
    section: Optional[Section] = None

    @property
    def syllables(self) -> int:
        return sum(w.syllables for w in self.words) or 1

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


@dataclass
class Lyrics:
    source: str
    lines: list[Line] = field(default_factory=list)
    needs_review: bool = False

    def to_dict(self) -> dict:
        d = asdict(self)
        for ld, line in zip(d["lines"], self.lines):
            ld["syllables"] = line.syllables
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Lyrics":
        lines = []
        for ld in d.get("lines", []):
            sec = ld.get("section")
            lines.append(
                Line(
                    id=ld["id"],
                    start=ld["start"],
                    end=ld["end"],
                    text=ld["text"],
                    words=[Word(**w) for w in ld.get("words", [])],
                    section=Section(**sec) if sec else None,
                )
            )
        return cls(source=d.get("source", "unknown"), lines=lines,
                   needs_review=d.get("needs_review", False))

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False))

    @classmethod
    def load(cls, path: Path) -> "Lyrics":
        return cls.from_dict(json.loads(path.read_text()))
