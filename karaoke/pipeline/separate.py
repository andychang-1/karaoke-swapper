"""Split a song into vocals and instrumental.

Uses audio-separator (BS-RoFormer by default). If it isn't installed, falls
back to a crude ffmpeg center-channel cancel so the rest of the app can be
developed without ML deps; the result is flagged in meta.json.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from .. import config
from ..library import SongPaths, write_meta


def separate(song_id: str) -> str:
    paths = SongPaths(song_id)
    if paths.vocals.exists() and paths.instrumental.exists():
        return "cached"
    try:
        from audio_separator.separator import Separator  # type: ignore
    except ImportError:
        _crude(paths)
        write_meta(song_id, separator="ffmpeg-center-cancel (install .[ml] for real stems)")
        return "crude"

    with tempfile.TemporaryDirectory() as tmp:
        sep = Separator(output_dir=tmp, output_format="FLAC")
        sep.load_model(model_filename=config.SEPARATOR_MODEL)
        outputs = [Path(tmp) / Path(p).name for p in sep.separate(str(paths.original))]
        for out in outputs:
            name = out.name.lower()
            if "(vocals)" in name:
                shutil.move(out, paths.vocals)
            elif "(instrumental)" in name or "(no vocals)" in name or "(other)" in name:
                shutil.move(out, paths.instrumental)
    if not (paths.vocals.exists() and paths.instrumental.exists()):
        raise RuntimeError(f"separator did not produce both stems: {outputs}")
    write_meta(song_id, separator=f"audio-separator:{config.SEPARATOR_MODEL}")
    return "ok"


def _crude(paths: SongPaths) -> None:
    src = str(paths.original)
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", src,
         "-af", "pan=stereo|c0=c0-c1|c1=c1-c0", str(paths.instrumental)],
        check=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", src,
         "-af", "pan=mono|c0=0.5*c0+0.5*c1", str(paths.vocals)],
        check=True,
    )
