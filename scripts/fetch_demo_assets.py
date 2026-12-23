"""Download the demo video and the stock YOLOv8 weights into data/ and weights/.

    python scripts/fetch_demo_assets.py

Each download is checked against a pinned SHA-256. That matters most for the weights:
a .pt file is a pickle, and loading a tampered one could run arbitrary code.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# path: (url, sha256)
ASSETS = {
    ROOT / "weights" / "yolov8s.pt": (
        "https://github.com/ultralytics/assets/releases/download/v8.2.0/yolov8s.pt",
        "1f47a78bf100391c2a140b7ac73a1caae18c32779be7d310658112f7ac9aa78a",
    ),
    ROOT / "data" / "parking1.mp4": (
        "https://raw.githubusercontent.com/Hardik7843/BE-Project/master/parking1.mp4",
        "c381b55f5fcb31678f1e44577a91a1bc22b82be62e3c3a02d903409a967324ff",
    ),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    for path, (url, expected) in ASSETS.items():
        if path.exists():
            # A file you put there yourself (e.g. your own weights) is left alone.
            print(f"ok       {path.relative_to(ROOT)}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"fetching {path.relative_to(ROOT)} ...", flush=True)
        tmp = path.with_suffix(path.suffix + ".part")
        urllib.request.urlretrieve(url, tmp)
        if sha256(tmp) != expected:
            tmp.unlink()
            print(f"error    {path.relative_to(ROOT)}: checksum mismatch, download discarded", file=sys.stderr)
            return 1
        tmp.replace(path)
        print(f"ok       {path.relative_to(ROOT)} ({path.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
