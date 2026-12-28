import pytest

from app.registry import (
    InvalidPackageError,
    ModelMissingError,
    ModelRegistry,
    ReleaseDownloadError,
    UnknownLanguageError,
)
from tests.conftest import make_package


def test_replace_loads_and_writes_to_disk(registry):
    registry.replace("pjm", make_package("pjm", ["a", "b"]))
    assert registry.get("pjm").classes == ["a", "b"]
    assert (registry.root / "pjm" / "encoder" / "best_encoder.pt").is_file()

    fresh = ModelRegistry(registry.root, ["pjm", "asl"], "cpu", registry.release_url)
    fresh.load_all()
    assert fresh.get("pjm").classes == ["a", "b"]
    with pytest.raises(ModelMissingError):
        fresh.get("asl")


def test_bad_package_keeps_previous_model(registry):
    registry.replace("pjm", make_package("pjm", ["a", "b"]))
    bad = [
        make_package("pjm", ["c"], manifest_language="asl"),
        make_package("pjm", ["c"], encoder_model="lstm"),
        make_package("pjm", ["c"], extra={"../evil.txt": b"x"}),
        make_package("pjm", ["c"], skip="embeddings/train_embeddings.npz"),
        b"not a zip",
    ]
    for data in bad:
        with pytest.raises(InvalidPackageError):
            registry.replace("pjm", data)
    assert registry.get("pjm").classes == ["a", "b"]
    assert sorted(p.name for p in registry.root.iterdir()) == ["pjm"]


def test_unknown_or_missing_language(registry):
    for language in (None, "", "bsl"):
        with pytest.raises(UnknownLanguageError):
            registry.get(language)
    with pytest.raises(UnknownLanguageError):
        registry.replace("bsl", make_package("bsl", ["a"]))


def test_factory_reset_is_all_or_nothing(registry, monkeypatch):
    registry.replace("pjm", make_package("pjm", ["old"]))

    def download_without_asl(language):
        if language == "asl":
            raise ReleaseDownloadError("offline")
        return make_package(language, ["new"])

    monkeypatch.setattr(registry, "download", download_without_asl)
    with pytest.raises(ReleaseDownloadError):
        registry.factory_reset()
    assert registry.get("pjm").classes == ["old"]
    assert sorted(p.name for p in registry.root.iterdir()) == ["pjm"]

    monkeypatch.setattr(registry, "download", lambda language: make_package(language, [f"{language}-1"]))
    registry.factory_reset()
    assert registry.get("pjm").classes == ["pjm-1"]
    assert registry.get("asl").classes == ["asl-1"]


def test_bootstrap_installs_what_it_can(registry, monkeypatch):
    def download_only_pjm(language):
        if language == "asl":
            raise ReleaseDownloadError("offline")
        return make_package(language, ["a"])

    assert registry.is_empty()
    monkeypatch.setattr(registry, "download", download_only_pjm)
    registry.bootstrap()
    assert not registry.is_empty()
    assert registry.get("pjm").classes == ["a"]
    with pytest.raises(ModelMissingError):
        registry.get("asl")
