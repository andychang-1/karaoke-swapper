"""Karaoke-video mode: align an existing YouTube karaoke video of song A to
song A's original recording, so A's sung-line slots land at the right moments
in the video.

Stored in library/videos/<video_id>/: audio.wav and warp.json, a list of
[original_time, video_time] pairs. Uses chroma DTW (librosa) when available,
otherwise a single offset from onset-envelope cross-correlation (numpy).
"""
from __future__ import annotations

import bisect
import json
import subprocess
from pathlib import Path

from .. import config
from ..library import SongPaths

VIDEOS_DIR = config.LIBRARY_DIR / "videos"
SR = 22050
HOP = 512


def video_dir(video_id: str) -> Path:
    return VIDEOS_DIR / video_id


def download_audio(url: str) -> tuple[str, dict]:
    import yt_dlp

    with yt_dlp.YoutubeDL({"quiet": True, "skip_download": True}) as ydl:
        info = ydl.extract_info(url, download=False)
    d = video_dir(info["id"])
    d.mkdir(parents=True, exist_ok=True)
    meta = {"id": info["id"], "title": info.get("title"), "duration": info.get("duration"),
            "embeddable": info.get("playable_in_embed", True)}
    (d / "meta.json").write_text(json.dumps(meta, indent=2))
    wav = d / "audio.wav"
    if not wav.exists():
        opts = {"quiet": True, "format": "bestaudio/best", "outtmpl": str(d / "dl.%(ext)s"), "noplaylist": True}
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([info["webpage_url"]])
        src = next(d.glob("dl.*"))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ar", str(SR), "-ac", "1", str(wav)],
                       check=True)
        src.unlink()
    return info["id"], meta


def align(song_id: str, video_id: str) -> list[list[float]]:
    """Compute and store the original->video time warp."""
    ref = SongPaths(song_id).instrumental
    vid = video_dir(video_id) / "audio.wav"
    try:
        warp = _dtw_warp(ref, vid)
    except ImportError:
        warp = _offset_warp(ref, vid)
    (video_dir(video_id) / f"warp_{song_id}.json").write_text(json.dumps(warp))
    return warp


def load_warp(song_id: str, video_id: str) -> list[list[float]] | None:
    p = video_dir(video_id) / f"warp_{song_id}.json"
    return json.loads(p.read_text()) if p.exists() else None


def apply(warp: list[list[float]] | None, t: float, offset: float = 0.0) -> float:
    """Map an original-recording time to video time (piecewise linear)."""
    if not warp:
        return t + offset
    xs = [p[0] for p in warp]
    i = bisect.bisect_right(xs, t) - 1
    i = max(0, min(i, len(warp) - 2))
    (x0, y0), (x1, y1) = warp[i], warp[i + 1]
    y = y0 if x1 == x0 else y0 + (t - x0) * (y1 - y0) / (x1 - x0)
    return y + offset


def _dtw_warp(ref: Path, vid: Path) -> list[list[float]]:
    import librosa
    import numpy as np

    a, _ = librosa.load(str(ref), sr=SR, mono=True)
    b, _ = librosa.load(str(vid), sr=SR, mono=True)
    ca = librosa.feature.chroma_cqt(y=a, sr=SR, hop_length=HOP)
    cb = librosa.feature.chroma_cqt(y=b, sr=SR, hop_length=HOP)
    # subsequence DTW lets the video have extra intro/outro (title cards etc.)
    _, wp = librosa.sequence.dtw(X=ca, Y=cb, metric="cosine", subseq=True)
    wp = wp[::-1].astype(float) * HOP / SR  # (ref_t, vid_t), increasing
    out, last = [], -1.0
    for rt, vt in wp:
        if rt - last >= 0.5:  # thin to ~2 points/second
            out.append([round(float(rt), 3), round(float(vt), 3)])
            last = rt
    return out


def _offset_warp(ref: Path, vid: Path) -> list[list[float]]:
    import numpy as np

    def env(p: Path):
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(p), "-ac", "1", "-ar", "8000",
                              "-f", "s16le", "-"], capture_output=True, check=True).stdout
        x = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        frames = x[: len(x) // 80 * 80].reshape(-1, 80)  # 10ms frames
        e = np.log1p(np.abs(frames).mean(axis=1))
        return np.maximum(np.diff(e, prepend=e[0]), 0)

    ea, eb = env(ref), env(vid)
    n = 1 << int(np.ceil(np.log2(len(ea) + len(eb))))
    corr = np.fft.irfft(np.fft.rfft(eb, n) * np.conj(np.fft.rfft(ea, n)), n)
    lag = int(np.argmax(corr))
    if lag > n // 2:
        lag -= n
    offset = lag / 100.0
    dur = len(ea) / 100.0
    return [[0.0, offset], [dur, dur + offset]]
