"""Fetch the MediaPipe models needed to run the service.

Downloads:
- hand_landmarker.task   (Google's model CDN)   -> storage/mediapipe/
- pose_landmarker_full.task (Google's model CDN) -> storage/mediapipe/

Recognition models (one per language) are not fetched here: on the first start, when
storage/models/ is empty, the service downloads them from the GitHub release `models`
(app/registry.py).

Usage:
    uv run scripts/fetch_artifacts.py [--force]
"""
import argparse
from pathlib import Path
from urllib.request import urlretrieve

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STORAGE_DIR = PROJECT_ROOT / "storage"

# MediaPipe's public model CDN (same models used during landmark extraction/training)
HAND_MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"
POSE_MODEL_URL = "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task"


def fetch_from_url(url: str, destination: Path, force: bool) -> None:
    if destination.exists() and not force:
        print(f"  [skip] {destination} already exists")
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    print(f"  Downloading {url} -> {destination}")
    urlretrieve(url, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Re-download even if the file already exists")
    args = parser.parse_args()

    print("MediaPipe hand landmarker model:")
    fetch_from_url(HAND_MODEL_URL, STORAGE_DIR / "mediapipe" / "hand_landmarker.task", args.force)

    print("MediaPipe pose landmarker model:")
    fetch_from_url(POSE_MODEL_URL, STORAGE_DIR / "mediapipe" / "pose_landmarker_full.task", args.force)

    print("\nAll artifacts fetched.")


if __name__ == "__main__":
    main()
