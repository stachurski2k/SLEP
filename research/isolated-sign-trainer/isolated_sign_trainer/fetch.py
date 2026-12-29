"""Pobranie zbioru z data-collection: logowanie, nowy eksport ``sequences`` i pobranie zipa.

Za każdym razem zlecany jest NOWY eksport, więc zip odpowiada stanowi zbioru w chwili pobrania.
Dane logowania pochodzą ze zmiennych ``DC_EMAIL`` i ``DC_PASSWORD`` albo z pytania w terminalu; nie są
nigdzie zapisywane, a tokeny żyją tylko w pamięci (na końcu sesja jest wylogowywana).
Wynik to archiwum z całymi nagraniami i klipami (``sequences.py``), które przyjmuje ``--data`` w ``train``,
``evaluate`` i ``publish``.
"""
import getpass
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from isolated_sign_trainer.data import resolve_features

DEFAULT_URL = "https://localhost:3444"  # frontend data-collection; nginx przekazuje /api i /slep-bucket


class DCError(RuntimeError):
    pass


class DCClient:
    def __init__(self, base_url: str, verify_tls: bool = True, timeout: float = 60):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.ssl = ssl.create_default_context()
        if not verify_tls:  # lokalny DC ma certyfikat self-signed
            self.ssl.check_hostname = False
            self.ssl.verify_mode = ssl.CERT_NONE
        self.access_token = None
        self.refresh_token = None

    def _url(self, path: str) -> str:
        return path if re.match(r"^https?://", path) else f"{self.base_url}{path}"

    def request(self, method: str, path: str, body: dict | None = None, auth: bool = True):
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        if auth and self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        req = urllib.request.Request(self._url(path), data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ssl) as response:
                payload = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            raise DCError(f"{method} {path}: HTTP {exc.code} {detail}") from None
        except urllib.error.URLError as exc:
            raise DCError(f"{method} {path}: brak połączenia z {self.base_url} ({exc.reason})") from None
        return json.loads(payload) if payload else None

    def login(self, email: str, password: str) -> None:
        tokens = self.request("POST", "/api/v1/auth/login", {"email": email, "password": password}, auth=False)
        self.access_token = tokens["access_token"]
        self.refresh_token = tokens["refresh_token"]

    def logout(self) -> None:
        if self.refresh_token:
            try:
                self.request("POST", "/api/v1/auth/logout", {"refresh_token": self.refresh_token})
            except DCError:
                pass
        self.access_token = self.refresh_token = None

    def find_dataset(self, dataset: str) -> dict:
        datasets = self.request("GET", "/api/v1/datasets/?limit=1000")
        if dataset.isdigit():
            matches = [d for d in datasets if d["id"] == int(dataset)]
        else:
            matches = [d for d in datasets if d["name"].strip().lower() == dataset.strip().lower()]
        if not matches:
            names = ", ".join(f"{d['id']}: {d['name']}" for d in datasets)
            raise DCError(f"Nie ma zbioru {dataset!r}; dostępne: {names}")
        return matches[0]

    def export(self, dataset_id: int, poll_seconds: float = 2, max_wait: float = 1800) -> dict:
        job = self.request("POST", "/api/v1/export-dataset-jobs/", {"original_dataset_id": dataset_id})
        if job.get("format") != "sequences":
            raise DCError(f"data-collection zrobił eksport {job.get('format')!r} zamiast 'sequences'; zaktualizuj DC")
        started = time.monotonic()
        while job["status"] in ("in_queue", "processing"):
            if time.monotonic() - started > max_wait:
                raise DCError(f"Eksport {job['id']} nie skończył się w {max_wait:.0f} s (status {job['status']})")
            time.sleep(poll_seconds)
            job = self.request("GET", f"/api/v1/export-dataset-jobs/{job['id']}")
        if job["status"] != "done":
            raise DCError(f"Eksport {job['id']} zakończony statusem {job['status']}: {job.get('error_message')}")
        return job

    def download(self, job_id: int, target: Path) -> Path:
        url = self.request("GET", f"/api/v1/export-dataset-jobs/{job_id}/download-url")["url"]
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".part")
        # Podpisany adres MinIO: bez nagłówka Authorization (podpis jest w adresie).
        req = urllib.request.Request(self._url(url), method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ssl) as response, open(tmp, "wb") as f:
                while chunk := response.read(1 << 20):
                    f.write(chunk)
        except urllib.error.URLError as exc:
            tmp.unlink(missing_ok=True)
            raise DCError(f"Pobieranie eksportu {job_id} nie powiodło się: {exc}") from None
        tmp.rename(target)
        return target


def fetch(dataset: str, out_dir: str, base_url: str | None = None, verify_tls: bool | None = None) -> Path:
    base_url = base_url or os.environ.get("DC_URL", DEFAULT_URL)
    if verify_tls is None:  # lokalny DC ma certyfikat self-signed
        verify_tls = urllib.parse.urlparse(base_url).hostname not in ("localhost", "127.0.0.1")
    email = os.environ.get("DC_EMAIL") or input("E-mail w data-collection: ").strip()
    password = os.environ.get("DC_PASSWORD") or getpass.getpass("Hasło: ")

    client = DCClient(base_url, verify_tls=verify_tls)
    client.login(email, password)
    try:
        info = client.find_dataset(dataset)
        print(f"Zbiór {info['id']}: {info['name']} — zlecam nowy eksport sequences…")
        job = client.export(info["id"])
        safe_name = re.sub(r"[^\w.-]+", "_", info["name"]).strip("_") or f"dataset{info['id']}"
        target = Path(out_dir) / f"{safe_name}-{time.strftime('%Y%m%d-%H%M%S')}-export{job['id']}_sequences.zip"
        client.download(job["id"], target)
    finally:
        client.logout()

    features = resolve_features(target)
    count = sum(1 for _ in features.glob("*/*.npy"))
    classes = sum(1 for d in features.iterdir() if d.is_dir())
    print(f"Pobrano {target} ({count} klipów, {classes} glos)")
    return target
