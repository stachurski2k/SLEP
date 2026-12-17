"""Lektor: dla każdego zdania sceny ze scenario.yaml plik out/narration/<scena>-<n>.mp3 (edge-tts),
a w out/narration/index.json lista zdań sceny z długościami, z której korzystają record.mjs i montaż."""
import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts
import yaml

OUT = Path("out/narration")


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(out.stdout)


async def main() -> None:
    scenario = yaml.safe_load(Path("scenario.yaml").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.mp3"):
        old.unlink()
    index = {}
    for scene in scenario["scenes"]:
        sentences = []
        for n, text in enumerate(scene["narration"], start=1):
            text = " ".join(text.split())
            mp3 = OUT / f"{scene['id']}-{n}.mp3"
            await edge_tts.Communicate(text, scenario["voice"], rate=scenario.get("rate", "+0%")).save(str(mp3))
            sentences.append({"file": f"narration/{mp3.name}", "duration": duration(mp3), "text": text})
        index[scene["id"]] = sentences
        print(f"{scene['id']}: {sum(s['duration'] for s in sentences):.1f} s, {len(sentences)} zdań")
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=2))


asyncio.run(main())
