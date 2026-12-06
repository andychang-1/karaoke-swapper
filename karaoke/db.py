"""Singers and the queue. Songs themselves live on disk (see library.py)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Field, Session, SQLModel, create_engine

from . import config

_engine = None


class QueueEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    singer: str
    instrumental_id: str  # song A: whose music plays
    lyrics_id: str        # song B: whose words are shown
    # Optional "lite mode": play an existing YouTube karaoke video of song A
    # (embedded) instead of A's separated instrumental. Timing is mapped from
    # A's original recording onto the video (offset now, DTW alignment later).
    karaoke_video_id: Optional[str] = None
    karaoke_offset: float = 0.0
    position: float = 0.0
    status: str = "waiting"  # waiting | playing | done
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def engine():
    global _engine
    if _engine is None:
        config.ensure_dirs()
        _engine = create_engine(f"sqlite:///{config.DB_PATH}", connect_args={"check_same_thread": False})
        SQLModel.metadata.create_all(_engine)
    return _engine


def session() -> Session:
    return Session(engine())
