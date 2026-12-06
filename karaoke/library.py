"""On-disk song library. Each song is a self-contained folder."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import config
from .lyrics_model import Lyrics


@dataclass
class SongPaths:
    song_id: str

    @property
    def root(self) -> Path:
        return config.SONGS_DIR / self.song_id

    @property
    def meta(self) -> Path:
        return self.root / "meta.json"

    @property
    def audio_dir(self) -> Path:
        return self.root / "audio"

    @property
    def original(self) -> Path:
        return self.audio_dir / "original.wav"

    @property
    def vocals(self) -> Path:
        return self.audio_dir / "vocals.flac"

    @property
    def instrumental(self) -> Path:
        return self.audio_dir / "instrumental.flac"

    @property
    def lyrics(self) -> Path:
        return self.root / "lyrics.json"

    def ensure(self) -> "SongPaths":
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        return self


def read_meta(song_id: str) -> dict:
    p = SongPaths(song_id).meta
    return json.loads(p.read_text()) if p.exists() else {}


def write_meta(song_id: str, **updates) -> dict:
    paths = SongPaths(song_id).ensure()
    meta = read_meta(song_id)
    meta.update(updates)
    meta["id"] = song_id
    paths.meta.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    return meta


def load_lyrics(song_id: str) -> Optional[Lyrics]:
    p = SongPaths(song_id).lyrics
    return Lyrics.load(p) if p.exists() else None


def list_songs() -> list[dict]:
    if not config.SONGS_DIR.exists():
        return []
    out = []
    for d in sorted(config.SONGS_DIR.iterdir()):
        if d.is_dir() and (d / "meta.json").exists():
            out.append(read_meta(d.name))
    return out
