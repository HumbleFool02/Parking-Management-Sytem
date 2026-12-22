"""Run the detector:  python -m detector --camera cameras/demo.json"""
import argparse
import logging
import os

from dotenv import load_dotenv


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(prog="python -m detector", description=__doc__)
    parser.add_argument("--camera", default=os.getenv("PARKEZY_CAMERA", "cameras/demo.json"),
                        help="camera profile JSON (default: %(default)s)")
    parser.add_argument("--show", action="store_true", help="open preview windows (Esc to quit)")
    parser.add_argument("--once", action="store_true", help="play the video once instead of looping")
    parser.add_argument("--max-frames", type=int, help="stop after this many processed frames")
    parser.add_argument("--no-db", action="store_true", help="don't write slot status to the database")
    parser.add_argument("--fast", action="store_true", help="process as fast as possible instead of in real time")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    from .pipeline import run

    run(args.camera, loop=not args.once, show=args.show, max_frames=args.max_frames,
        sync_db=not args.no_db, realtime=not args.fast)


if __name__ == "__main__":
    main()
