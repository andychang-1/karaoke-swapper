import os
from pathlib import Path

LIBRARY_DIR = Path(os.environ.get("KARAOKE_LIBRARY", "library")).resolve()
SONGS_DIR = LIBRARY_DIR / "songs"
DB_PATH = LIBRARY_DIR / "karaoke.db"

PROCESSOR_PORT = int(os.environ.get("KARAOKE_PROCESSOR_PORT", "8700"))
PLAYER_PORT = int(os.environ.get("KARAOKE_PLAYER_PORT", "8701"))
# Where the processor sends control commands for the projector.
PLAYER_URL = os.environ.get("KARAOKE_PLAYER_URL", f"http://127.0.0.1:{PLAYER_PORT}")

# Stem separation model for audio-separator. BS-RoFormer vocal model by default.
SEPARATOR_MODEL = os.environ.get(
    "KARAOKE_SEPARATOR_MODEL", "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
)
WHISPER_MODEL = os.environ.get("KARAOKE_WHISPER_MODEL", "large-v3")


def ensure_dirs() -> None:
    SONGS_DIR.mkdir(parents=True, exist_ok=True)
