import os

# Must be set before mediapipe is imported anywhere (via app.inference / app.landmarks).
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("ABSL_LOGGING_MIN_LEVEL", "2")

import asyncio
import json
import logging
import math
import secrets
import time
from contextlib import suppress
import cv2
import mediapipe as mp
import numpy as np
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.config import Settings, get_settings, window_settings
from app.inference import InferenceService, ModelBundle, NoGestureDetectedError, PoolExhaustedError
from app.landmarks import create_landmarkers, extract_landmarks
from app.registry import (
    InvalidPackageError,
    ModelMissingError,
    ModelRegistry,
    ReleaseDownloadError,
    UnknownLanguageError,
)
from app.streaming import SlidingWindowSession

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

try:
    from absl import logging as absl_logging

    absl_logging.set_verbosity(absl_logging.ERROR)
except ImportError:
    pass

ALLOWED_CONTENT_TYPES = {"video/mp4", "video/quicktime", "video/x-msvideo", "video/webm"}
ALLOWED_ORIGINS = [
    "https://localhost:3443",
    "https://127.0.0.1:3443",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]

class PredictionResponse(BaseModel):
    label: str
    score: float
    margin: float | None  # None, gdy słownik ma jedną glosę (brak innej glosy do porównania)


def finite_or_none(value: float) -> float | None:
    # JSON nie ma nieskończoności: json.dumps wypisałby "Infinity", którego JSON.parse w przeglądarce nie przyjmie.
    return value if math.isfinite(value) else None


class HealthResponse(BaseModel):
    status: str
    device: str
    languages: list[str]  # języki z wczytanym modelem


class ModelStatus(BaseModel):
    language: str
    loaded: bool
    num_classes: int
    faiss_size: int
    manifest: dict | None  # manifest pakietu: źródło enkodera i słownika, glosy, data publikacji


