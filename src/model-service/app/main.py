import os

# Must be set before mediapipe is imported anywhere (via app.inference / app.landmarks).
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("ABSL_LOGGING_MIN_LEVEL", "2")

import asyncio
import math
from contextlib import suppress
import cv2
import mediapipe as mp
import numpy as np
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.inference import InferenceService, NoGestureDetectedError, PoolExhaustedError
from app.landmarks import create_landmarkers, extract_landmarks
from app.streaming import SlidingWindowSession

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
    num_classes: int
    faiss_size: int


def validate_model_artifacts(settings: Settings) -> None:
    required_paths = (
        settings.hand_model_path,
        settings.pose_model_path,
        settings.encoder_checkpoint_path,
        settings.train_embeddings_path,
    )
    missing_paths = [str(path) for path in required_paths if not path.is_file()]
    if missing_paths:
        formatted_paths = "\n".join(f"- {path}" for path in missing_paths)
        raise RuntimeError(
            "Required model artifacts are missing:\n"
            f"{formatted_paths}\n"
            "Run `uv run scripts/fetch_artifacts.py` from src/model-service and restart the service."
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    validate_model_artifacts(settings)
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


@app.post("/api/v1/predict", response_model=PredictionResponse)
async def predict(request: Request, video: UploadFile = File(...)) -> PredictionResponse:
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
        result = await asyncio.to_thread(inference_service.predict, tmp_path)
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
                    payload = __import__("json").loads(packet)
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
            if hands is None:
                hands, pose = create_landmarkers(settings.hand_model_path, settings.pose_model_path)
                session = SlidingWindowSession(inference)
            bgr = cv2.imdecode(np.frombuffer(frame, dtype=np.uint8), cv2.IMREAD_COLOR)
            if bgr is None:
                await websocket.close(code=1003, reason="Invalid JPEG frame")
                return
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            timestamp_ms = sequence * 100
            hands_result = await asyncio.to_thread(hands.detect_for_video, image, timestamp_ms)
            pose_result = await asyncio.to_thread(pose.detect_for_video, image, timestamp_ms)
            hand_detected = bool(hands_result.hand_landmarks)
            prediction = None
            try:
                result = await asyncio.to_thread(
                    session.update, extract_landmarks(hands_result, pose_result), hand_detected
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
    inference_service = get_inference_service(request)
    return HealthResponse(
        status="ok",
        device=inference_service.device,
        num_classes=len(inference_service.id_to_label),
        faiss_size=int(inference_service.faiss_index.ntotal),
    )


@app.get("/api/v1/classes", response_model=list[str])
@app.get("/api/v1/poses", response_model=list[str])
def list_classes(request: Request) -> list[str]:
    inference_service = get_inference_service(request)
    return [str(lbl) for lbl in inference_service.id_to_label]


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=5001, reload=True)
