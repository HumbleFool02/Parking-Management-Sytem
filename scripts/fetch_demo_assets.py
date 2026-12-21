"""Download the demo video and the stock YOLOv8 weights into data/ and weights/.

    python scripts/fetch_demo_assets.py
"""
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ASSETS = {
    ROOT / "weights" / "yolov8s.pt":
        "https://github.com/ultralytics/assets/releases/download/v8.2.0/yolov8s.pt",
    ROOT / "data" / "parking1.mp4":
        "https://raw.githubusercontent.com/Hardik7843/BE-Project/master/parking1.mp4",
}


def main() -> int:
    for path, url in ASSETS.items():
        if path.exists():
            print(f"ok       {path.relative_to(ROOT)}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"fetching {path.relative_to(ROOT)} ...", flush=True)
        tmp = path.with_suffix(path.suffix + ".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(path)
        print(f"ok       {path.relative_to(ROOT)} ({path.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
