# Karaoke Swapper: architecture and MVP plan

Sing Song A's instrumental with Song B's lyrics, for any pair of songs entered so far.

## Two apps, one shared library

| App | Port | Job |
|---|---|---|
| **Processor** (operator console) | `:8700` | Paste YouTube links, watch jobs, manage the singer queue, pick permutations, push "now playing" to the player |
| **Player** (projector) | `:8701` | Full-screen, no controls needed. Plays the instrumental, shows the swapped lyrics karaoke-style. Listens to the processor over a WebSocket |

Both are one Python package (FastAPI) started as two processes, sharing a `library/` folder and a SQLite file. The player can be left running on the projector machine; the processor can restart without killing it.

## Stack

- **Backend:** Python 3.11, FastAPI + uvicorn, SQLite (via SQLModel), a simple in-process job queue (one worker; processing is GPU/CPU-heavy so parallel jobs don't help).
- **Ingest:** `yt-dlp` -> best audio -> `ffmpeg` to 44.1 kHz WAV. Title/artist/duration from yt-dlp metadata.
- **Stem split:** [`audio-separator`](https://github.com/nomadkaraoke/python-audio-separator) running a **BS-RoFormer / Mel-RoFormer** vocal model (currently the cleanest vocal/instrumental split), with **htdemucs** as fallback. We only need two stems (vocals, instrumental) for MVP; 4-stem can come later. Runs on Apple Silicon (MPS) or CUDA, CPU works but slow.
- **Lyric sync (automatic, layered):**
  1. **LRCLIB** lookup by artist/title/duration -> plain lyrics + line-synced LRC if available.
  2. **WhisperX forced alignment** of the known lyric text against the *isolated vocal stem* -> word-level timestamps. (Aligning known text is far more reliable than transcribing singing.)
  3. Fallback if LRCLIB has nothing: WhisperX transcription of the vocal stem, flagged "needs review".
  4. Vocal-activity detection on the vocal stem as a sanity check (lyrics shouldn't sit on silent regions).
- **Front ends:** plain HTML + a small amount of vanilla JS/TypeScript (no heavy framework). Player uses Web Audio for sample-accurate clock, renders lyrics on a `<canvas>`/DOM with per-word wipe.

## Storage format (precomputed, portable)

```
library/
  songs/<song_id>/            # song_id = youtube video id
    meta.json                 # title, artist, duration, source url, processing status, model versions
    audio/original.wav
    audio/vocals.flac
    audio/instrumental.flac
    lyrics.json               # see below
    analysis.json             # later: bpm, beats, sections, key, energy curve
  pairings/<a>__<b>.json      # cached "A instrumental + B lyrics" timeline (cheap to regenerate)
  karaoke.db                  # singers, queue, job log
```

Everything about a song lives in its folder, so a library can be copied between machines and nothing needs re-processing.

### `lyrics.json` (designed for later phases)

```jsonc
{
  "source": "lrclib+whisperx",          // provenance per song
  "lines": [
    {
      "id": "l12",
      "start": 41.20, "end": 44.85,
      "text": "I threw a wish in the well",
      "section": { "id": "s3", "type": "chorus", "index": 1 },  // type null in MVP, filled in phase 2
      "words": [
        { "text": "I", "start": 41.20, "end": 41.38, "syllables": 1 },
        ...
      ],
      "syllables": 7
    }
  ]
}
```

## The core idea: slots and fills

The swap is modeled as **Song A provides slots, Song B provides lines**:

- A **slot** is a window in Song A where singing happens: one of A's own lyric lines (start, end, syllable count, section type).
- A **fill** is one of Song B's lines (text, words, syllable count, section type).
- A **mapper** assigns fills to slots and decides word timing inside each slot. The output is a *pairing timeline* that the player renders.

Any permutation is just `mapper(slots=A, fills=B)`. Reversing is `mapper(B, A)`. Nothing is baked into audio, so every pair of processed songs is instantly playable.

| Phase | Mapper | Word timing |
|---|---|---|
| **MVP** | Sequential: B's lines fill A's slots in order (loops or truncates if counts differ) | B's words spread evenly across the slot, weighted by syllable count |
| **2: verse matching** | Section-aware: B's chorus lines go into A's chorus slots, verses into verses | same |
| **3: stretch/squish** | same | Map B's syllables onto A's sung syllable onsets (from A's word timings / vocal onsets), so lines feel like they fit the melody |
| **4: compatibility** | Score pairs (line-count ratio, syllables per slot, section structure, tempo) and suggest good permutations in the queue UI | n/a |

## Singer queue

`Singer(name)` -> `QueueEntry(singer, instrumental_song_id, lyrics_song_id, status)`. The operator can swap A/B on any entry, or pick any other processed songs from a dropdown. Entry plays when both songs are `ready`; otherwise it shows processing progress.

## MVP scope

1. Processor UI: submit "A + B" as two links with a singer name; job status list.
2. Pipeline: yt-dlp -> stems -> LRCLIB + WhisperX alignment -> `lyrics.json`; idempotent (skips songs already processed).
3. Queue: add/reorder/remove, flip A/B, choose any permutation of library songs.
4. Player: WebSocket-controlled; play/pause/next from the processor; full-screen lyrics with current/next line and word wipe; optional guide-vocal toggle (original vocal at low volume).
5. CLI: `karaoke process <url>` for batch precomputing a library before a show.

Out of MVP but designed for: section labels, syllable stretch, compatibility suggestions, manual lyric-timing editor.

## Where processing runs

Stem separation and alignment want a GPU. The natural home is the show laptop (Apple Silicon MPS works). Precompute the library beforehand with the CLI; during the show the processor only needs to handle any new last-minute requests.

## Player modes

| Mode | Backing track | Lyrics clock |
|---|---|---|
| **Stems** (default) | Song A's separated instrumental, optional guide vocal | `<audio>` time = A's original timeline |
| **Karaoke video** | An existing YouTube karaoke video of A, embedded via the IFrame API | Video time, mapped through `library/videos/<vid>/warp_<A>.json` (chroma DTW of the video's audio vs. A's instrumental; offset-only fallback), plus a live per-entry nudge (`[` / `]`) |

A queue entry is in karaoke-video mode when `karaoke_video_id` is set. Videos that block embedding show a notice; a later fallback can play the downloaded video file directly.
