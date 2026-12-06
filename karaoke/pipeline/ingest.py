"""Download a YouTube video's audio with yt-dlp and pull title/artist metadata."""
from __future__ import annotations

import re
import subprocess

from ..library import SongPaths, write_meta

_NOISE = re.compile(
    r"\s*[\(\[][^)\]]*(official|video|audio|lyric|lyrics|visualizer|hd|4k|remaster|mv)[^)\]]*[\)\]]",
    re.I,
)


def video_id(url: str) -> str:
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
        return ydl.extract_info(url, download=False)["id"]


def guess_artist_title(info: dict) -> tuple[str, str]:
    """Prefer YouTube Music metadata, else parse 'Artist - Title (Official Video)'."""
    if info.get("track") and (info.get("artist") or info.get("creator")):
        artist = info.get("artist") or info.get("creator")
        return artist.split(",")[0].strip(), info["track"].strip()
    title = _NOISE.sub("", info.get("title", "")).strip()
    for sep in (" - ", " – ", " — ", " | "):
        if sep in title:
            a, t = title.split(sep, 1)
            return a.strip(), t.strip()
    uploader = re.sub(r"\s*(- Topic|VEVO|Official)$", "", info.get("uploader", ""), flags=re.I)
    return uploader.strip(), title


def download(url: str) -> str:
    """Download audio to library/songs/<id>/audio/original.wav. Returns song id."""
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    song_id = info["id"]
    paths = SongPaths(song_id).ensure()
    artist, title = guess_artist_title(info)
    write_meta(
        song_id,
        url=info.get("webpage_url", url),
        youtube_title=info.get("title"),
        artist=artist,
        title=title,
        duration=info.get("duration"),
    )
    if paths.original.exists():
        return song_id

    tmpl = str(paths.audio_dir / "download.%(ext)s")
    opts = {"quiet": True, "format": "bestaudio/best", "outtmpl": tmpl, "noplaylist": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.download([info["webpage_url"]])
    src = next(paths.audio_dir.glob("download.*"))
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ar", "44100", "-ac", "2", str(paths.original)],
        check=True,
    )
    src.unlink()
    return song_id
