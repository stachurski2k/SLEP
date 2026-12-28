"""Models per language: loading, replacing and restoring from the GitHub release.

Layout on disk (one model per language):
    storage/models/<language>/manifest.json
    storage/models/<language>/encoder/best_encoder.pt
    storage/models/<language>/embeddings/train_embeddings.npz

A package is the zip written by `isolated-sign-trainer publish --language <language>`. A new package
is unpacked next to the current model and loaded first; only then it replaces the model on disk and
in memory, so a failed upload leaves the previous model working. Open streams keep the model they
started with.
"""
import io
import json
import logging
import shutil
import threading
import uuid
import zipfile
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from app.inference import ModelBundle

logger = logging.getLogger(__name__)

PACKAGE_FILES = ("manifest.json", "encoder/best_encoder.pt", "embeddings/train_embeddings.npz")


class UnknownLanguageError(Exception):
    """The language is not on the configured list."""


class ModelMissingError(Exception):
    """The language is on the list but has no loaded model."""


class InvalidPackageError(Exception):
    """The uploaded zip is not a model package for this language."""


class ReleaseDownloadError(Exception):
    """A package could not be downloaded from the release."""


def unpack_package(data: bytes, language: str, destination: Path) -> dict:
    """Check the zip and unpack it into an empty `destination`; return its manifest."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise InvalidPackageError("Plik nie jest archiwum zip.") from exc
    with archive:
        names = {name for name in archive.namelist() if not name.endswith("/")}
        if names != set(PACKAGE_FILES):
            raise InvalidPackageError(
                f"Pakiet musi zawierać dokładnie: {', '.join(PACKAGE_FILES)}; zawiera: {', '.join(sorted(names))}."
            )
        try:
            manifest = json.loads(archive.read("manifest.json"))
        except ValueError as exc:
            raise InvalidPackageError("manifest.json nie jest poprawnym JSON-em.") from exc
        if manifest.get("language") != language:
            raise InvalidPackageError(
                f"Pakiet jest dla języka {manifest.get('language')!r}, a wgrywany jako {language!r}."
            )
        if manifest.get("encoder_model") != "transformer":
            raise InvalidPackageError("model-service wczytuje tylko enkoder Transformer.")
        # Nazwy plików są stałe (sprawdzone wyżej), więc rozpakowanie nie wyjdzie poza katalog.
        for name in PACKAGE_FILES:
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(name))
    return manifest


class ModelRegistry:
    def __init__(self, root: Path, languages: list[str], device: str, release_url: str):
        self.root = root
        self.languages = list(languages)
        self.device = device
        self.release_url = release_url.rstrip("/")
        self._models: dict[str, ModelBundle] = {}
        self._lock = threading.Lock()  # one replace or reset at a time

    # --- reading ---------------------------------------------------------------

    def get(self, language: str | None) -> ModelBundle:
        if not language:
            raise UnknownLanguageError("Brak parametru language.")
        if language not in self.languages:
            raise UnknownLanguageError(f"Nieznany język {language!r}; dostępne: {', '.join(self.languages)}.")
        model = self._models.get(language)
        if model is None:
            raise ModelMissingError(f"Brak modelu dla języka {language!r}.")
        return model

    def status(self) -> list[dict]:
        rows = []
        for language in self.languages:
            model = self._models.get(language)
            rows.append({
                "language": language,
                "loaded": model is not None,
                "num_classes": len(model.classes) if model else 0,
                "faiss_size": int(model.faiss_index.ntotal) if model else 0,
                "manifest": model.manifest if model else None,
            })
        return rows

    # --- loading ---------------------------------------------------------------

    def load_all(self) -> None:
        """Load every language present on disk; a broken model is logged and skipped."""
        # Leftovers of an upload interrupted by a restart.
        for leftover in list(self.root.glob(".staging-*")) + list(self.root.glob(".old-*")):
            shutil.rmtree(leftover, ignore_errors=True)
        for language in self.languages:
            directory = self.root / language
            if not (directory / "manifest.json").is_file():
                logger.warning("No model for language %s in %s", language, directory)
                continue
            try:
                manifest = json.loads((directory / "manifest.json").read_text())
                self._models[language] = ModelBundle.load(directory, manifest, self.device)
                logger.info("Loaded model for %s (%d classes)", language, len(self._models[language].classes))
            except Exception:
                logger.exception("Could not load the model for %s", language)

    def is_empty(self) -> bool:
        return not any((self.root / language / "manifest.json").is_file() for language in self.languages)

    def _stage(self, language: str, data: bytes) -> tuple[Path, ModelBundle]:
        """Unpack and load a package into a staging directory next to the models."""
        self.root.mkdir(parents=True, exist_ok=True)
        staging = self.root / f".staging-{language}-{uuid.uuid4().hex[:8]}"
        staging.mkdir()
        try:
            manifest = unpack_package(data, language, staging)
            try:
                model = ModelBundle.load(staging, manifest, self.device)
            except Exception as exc:
                raise InvalidPackageError(f"Nie udało się wczytać modelu: {exc}") from exc
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        return staging, model

    def _install(self, language: str, staging: Path, model: ModelBundle) -> None:
        target = self.root / language
        old = self.root / f".old-{language}-{uuid.uuid4().hex[:8]}"
        if target.exists():
            target.rename(old)
        staging.rename(target)
        self._models[language] = model
        shutil.rmtree(old, ignore_errors=True)

    def replace(self, language: str, data: bytes) -> dict:
        if language not in self.languages:
            raise UnknownLanguageError(f"Nieznany język {language!r}; dostępne: {', '.join(self.languages)}.")
        with self._lock:
            staging, model = self._stage(language, data)
            self._install(language, staging, model)
        logger.info("Replaced the model for %s", language)
        return model.manifest

    # --- release -----------------------------------------------------------------

    def download(self, language: str) -> bytes:
        url = f"{self.release_url}/{language}.zip"
        try:
            with urlopen(url, timeout=60) as response:
                return response.read()
        except (URLError, TimeoutError) as exc:
            raise ReleaseDownloadError(f"Nie udało się pobrać {url}: {exc}") from exc

    def factory_reset(self) -> list[dict]:
        """Replace every model with the release; if anything fails, nothing changes."""
        with self._lock:
            staged: list[tuple[str, Path, ModelBundle]] = []
            try:
                for language in self.languages:
                    staging, model = self._stage(language, self.download(language))
                    staged.append((language, staging, model))
            except Exception:
                for _, staging, _ in staged:
                    shutil.rmtree(staging, ignore_errors=True)
                raise
            for language, staging, model in staged:
                self._install(language, staging, model)
        logger.info("Restored all models from %s", self.release_url)
        return self.status()

    def bootstrap(self) -> None:
        """First start: download what the release has; a missing language is logged, not fatal."""
        with self._lock:
            for language in self.languages:
                try:
                    staging, model = self._stage(language, self.download(language))
                except (ReleaseDownloadError, InvalidPackageError) as exc:
                    logger.error("Bootstrap of %s failed: %s", language, exc)
                    continue
                self._install(language, staging, model)
                logger.info("Downloaded the model for %s", language)
