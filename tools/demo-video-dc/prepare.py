"""Dane wejściowe nagrania z assets/videos/<id>.mp4 (README.md):
- out/demo/zwroty.zip: archiwum zbioru, jeden folder na klasę gestu;
- out/demo/camera.mjpeg: wirtualna kamera dla sceny nagrywania (nagranie 187 z zamrożoną pierwszą
  i ostatnią klatką, żeby gest wypadł w środku nagrania, patrz CAMERA_HOLD w record.mjs)."""
import subprocess
import zipfile
from pathlib import Path

ASSETS = Path("assets/videos")
OUT = Path("out/demo")
# folder w ZIP (klasa) -> nagrania
ARCHIVE = {
    "dziękuję": ["189"],
    "przepraszam": ["191"],
    "proszę": ["175"],
    "widzieć": ["160"],
    "do": ["138"],
}
NAMES = {"189": "dziekuje", "191": "przepraszam", "175": "prosze", "160": "widziec", "138": "do_widzenia"}
CAMERA_SOURCE = "187"
CAMERA_HOLD_START = 16.0
CAMERA_HOLD_END = 4.0

OUT.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(OUT / "zwroty.zip", "w", zipfile.ZIP_STORED) as archive:
    for folder, ids in ARCHIVE.items():
        for vid in ids:
            archive.write(ASSETS / f"{vid}.mp4", f"{folder}/{NAMES[vid]}.mp4")

subprocess.run([
    "ffmpeg", "-y", "-v", "error", "-i", str(ASSETS / f"{CAMERA_SOURCE}.mp4"),
    "-vf", f"fps=30,scale=1280:720,tpad=start_mode=clone:start_duration={CAMERA_HOLD_START}"
           f":stop_mode=clone:stop_duration={CAMERA_HOLD_END}",
    # MJPEG zamiast surowego Y4M (ok. 40 MB zamiast 1 GB); Chrome przyjmuje oba formaty.
    "-c:v", "mjpeg", "-q:v", "3", "-pix_fmt", "yuvj420p", "-an", "-f", "mjpeg", str(OUT / "camera.mjpeg"),
], check=True)
print("ok", *sorted(p.name for p in OUT.iterdir()))
