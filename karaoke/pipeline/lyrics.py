"""Automatic lyric sync.

1. LRCLIB lookup (plain text + line-synced LRC when available).
2. WhisperX forced alignment of the known text against the isolated vocal
   stem, for word-level timing.
3. Fallbacks: no WhisperX -> spread words across LRC lines by syllable;
   no LRCLIB -> WhisperX transcription of the vocal stem (needs_review).
"""
from __future__ import annotations

import difflib
import re
from typing import Optional

import httpx

from .. import config, syllables
from ..library import SongPaths, read_meta, write_meta
from ..lyrics_model import Line, Lyrics, Section, Word

LRCLIB = "https://lrclib.net/api"
_LRC_LINE = re.compile(r"^\[(\d+):(\d+(?:\.\d+)?)\](.*)$")
_HEADERS = {"User-Agent": "karaoke-swapper/0.1 (https://github.com/andychang-1/karaoke-swapper)"}


# ---------------------------------------------------------------- LRCLIB
def fetch_lrclib(artist: str, title: str, duration: Optional[float]) -> Optional[dict]:
    with httpx.Client(headers=_HEADERS, timeout=20) as c:
        params = {"artist_name": artist, "track_name": title}
        if duration:
            params["duration"] = int(round(duration))
        r = c.get(f"{LRCLIB}/get", params=params)
        if r.status_code == 200:
            return r.json()
        r = c.get(f"{LRCLIB}/search", params={"q": f"{artist} {title}"})
        if r.status_code != 200:
            return None
        hits = [h for h in r.json() if h.get("syncedLyrics") or h.get("plainLyrics")]
        if duration:
            hits.sort(key=lambda h: abs((h.get("duration") or 0) - duration))
        hits.sort(key=lambda h: not h.get("syncedLyrics"))  # prefer synced
        return hits[0] if hits else None


def parse_lrc(lrc: str, song_end: Optional[float]) -> list[tuple[float, float, str]]:
    stamps = []
    for raw in lrc.splitlines():
        m = _LRC_LINE.match(raw.strip())
        if m:
            t = int(m.group(1)) * 60 + float(m.group(2))
            stamps.append((t, m.group(3).strip()))
    out = []
    for i, (t, text) in enumerate(stamps):
        nxt = stamps[i + 1][0] if i + 1 < len(stamps) else (song_end or t + 5)
        if text:
            out.append((t, min(nxt, t + 12.0), text))  # cap lines that run into long instrumentals
    return out


# ---------------------------------------------------------------- helpers
def spread_words(text: str, start: float, end: float) -> list[Word]:
    """Spread words evenly across [start, end], weighted by syllables."""
    tokens = text.split()
    if not tokens:
        return []
    syl = [syllables.count(t) for t in tokens]
    total = sum(syl)
    words, t = [], start
    for tok, s in zip(tokens, syl):
        d = (end - start) * s / total
        words.append(Word(tok, round(t, 3), round(t + d, 3), s))
        t += d
    return words


def _lines_from_windows(windows: list[tuple[float, float, str]]) -> list[Line]:
    return [
        Line(id=f"l{i}", start=s, end=e, text=txt, words=spread_words(txt, s, e),
             section=Section(id="s0"))
        for i, (s, e, txt) in enumerate(windows)
    ]


def _have_whisperx() -> bool:
    try:
        import whisperx  # noqa: F401
        return True
    except ImportError:
        return False


def _device() -> str:
    import torch
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"  # whisperx/ctranslate2 don't support MPS; wav2vec2 alignment is fine on CPU


# ---------------------------------------------------------------- WhisperX
def align_windows(vocals_path: str, windows: list[tuple[float, float, str]], lang: str = "en") -> list[Line]:
    """Forced-align known text lines (with rough windows) to the vocal stem."""
    import whisperx

    device = _device()
    audio = whisperx.load_audio(vocals_path)
    model_a, meta = whisperx.load_align_model(language_code=lang, device=device)
    segs = [{"start": s, "end": e, "text": t} for s, e, t in windows]
    result = whisperx.align(segs, model_a, meta, audio, device, return_char_alignments=False)
    lines = []
    for i, ((s, e, txt), seg) in enumerate(zip(windows, result["segments"])):
        ws = [w for w in seg.get("words", []) if "start" in w and "end" in w]
        if ws:
            words = [Word(w["word"], round(w["start"], 3), round(w["end"], 3), syllables.count(w["word"]))
                     for w in ws]
            # Words whisperx couldn't place (numbers etc.) are dropped; fall back if too many.
            if len(words) < 0.6 * len(txt.split()):
                words = spread_words(txt, s, e)
        else:
            words = spread_words(txt, s, e)
        lines.append(Line(id=f"l{i}", start=words[0].start if words else s,
                          end=words[-1].end if words else e, text=txt, words=words,
                          section=Section(id="s0")))
    return lines


