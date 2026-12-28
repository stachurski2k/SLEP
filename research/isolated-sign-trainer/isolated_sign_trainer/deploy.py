"""Wysyłka pakietu z `publish` do model-service (`upload`) i do wydania GitHub `models` (`release`).

model-service trzyma jeden model na język i przyjmuje zip z dokładnie trzema plikami (PACKAGE_FILES).
Przy pierwszym starcie i przy przywracaniu ustawień fabrycznych pobiera <język>.zip z wydania `models`,
więc `release` ustala, co dostaje nowa instalacja, a `upload` podmienia model w działającej usłudze.
"""
import json
import os
import subprocess
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

PACKAGE_FILES = ("manifest.json", "encoder/best_encoder.pt", "embeddings/train_embeddings.npz")
LANGUAGES = ("pjm", "asl")  # te same co w model-service (MODEL_SERVICE_LANGUAGES) i w language-learning
RELEASE_TAG = "models"
TOKEN_ENV = "MODEL_SERVICE_ADMIN_TOKEN"


def write_package_zip(package_dir: Path, language: str) -> Path:
    archive = Path(package_dir) / f"{language}.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in PACKAGE_FILES:
            zf.write(Path(package_dir) / name, name)
    return archive


def resolve_package(package: str) -> tuple[str, Path]:
    """Katalog z `publish` albo jego zip -> (język, ścieżka zipa)."""
    path = Path(package)
    if path.is_dir():
        manifest = json.loads((path / "manifest.json").read_text())
        language = manifest.get("language")
        if language not in LANGUAGES:
            raise ValueError(f"{path}/manifest.json nie ma języka z listy {LANGUAGES}; "
                             "opublikuj pakiet ponownie z `publish --language`.")
        archive = path / f"{language}.zip"
        if not archive.is_file():
            archive = write_package_zip(path, language)
        return language, archive
    with zipfile.ZipFile(path) as zf:
        language = json.loads(zf.read("manifest.json")).get("language")
    if language not in LANGUAGES:
        raise ValueError(f"{path}: manifest.json nie ma języka z listy {LANGUAGES}.")
    return language, path


def upload(package: str, url: str, token: str | None = None) -> dict:
    """PUT <url>/api/v1/models/<język> (multipart, pole `package`) z tokenem administratora."""
    token = token or os.environ.get(TOKEN_ENV)
    if not token:
        raise SystemExit(f"Ustaw zmienną {TOKEN_ENV} (ta sama wartość co w .env model-service).")
    language, archive = resolve_package(package)
    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"package\"; filename=\"{language}.zip\"\r\n"
        "Content-Type: application/zip\r\n\r\n"
    ).encode() + archive.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    request = urllib.request.Request(
        f"{url.rstrip('/')}/api/v1/models/{language}", data=body, method="PUT",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"model-service odrzucił pakiet ({exc.code}): {exc.read().decode(errors='replace')}")
    print(f"Podmieniono model {language} w {url}: {result['num_classes']} glos")
    return result


def release(package: str, repo: str | None = None) -> None:
    """Wgrywa <język>.zip do wydania GitHub `models` (zastępując poprzedni); tworzy wydanie, jeśli go nie ma."""
    language, archive = resolve_package(package)
    if archive.name != f"{language}.zip":
        raise ValueError(f"Plik musi się nazywać {language}.zip (nazwa zasobu w wydaniu), a jest {archive.name}.")
    repo_args = ["--repo", repo] if repo else []
    exists = subprocess.run(["gh", "release", "view", RELEASE_TAG, *repo_args], capture_output=True).returncode == 0
    if not exists:
        subprocess.run(["gh", "release", "create", RELEASE_TAG, *repo_args, "--title", "Modele model-service",
                        "--notes", "Pakiety <język>.zip z `isolated-sign-trainer publish`. model-service pobiera je "
                                   "przy pierwszym starcie i przy przywracaniu ustawień fabrycznych."], check=True)
    subprocess.run(["gh", "release", "upload", RELEASE_TAG, str(archive), "--clobber", *repo_args], check=True)
    print(f"Wydanie {RELEASE_TAG}: {archive.name}")