def validate_mediapipe_artifacts(settings: Settings) -> None:
    missing_paths = [str(path) for path in (settings.hand_model_path, settings.pose_model_path) if not path.is_file()]
    if missing_paths:
        formatted_paths = "\n".join(f"- {path}" for path in missing_paths)
        raise RuntimeError(
            "MediaPipe models are missing:\n"
            f"{formatted_paths}\n"
            "Run `uv run scripts/fetch_artifacts.py` from src/model-service and restart the service."
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    validate_mediapipe_artifacts(settings)
    registry = ModelRegistry(settings.models_dir, settings.languages, settings.device, settings.release_url)
    if registry.is_empty():
        await asyncio.to_thread(registry.bootstrap)
    await asyncio.to_thread(registry.load_all)
    app.state.registry = registry
    app.state.inference_service = InferenceService.from_settings(settings)
    app.state.settings = settings
    try:
        yield
    finally:
        app.state.inference_service.close()


app = FastAPI(
    title="Gesture Recognition Model Service",
    description="Predicts a gesture class from an uploaded video via a trained sequence encoder + FAISS lookup.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_inference_service(request: Request) -> InferenceService:
    return request.app.state.inference_service


def get_registry(request: Request) -> ModelRegistry:
    return request.app.state.registry


def get_model(registry: ModelRegistry, language: str | None) -> ModelBundle:
    """Model for the language from the query string; 400 when it is missing or has no model."""
    try:
        return registry.get(language)
    except (UnknownLanguageError, ModelMissingError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def require_admin_token(request: Request) -> None:
    """Writes need `Authorization: Bearer <MODEL_SERVICE_ADMIN_TOKEN>`; an empty token disables them."""
    expected = request.app.state.settings.admin_token
    if not expected:
        raise HTTPException(status_code=403, detail="Zapis modeli jest wyłączony: brak MODEL_SERVICE_ADMIN_TOKEN.")
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(status_code=403, detail="Nieprawidłowy token administratora model-service.")


@app.post("/api/v1/predict", response_model=PredictionResponse)
async def predict(request: Request, language: str | None = None, video: UploadFile = File(...)) -> PredictionResponse:
    model = get_model(get_registry(request), language)
    if video.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail=f"Unsupported content type: {video.content_type}")

    settings = request.app.state.settings
    contents = await video.read()

    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(contents) > max_bytes:
        raise HTTPException(status_code=413, detail=f"Video exceeds {settings.max_upload_mb} MB limit")

    suffix = Path(video.filename or "upload.mp4").suffix or ".mp4"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(contents)
        tmp_path = Path(tmp.name)

    inference_service = get_inference_service(request)
    try:
        result = await asyncio.to_thread(inference_service.predict, tmp_path, model)
    except NoGestureDetectedError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PoolExhaustedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    return PredictionResponse(label=result.label, score=result.score, margin=finite_or_none(result.margin))


def is_allowed_stream_origin(websocket: WebSocket) -> bool:
    """Accept pages served from the same address as the stream, plus the dev origins.

    Browsers do not apply CORS to WebSockets, so a page from another site could open the
    stream unless the origin is checked here. Behind the frontend nginx the page and the
    stream share one address, so its Host header (with port) must match the Origin.
    """
    origin = websocket.headers.get("origin")
    if origin in ALLOWED_ORIGINS:
        return True
    host = websocket.headers.get("host")
    return bool(origin and host) and urlsplit(origin).netloc == host


@app.websocket("/api/v1/frames/stream")
async def receive_frame_stream(websocket: WebSocket) -> None:
    """Analyze browser JPEG frames in an isolated MediaPipe/sliding-window session."""
    if not is_allowed_stream_origin(websocket):
        await websocket.close(code=1008)
        return

    await websocket.accept()
    settings = websocket.app.state.settings
    inference = websocket.app.state.inference_service
    try:
        model = websocket.app.state.registry.get(websocket.query_params.get("language"))
    except (UnknownLanguageError, ModelMissingError) as exc:
        await websocket.send_json({"type": "error", "detail": str(exc)})
        await websocket.close(code=1008, reason=str(exc)[:120])
        return
    hands = pose = session = None
    await websocket.send_json({"type": "ready"})
    sequence = 0

    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                return
            packet = message.get("text")
            if packet:
                try:
                    payload = json.loads(packet)
                except ValueError:
                    await websocket.close(code=1003, reason="Expected JSON test packet")
                    return
                if payload.get("type") == "connection_test":
                    await websocket.send_json({"type": "connection_test_ok", "received": payload.get("payload")})
                    return
                await websocket.close(code=1003, reason="Unsupported text packet")
                return
            frame = message.get("bytes")
            if frame is None:
                continue
            if len(frame) > 512 * 1024:
                await websocket.close(code=1009, reason="Frame exceeds 512 KB")
                return
            if len(frame) < 4 or frame[:2] != b"\xff\xd8" or frame[-2:] != b"\xff\xd9":
                await websocket.close(code=1003, reason="Expected a JPEG frame")
                return

            sequence += 1
            received = time.monotonic()
            if hands is None:
                hands, pose = create_landmarkers(settings.hand_model_path, settings.pose_model_path)
                session = SlidingWindowSession(inference, model, window_settings(settings))
                started = received
                last_timestamp_ms = -1
            bgr = cv2.imdecode(np.frombuffer(frame, dtype=np.uint8), cv2.IMREAD_COLOR)
            if bgr is None:
                await websocket.close(code=1003, reason="Invalid JPEG frame")
                return
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            # Rzeczywisty czas przyjścia klatki: śledzenie MediaPipe i tempo okna przesuwnego.
            timestamp_ms = max(int((received - started) * 1000), last_timestamp_ms + 1)
            last_timestamp_ms = timestamp_ms
            hands_result, pose_result = await asyncio.gather(
                asyncio.to_thread(hands.detect_for_video, image, timestamp_ms),
                asyncio.to_thread(pose.detect_for_video, image, timestamp_ms),
            )
            hand_detected = bool(hands_result.hand_landmarks)
            prediction = None
            try:
                result = await asyncio.to_thread(
                    session.update, extract_landmarks(hands_result, pose_result), hand_detected,
                    received - started,
                )
                if result:
                    prediction = {"label": result.label, "score": result.score, "margin": finite_or_none(result.margin)}
            except NoGestureDetectedError:
                pass
            await websocket.send_json({
                "type": "frame_received",
                "sequence": sequence,
                "hand_detected": hand_detected,
                "prediction": prediction,
            })
    except WebSocketDisconnect:
        pass
    finally:
        if hands is not None:
            with suppress(Exception):
                hands.close()
        if pose is not None:
            with suppress(Exception):
                pose.close()


@app.get("/api/v1/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    registry = get_registry(request)
    return HealthResponse(
        status="ok",
        device=get_inference_service(request).device,
        languages=[row["language"] for row in registry.status() if row["loaded"]],
    )


@app.get("/api/v1/models", response_model=list[ModelStatus])
def list_models(request: Request) -> list[ModelStatus]:
    return [ModelStatus(**row) for row in get_registry(request).status()]


@app.get("/api/v1/models/{language}/classes", response_model=list[str])
def list_classes(request: Request, language: str) -> list[str]:
    return get_model(get_registry(request), language).classes


@app.put("/api/v1/models/{language}", response_model=ModelStatus, dependencies=[Depends(require_admin_token)])
async def replace_model(request: Request, language: str, package: UploadFile = File(...)) -> ModelStatus:
    """Replace the model of a language with a zip from `isolated-sign-trainer publish`."""
    registry = get_registry(request)
    max_bytes = request.app.state.settings.max_model_mb * 1024 * 1024
    data = await package.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"Pakiet przekracza {request.app.state.settings.max_model_mb} MB.")
    try:
        await asyncio.to_thread(registry.replace, language, data)
    except UnknownLanguageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InvalidPackageError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    row = next(row for row in registry.status() if row["language"] == language)
    return ModelStatus(**row)


@app.post("/api/v1/models/factory-reset", response_model=list[ModelStatus],
          dependencies=[Depends(require_admin_token)])
async def factory_reset(request: Request) -> list[ModelStatus]:
    """Replace every model with the packages from the GitHub release; on any error nothing changes."""
    try:
        rows = await asyncio.to_thread(get_registry(request).factory_reset)
    except ReleaseDownloadError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except InvalidPackageError as exc:
        raise HTTPException(status_code=502, detail=f"Pakiet z wydania jest niepoprawny: {exc}") from exc
    return [ModelStatus(**row) for row in rows]


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=5001, reload=True)
