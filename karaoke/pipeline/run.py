"""Full pipeline for one URL. Idempotent: finished steps are skipped."""
from __future__ import annotations

import logging
from typing import Callable

from ..library import SongPaths, read_meta, write_meta
from . import ingest, lyrics, separate

log = logging.getLogger(__name__)
Progress = Callable[[str, str], None]  # (song_id, status)


def process(url: str, on_progress: Progress = lambda *_: None) -> str:
    song_id = ingest.video_id(url)
    if read_meta(song_id).get("status") == "ready":
        on_progress(song_id, "ready")
        return song_id
    try:
        for status, step in (
            ("downloading", lambda: ingest.download(url)),
            ("separating", lambda: separate.separate(song_id)),
            ("syncing lyrics", lambda: SongPaths(song_id).lyrics.exists() or lyrics.sync(song_id)),
        ):
            write_meta(song_id, status=status, error=None)
            on_progress(song_id, status)
            step()
        write_meta(song_id, status="ready")
        on_progress(song_id, "ready")
    except Exception as e:  # surface in the UI rather than crash the worker
        log.exception("processing %s failed", song_id)
        write_meta(song_id, status="failed", error=str(e))
        on_progress(song_id, "failed")
    return song_id
