from functools import lru_cache
from pathlib import Path

import torch
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STORAGE_DIR = PROJECT_ROOT / "storage"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MODEL_SERVICE_", env_file=".env", extra="ignore")

    hand_model_path: Path = STORAGE_DIR / "mediapipe" / "hand_landmarker.task"
    pose_model_path: Path = STORAGE_DIR / "mediapipe" / "pose_landmarker_full.task"
    # Jeden model na język: storage/models/<język>/ (pakiet z `isolated-sign-trainer publish`).
    models_dir: Path = STORAGE_DIR / "models"
    languages: list[str] = ["pjm", "asl"]
    # Przy pierwszym starcie (pusty models_dir) i przy przywracaniu ustawień fabrycznych
    # pobierane są <release_url>/<język>.zip.
    release_url: str = "https://github.com/stachurski2k/SLEP/releases/download/models"
    # Wgrywanie modeli i przywracanie ustawień fabrycznych; pusty token wyłącza oba.
    admin_token: str = ""

    device: str = Field(default_factory=lambda: "cuda" if torch.cuda.is_available() else "cpu")

    landmarker_pool_size: int = 2
    landmarker_checkout_timeout_seconds: float = 30.0

    target_len: int = 60
    min_gesture_frames: int = 8

    max_upload_mb: int = 200
    max_model_mb: int = 200


@lru_cache
def get_settings() -> Settings:
    return Settings()
