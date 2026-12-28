"""Small model packages built in memory, in the same layout as `isolated-sign-trainer publish`."""
import io
import json
import zipfile

import numpy as np
import pytest
import torch

from app.model import TransformerEncoder


def make_package(language: str, classes: list[str], *, manifest_language: str | None = None,
                 encoder_model: str = "transformer", extra: dict[str, bytes] | None = None,
                 skip: str | None = None) -> bytes:
    config = {"input_dim": 144, "hidden_dim": 16, "num_layers": 1, "dropout": 0.0, "normalize_embeddings": True}
    model = TransformerEncoder(**{k: config[k] for k in ("input_dim", "hidden_dim", "num_layers", "dropout")})
    checkpoint = io.BytesIO()
    torch.save({"config": config, "model_state": model.state_dict(),
                "label_map": {name: i for i, name in enumerate(classes)}}, checkpoint)
    rng = np.random.default_rng(0)
    labels = np.repeat(np.arange(len(classes)), 3)
    embeddings = io.BytesIO()
    np.savez(embeddings, embeddings=rng.normal(size=(len(labels), 64)).astype(np.float32),
             labels=labels, id_to_label=np.array(classes))
    manifest = {"language": manifest_language or language, "encoder_model": encoder_model, "classes": classes}
    files = {
        "manifest.json": json.dumps(manifest).encode(),
        "encoder/best_encoder.pt": checkpoint.getvalue(),
        "embeddings/train_embeddings.npz": embeddings.getvalue(),
        **(extra or {}),
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in files.items():
            if name != skip:
                archive.writestr(name, data)
    return out.getvalue()


@pytest.fixture
def registry(tmp_path):
    from app.registry import ModelRegistry

    return ModelRegistry(tmp_path / "models", ["pjm", "asl"], "cpu", "https://example.invalid/models")
