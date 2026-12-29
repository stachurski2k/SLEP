"""Panel administratora language-learning ↔ model-service: podmiana modelu przez backend LL z tokenem
MODEL_SERVICE_ADMIN_TOKEN, odrzucenie złego pakietu i przywrócenie modeli z wydania GitHub.

Pakiet testowy to prawdziwy pakiet PJM z wydania (zapis `isolated-sign-trainer publish`) ze słownikiem
bez jednej glosy: ten sam enkoder, mniejszy indeks FAISS, czyli zmiana słownika bez treningu.
Testy zmieniają stan, więc plik jest uruchamiany jako ostatni i kończy się przywróceniem modeli."""
import io
import json
import os
import zipfile

import httpx
import numpy as np
import pytest

from conftest import PJM_GLOSSES

RELEASE_URL = os.environ.get("MODEL_RELEASE_URL", "https://github.com/stachurski2k/SLEP/releases/download/models")
REMOVED = "przepraszam"


@pytest.fixture(scope="module")
def release_package() -> bytes:
    response = httpx.get(f"{RELEASE_URL}/pjm.zip", follow_redirects=True, timeout=120)
    response.raise_for_status()
    return response.content


def without_gloss(package: bytes, gloss: str) -> bytes:
    """Ten sam pakiet ze słownikiem (embeddingi wzorców, manifest) bez jednej glosy."""
    source = zipfile.ZipFile(io.BytesIO(package))
    data = np.load(io.BytesIO(source.read("embeddings/train_embeddings.npz")), allow_pickle=False)
    id_to_label = [str(label) for label in data["id_to_label"]]
    removed = id_to_label.index(gloss)
    keep = data["labels"] != removed
    remap = {old: new for new, old in enumerate(i for i in range(len(id_to_label)) if i != removed)}
    embeddings = io.BytesIO()
    np.savez(embeddings, embeddings=data["embeddings"][keep],
             labels=np.array([remap[int(label)] for label in data["labels"][keep]]),
             id_to_label=np.array([label for label in id_to_label if label != gloss]))
    manifest = json.loads(source.read("manifest.json"))
    manifest["classes"] = [label for label in manifest.get("classes", id_to_label) if label != gloss]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for name in source.namelist():
            if name == "embeddings/train_embeddings.npz":
                target.writestr(name, embeddings.getvalue())
            elif name == "manifest.json":
                target.writestr(name, json.dumps(manifest))
            elif not name.endswith("/"):
                target.writestr(name, source.read(name))
    return out.getvalue()


def upload(client, headers, language: str, package: bytes):
    return client.put(f"/api/v1/models/{language}", headers=headers,
                      files={"package": (f"{language}.zip", package, "application/zip")})


def classes(client) -> set[str]:
    return set(client.get("/model-service/api/v1/models/pjm/classes").json())


def test_any_user_sees_models(client, user_headers):
    response = client.get("/api/v1/models", headers=user_headers)
    assert response.status_code == 200
    assert {row["language"] for row in response.json() if row["loaded"]} == {"pjm", "asl"}


def test_only_admin_replaces_models(client, user_headers, release_package):
    assert upload(client, user_headers, "pjm", release_package).status_code == 403
    assert client.post("/api/v1/models/factory-reset", headers=user_headers).status_code == 403
    assert client.get("/api/v1/models").status_code == 401


def test_admin_replaces_dictionary(client, admin_headers, release_package):
    response = upload(client, admin_headers, "pjm", without_gloss(release_package, REMOVED))
    assert response.status_code == 200, response.text
    assert response.json()["num_classes"] == len(PJM_GLOSSES) - 1
    # Strona lekcji od razu dostaje nową listę glos.
    assert classes(client) == PJM_GLOSSES - {REMOVED}


def test_invalid_package_keeps_previous_model(client, admin_headers, release_package):
    wrong_language = upload(client, admin_headers, "asl", release_package)  # pakiet PJM wgrywany jako ASL
    assert wrong_language.status_code == 422
    assert "pjm" in wrong_language.json()["detail"]
    not_zip = upload(client, admin_headers, "pjm", b"not a zip")
    assert not_zip.status_code == 422
    assert classes(client) == PJM_GLOSSES - {REMOVED}
    assert len(client.get("/model-service/api/v1/models/asl/classes").json()) == 32


def test_factory_reset_restores_release_models(client, admin_headers):
    response = client.post("/api/v1/models/factory-reset", headers=admin_headers)
    assert response.status_code == 200, response.text
    assert {row["language"]: row["num_classes"] for row in response.json()} == {"pjm": 7, "asl": 32}
    assert classes(client) == PJM_GLOSSES
