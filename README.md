# Karaoke Swapper

Sing any song's music with any other song's lyrics. Built for live performance:
one screen for the operator, one for the projector.

> "I want to sing **Song A** with the lyrics of **Song B**." Paste two YouTube links, and a few
> minutes later the singer is on the big screen. Flip it to B-with-A's-lyrics, or pick any other
> pairing of the songs entered so far.

![Player](docs/img/player.png)

## How it works

| | |
|---|---|
| **Processor** `:8700` | Operator console: new requests, singer queue, library, a matrix of every permutation, and transport controls for the projector |
| **Player** `:8701` | Full-screen, playlist-style projector view. Follows the processor over a WebSocket and keeps running if the processor restarts |

Per song: **yt-dlp** download → **stem split** (BS-RoFormer via `audio-separator`) →
**lyric sync** (LRCLIB lyrics + WhisperX forced alignment on the vocal stem) → stored in
`library/songs/<youtube id>/`. Any two ready songs can then be paired instantly: song A supplies
the *slots* (when singing happens), song B supplies the *lines*, and a mapper fits one into the
other. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Setup (macOS)

```bash
brew install ffmpeg python@3.11
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e '.[ml,dev]'      # drop "ml" to try the UI without stem splitting / WhisperX
karaoke serve                   # processor http://localhost:8700, player http://localhost:8701
```

Open the player on the projector, click once to allow audio, and press **F** for full screen
(**T** theater mode, **G** guide vocal, **N** next, **space** play/pause).

Precompute a library before a show:

```bash
karaoke process https://youtu.be/AAAA https://youtu.be/BBBB ...
```

Without the `ml` extra, stems fall back to a crude center-channel cancel, and lyrics only work
for songs that have synced lyrics on LRCLIB.

Environment variables: `KARAOKE_LIBRARY` (default `./library`), `KARAOKE_PROCESSOR_PORT`,
`KARAOKE_PLAYER_PORT`, `KARAOKE_PLAYER_URL` (if the player runs on another machine),
`KARAOKE_SEPARATOR_MODEL`, `KARAOKE_WHISPER_MODEL`.

## Roadmap

- [x] MVP: ingest, stems, auto lyric sync, queue, any-permutation player
- [x] Karaoke-video mode: play an existing YouTube karaoke video of A beside B's lyrics (auto-aligned with chroma DTW; `[` `]` nudge timing)
- [ ] Section matching (verse → verse, chorus → chorus)
- [ ] Stretch/squish B's syllables onto A's melody
- [ ] Pairwise compatibility scores → suggested permutations
- [ ] Manual lyric-timing touch-up