def transcribe(vocals_path: str) -> tuple[list[dict], str]:
    """Transcribe the vocal stem. Returns (aligned segments with words, language)."""
    import whisperx

    device = _device()
    compute = "float16" if device == "cuda" else "int8"
    model = whisperx.load_model(config.WHISPER_MODEL, device, compute_type=compute)
    audio = whisperx.load_audio(vocals_path)
    res = model.transcribe(audio, batch_size=8)
    lang = res.get("language", "en")
    model_a, meta = whisperx.load_align_model(language_code=lang, device=device)
    aligned = whisperx.align(res["segments"], model_a, meta, audio, device)
    return aligned["segments"], lang


def windows_from_transcript(plain: str, segments: list[dict]) -> list[tuple[float, float, str]]:
    """Locate each known lyric line in a (noisy) transcript to get its time window."""
    heard = [w for s in segments for w in s.get("words", []) if "start" in w]
    norm = lambda x: re.sub(r"[^a-z0-9']", "", x.lower())
    heard_tokens = [norm(w["word"]) for w in heard]
    lines = [l.strip() for l in plain.splitlines() if l.strip() and not l.strip().startswith("[")]
    lyric_tokens, owner = [], []
    for i, l in enumerate(lines):
        for tok in l.split():
            lyric_tokens.append(norm(tok))
            owner.append(i)
    sm = difflib.SequenceMatcher(a=lyric_tokens, b=heard_tokens, autojunk=False)
    hit: dict[int, list[float]] = {}
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            w = heard[b + k]
            hit.setdefault(owner[a + k], []).extend([w["start"], w["end"]])
    out, last = [], 0.0
    for i, l in enumerate(lines):
        if i in hit:
            s, e = min(hit[i]), max(hit[i])
        else:  # unmatched line: wedge it after the previous one
            s, e = last, last + 2.0
        s = max(s, last)
        out.append((s, max(e, s + 0.5), l))
        last = out[-1][1]
    return out


# ---------------------------------------------------------------- entry
def sync(song_id: str) -> Lyrics:
    paths = SongPaths(song_id)
    meta = read_meta(song_id)
    found = fetch_lrclib(meta.get("artist", ""), meta.get("title", ""), meta.get("duration"))
    duration = meta.get("duration")
    synced = (found or {}).get("syncedLyrics")
    plain = (found or {}).get("plainLyrics")
    wx = _have_whisperx()

    if synced:
        windows = parse_lrc(synced, duration)
        if wx:
            lyrics = Lyrics("lrclib-synced+whisperx", align_windows(str(paths.vocals), windows))
        else:
            lyrics = Lyrics("lrclib-synced", _lines_from_windows(windows))
    elif wx:
        segments, lang = transcribe(str(paths.vocals))
        if plain:
            windows = windows_from_transcript(plain, segments)
            lyrics = Lyrics("lrclib-plain+whisperx", align_windows(str(paths.vocals), windows, lang))
        else:
            windows = [(s["start"], s["end"], s["text"].strip()) for s in segments if s.get("text", "").strip()]
            lyrics = Lyrics("whisperx-transcript", align_windows(str(paths.vocals), windows, lang),
                            needs_review=True)
    else:
        raise RuntimeError(
            "No synced lyrics on LRCLIB and WhisperX isn't installed. Install with: pip install -e '.[ml]'"
        )

    lyrics.save(paths.lyrics)
    write_meta(song_id, lyrics_source=lyrics.source, lrclib_id=(found or {}).get("id"),
               needs_review=lyrics.needs_review)
    return lyrics
