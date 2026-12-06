"""Projector player (default :8701).

Owns playback state. The full-screen page connects over a WebSocket and
follows whatever the processor tells it via POST /api/control. Keeps running
if the processor restarts.
"""
from __future__ import annotations

import asyncio
import json
from importlib.resources import files

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from . import config
from .library import SongPaths, load_lyrics, read_meta
from .mapper import map_lyrics

app = FastAPI(title="Karaoke player")
STATIC = files("karaoke") / "static"

state: dict = {"action": "idle", "singer": None, "instrumental_id": None, "lyrics_id": None,
               "guide": False, "seq": 0}
clients: set[WebSocket] = set()


class Control(BaseModel):
    action: str  # load | play | pause | stop | guide | seek
    instrumental_id: str | None = None
    lyrics_id: str | None = None
    singer: str | None = None
    guide: bool | None = None
    position: float | None = None


@app.get("/", response_class=HTMLResponse)
def index():
    return (STATIC / "player.html").read_text()


@app.get("/api/state")
def get_state():
    return state


@app.post("/api/control")
async def control(c: Control):
    if c.action == "load":
        for sid in (c.instrumental_id, c.lyrics_id):
            if not sid or read_meta(sid).get("status") != "ready":
                raise HTTPException(409, f"song {sid} is not ready")
        state.update(instrumental_id=c.instrumental_id, lyrics_id=c.lyrics_id, singer=c.singer)
    if c.guide is not None:
        state["guide"] = c.guide
    state["action"] = c.action
    state["position"] = c.position
    state["seq"] += 1
    msg = json.dumps(state)
    await asyncio.gather(*(ws.send_text(msg) for ws in list(clients)), return_exceptions=True)
    return state


@app.websocket("/ws")
async def ws(sock: WebSocket):
    await sock.accept()
    clients.add(sock)
    await sock.send_text(json.dumps(state))
    try:
        while True:
            await sock.receive_text()
    except WebSocketDisconnect:
        clients.discard(sock)


@app.get("/api/pairing/{instrumental_id}/{lyrics_id}")
def pairing(instrumental_id: str, lyrics_id: str, mapper: str = "sequential"):
    a, b = load_lyrics(instrumental_id), load_lyrics(lyrics_id)
    if not a or not b:
        raise HTTPException(404, "lyrics missing")
    p = map_lyrics(instrumental_id, a, lyrics_id, b, mapper).to_dict()
    p["instrumental"] = read_meta(instrumental_id)
    p["lyrics"] = read_meta(lyrics_id)
    return p


@app.get("/audio/{song_id}/{stem}")
def audio(song_id: str, stem: str):
    paths = SongPaths(song_id)
    f = {"instrumental": paths.instrumental, "vocals": paths.vocals}.get(stem)
    if f is None or not f.exists() or paths.root.parent != config.SONGS_DIR:
        raise HTTPException(404)
    return FileResponse(f)


# ---- playlist (shared SQLite with the processor, so the sidebar shows the live queue)
from sqlmodel import select  # noqa: E402

from . import db  # noqa: E402


def _entry_view(e) -> dict:
    a, b = read_meta(e.instrumental_id), read_meta(e.lyrics_id)
    return {**e.model_dump(mode="json"), "instrumental": a, "lyrics": b,
            "ready": a.get("status") == "ready" and b.get("status") == "ready"}


@app.get("/api/queue")
def playlist():
    with db.session() as ses:
        rows = ses.exec(select(db.QueueEntry).order_by(db.QueueEntry.position)).all()
        return [_entry_view(e) for e in rows]


async def _load_entry(e) -> dict:
    with db.session() as ses:
        for other in ses.exec(select(db.QueueEntry).where(db.QueueEntry.status == "playing")).all():
            other.status = "done"
            ses.add(other)
        row = ses.get(db.QueueEntry, e.id)
        row.status = "playing"
        ses.add(row)
        ses.commit()
    return await control(Control(action="load", singer=e.singer,
                                 instrumental_id=e.instrumental_id, lyrics_id=e.lyrics_id))


@app.post("/api/queue/{entry_id}/play")
async def play_entry(entry_id: int):
    with db.session() as ses:
        e = ses.get(db.QueueEntry, entry_id)
    if not e:
        raise HTTPException(404)
    return await _load_entry(e)


@app.post("/api/next")
async def play_next():
    """Called when a track ends: mark it done and load the next ready entry."""
    with db.session() as ses:
        for row in ses.exec(select(db.QueueEntry).where(db.QueueEntry.status == "playing")).all():
            row.status = "done"
            ses.add(row)
        ses.commit()
        waiting = ses.exec(select(db.QueueEntry).where(db.QueueEntry.status == "waiting")
                           .order_by(db.QueueEntry.position)).all()
    for e in waiting:
        if _entry_view(e)["ready"]:
            return await _load_entry(e)
    return await control(Control(action="stop"))
