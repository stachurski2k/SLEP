"""Pobiera z data-collection nagrania do testów integracyjnych (tylko biblioteka standardowa).

Nagrania osób nie trafiają do publicznego repozytorium: leżą w `tests/integration/data/` (w .gitignore).
Dane logowania pochodzą z DC_EMAIL i DC_PASSWORD albo z pytania w terminalu; nie są nigdzie zapisywane.

    python3 tests/integration/fetch_videos.py [--url https://localhost:3444]

Wybór: po 2 nagrania każdej glosy ze zbioru izolowanych znaków (PL) oraz po 2 nagrania sekwencji
z PJM-CONTINOUS-1 (ręce opuszczane między znakami) i PJM-CONTINOUS-2 (miganie płynne).
"""
import argparse
import getpass
import json
import os
import ssl
import urllib.error
import urllib.request
from pathlib import Path

OUT = Path(__file__).resolve().parent / "data"
ISOLATED = ("PL", 2)
SEQUENCES = (("PJM-CONTINOUS-1", 2), ("PJM-CONTINOUS-2", 2))


class DC:
    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        self.ssl = ssl.create_default_context()
        self.ssl.check_hostname = False  # lokalny DC ma certyfikat self-signed
        self.ssl.verify_mode = ssl.CERT_NONE
        self.token = None

    def call(self, method: str, path: str, body: dict | None = None):
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = urllib.request.Request(f"{self.base_url}{path}", data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=60, context=self.ssl) as response:
                payload = response.read()
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"{method} {path}: HTTP {exc.code} {exc.read().decode(errors='replace')[:200]}") from None
        return json.loads(payload) if payload else None

    def download(self, s3_key: str, target: Path) -> None:
        url = self.call("POST", "/api/v1/s3/download-url", {"s3_key": s3_key})["url"]
        url = url if url.startswith("http") else f"{self.base_url}{url}"
        with urllib.request.urlopen(url, timeout=120, context=self.ssl) as response:
            target.write_bytes(response.read())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default=os.environ.get("DC_URL", "https://localhost:3444"))
    args = parser.parse_args()
    email = os.environ.get("DC_EMAIL") or input("E-mail w data-collection: ").strip()
    password = os.environ.get("DC_PASSWORD") or getpass.getpass("Hasło: ")

    dc = DC(args.url)
    tokens = dc.call("POST", "/api/v1/auth/login", {"email": email, "password": password})
    dc.token = tokens["access_token"]
    try:
        datasets = {d["name"]: d["id"] for d in dc.call("GET", "/api/v1/datasets/?limit=1000")}

        def videos(name: str) -> list[dict]:
            if name not in datasets:
                raise SystemExit(f"Brak zbioru {name!r} w data-collection")
            rows = dc.call("GET", f"/api/v1/videos/?dataset_id={datasets[name]}&limit=200")
            for row in rows:
                clips = dc.call("GET", f"/api/v1/videos/{row['id']}/clips")
                row["glosses"] = [c["gesture_class"]["name"] for c in sorted(clips, key=lambda c: c["start_frame_index"])]
            return rows

        chosen = []
        per_gloss: dict[str, int] = {}
        for row in videos(ISOLATED[0]):
            if len(row["glosses"]) == 1 and per_gloss.get(row["glosses"][0], 0) < ISOLATED[1]:
                per_gloss[row["glosses"][0]] = per_gloss.get(row["glosses"][0], 0) + 1
                chosen.append({**row, "kind": "isolated", "dataset": ISOLATED[0]})
        for name, count in SEQUENCES:
            rows = [r for r in videos(name) if len(r["glosses"]) > 1][:count]
            chosen += [{**row, "kind": "sequence", "dataset": name} for row in rows]

        OUT.mkdir(exist_ok=True)
        index = []
        for row in chosen:
            file = f"{row['id']}.mp4"
            if not (OUT / file).exists():
                dc.download(row["filepath"], OUT / file)
            index.append({"id": row["id"], "file": file, "kind": row["kind"], "dataset": row["dataset"],
                          "fps": row["fps"], "glosses": row["glosses"]})
            print(f"{row['kind']:9} {row['dataset']:16} {file:10} {' '.join(row['glosses'])}")
        (OUT / "videos.json").write_text(json.dumps(index, ensure_ascii=False, indent=1))
        print(f"Zapisano {len(index)} nagrań w {OUT}")
    finally:
        dc.call("POST", "/api/v1/auth/logout", {"refresh_token": tokens["refresh_token"]})


if __name__ == "__main__":
    main()
