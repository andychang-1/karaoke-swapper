"""Processor / operator console (default :8700).

Submit "sing A with B's lyrics" requests, watch processing, manage the singer
queue, choose any permutation and send it to the projector.
"""
from __future__ import annotations

import queue
import threading
from importlib.resources import files

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlmodel import select

from . import config, db
from .library import list_songs, read_meta, write_meta
from .pipeline import ingest
from .pipeline.run import process

app = FastAPI(title="Karaoke processor")
STATIC = files("karaoke") / "static"

# ---- single background worker (separation/alignment saturate the machine anyway)
jobs: "queue.Queue[str]" = queue.Queue()


def _worker():
    while True:
        url = jobs.get()
        try:
            process(url)
        finally:
            jobs.task_done()


threading.Thread(target=_worker, daemon=True).start()


def _submit(url: str) -> str:
    sid = ingest.video_id(url)
    if read_meta(sid).get("status") != "ready":
        write_meta(sid, url=url, status="queued")
        jobs.put(url)
    return sid


# ---- API
class SongIn(BaseModel):
    url: str


class RequestIn(BaseModel):
    singer: str
    instrumental_url: str  # song A: the music
    lyrics_url: str        # song B: the words


class QueueIn(BaseModel):
    singer: str
    instrumental_id: str
    lyrics_id: str


class QueuePatch(BaseModel):
    instrumental_id: str | None = None
    lyrics_id: str | None = None
    status: str | None = None
    position: float | None = None
    flip: bool = False


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "processor.html").read_text()


@app.get("/api/config")
def get_config():
    return {"player_url": config.PLAYER_URL}


@app.get("/api/songs")
def songs():
    return list_songs()


@app.post("/api/songs")
def add_song(s: SongIn):
    return {"id": _submit(s.url)}


@app.post("/api/requests")
def add_request(r: RequestIn):
    a, b = _submit(r.instrumental_url), _submit(r.lyrics_url)
    with db.session() as ses:
        n = len(ses.exec(select(db.QueueEntry)).all())
        e = db.QueueEntry(singer=r.singer, instrumental_id=a, lyrics_id=b, position=n)
        ses.add(e)
        ses.commit()
        ses.refresh(e)
        return e


@app.get("/api/queue")
def get_queue():
    with db.session() as ses:
        return ses.exec(select(db.QueueEntry).order_by(db.QueueEntry.position)).all()


@app.post("/api/queue")
def add_queue(q: QueueIn):
    with db.session() as ses:
        n = len(ses.exec(select(db.QueueEntry)).all())
        e = db.QueueEntry(**q.model_dump(), position=n)
        ses.add(e)
        ses.commit()
        ses.refresh(e)
        return e


@app.patch("/api/queue/{entry_id}")
def patch_queue(entry_id: int, p: QueuePatch):
    with db.session() as ses:
        e = ses.get(db.QueueEntry, entry_id)
        if not e:
            raise HTTPException(404)
        if p.flip:
            e.instrumental_id, e.lyrics_id = e.lyrics_id, e.instrumental_id
        for k in ("instrumental_id", "lyrics_id", "status", "position"):
            v = getattr(p, k)
            if v is not None:
                setattr(e, k, v)
        ses.add(e)
        ses.commit()
        if p.position is not None:  # renumber 0..n-1 after a move
            rows = ses.exec(select(db.QueueEntry).order_by(db.QueueEntry.position)).all()
            for i, row in enumerate(rows):
                row.position = i
                ses.add(row)
            ses.commit()
        ses.refresh(e)
        return e


@app.delete("/api/queue/{entry_id}")
def delete_queue(entry_id: int):
    with db.session() as ses:
        e = ses.get(db.QueueEntry, entry_id)
        if e:
            ses.delete(e)
            ses.commit()
    return {"ok": True}


def _player_post(path: str, payload: dict | None = None):
    try:
        r = httpx.post(f"{config.PLAYER_URL}{path}", json=payload, timeout=5)
    except httpx.HTTPError as ex:
        raise HTTPException(502, f"player unreachable at {config.PLAYER_URL}: {ex}")
    if r.status_code >= 400:
        raise HTTPException(r.status_code, r.text)
    return r.json()


@app.post("/api/queue/{entry_id}/play")
def play_entry(entry_id: int):
    return _player_post(f"/api/queue/{entry_id}/play")


@app.post("/api/player/{action}")
def player_action(action: str, guide: bool | None = None):
    if action == "next":
        return _player_post("/api/next")
    return _player_post("/api/control", {"action": action, "guide": guide})
