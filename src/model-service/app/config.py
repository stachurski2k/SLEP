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

    # Okno przesuwne strumienia z kamery (app/streaming.py), w sekundach. Wartości dobrane przez
    # `isolated-sign-trainer continuous-eval` na nagraniach ciągłych PJM (najmniejszy WER).
    stream_window_s: float = 1.2
    stream_step_s: float = 0.16
    stream_stability_window: int = 4
    stream_required_votes: int = 3
    stream_min_score: float = 0.85
    stream_min_margin: float = 0.03
    stream_activity_end_s: float = 0.24
    stream_cooldown_s: float = 0.24
    stream_min_hand_ratio: float = 0.6
    stream_assumed_fps: float = 12.5
    # Faza migania: okno działa tylko, gdy uniesiony nadgarstek się rusza (prędkość w szerokościach
    # barków na sekundę, linia spoczynku w szerokościach barków pod barkami).
    stream_phase_open_speed: float = 0.5
    stream_phase_open_s: float = 0.16
    stream_phase_still_speed: float = 0.2
    stream_phase_close_s: float = 0.8
    stream_phase_rest_level: float = 0.8

    max_upload_mb: int = 200
    max_model_mb: int = 200


@lru_cache
def get_settings() -> Settings:
    return Settings()


def window_settings(settings: Settings):
    from app.streaming import WindowSettings

    return WindowSettings(
        window_s=settings.stream_window_s, step_s=settings.stream_step_s,
        stability_window=settings.stream_stability_window, required_votes=settings.stream_required_votes,
        min_score=settings.stream_min_score, min_margin=settings.stream_min_margin,
        activity_end_s=settings.stream_activity_end_s, cooldown_s=settings.stream_cooldown_s,
        min_hand_ratio=settings.stream_min_hand_ratio, assumed_fps=settings.stream_assumed_fps,
        phase_open_speed=settings.stream_phase_open_speed, phase_open_s=settings.stream_phase_open_s,
        phase_still_speed=settings.stream_phase_still_speed, phase_close_s=settings.stream_phase_close_s,
        phase_rest_level=settings.stream_phase_rest_level,
    )
