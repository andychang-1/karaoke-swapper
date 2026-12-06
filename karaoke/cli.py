"""Command line entry point.

  karaoke serve                 # processor on :8700 and player on :8701
  karaoke processor | player    # run one of them
  karaoke process URL [URL...]  # precompute songs before a show
  karaoke pair A_ID B_ID        # print the A-music/B-lyrics timeline
"""
from __future__ import annotations

import argparse
import json
import logging
import multiprocessing

from . import config


def _run(app: str, port: int) -> None:
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")


def main() -> None:
    ap = argparse.ArgumentParser(prog="karaoke")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve")
    sub.add_parser("processor")
    sub.add_parser("player")
    p = sub.add_parser("process")
    p.add_argument("urls", nargs="+")
    p = sub.add_parser("pair")
    p.add_argument("instrumental_id")
    p.add_argument("lyrics_id")
    p.add_argument("--mapper", default="sequential")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    config.ensure_dirs()

    if args.cmd == "processor":
        _run("karaoke.processor_app:app", config.PROCESSOR_PORT)
    elif args.cmd == "player":
        _run("karaoke.player_app:app", config.PLAYER_PORT)
    elif args.cmd == "serve":
        procs = [
            multiprocessing.Process(target=_run, args=("karaoke.player_app:app", config.PLAYER_PORT)),
            multiprocessing.Process(target=_run, args=("karaoke.processor_app:app", config.PROCESSOR_PORT)),
        ]
        for pr in procs:
            pr.start()
        print(f"processor: http://localhost:{config.PROCESSOR_PORT}  player: http://localhost:{config.PLAYER_PORT}")
        for pr in procs:
            pr.join()
    elif args.cmd == "process":
        from .pipeline.run import process
        for url in args.urls:
            process(url, lambda sid, st: print(f"{sid}: {st}"))
    elif args.cmd == "pair":
        from .library import load_lyrics
        from .mapper import map_lyrics
        a, b = load_lyrics(args.instrumental_id), load_lyrics(args.lyrics_id)
        print(json.dumps(map_lyrics(args.instrumental_id, a, args.lyrics_id, b, args.mapper).to_dict(), indent=2))


if __name__ == "__main__":
    main()
