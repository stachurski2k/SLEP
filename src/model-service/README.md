# model-service

FastAPI service that predicts a gesture class from an uploaded video.

Pipeline: video -> MediaPipe hand/pose landmarks -> preprocessing (interpolate/smooth/normalize/resample to a fixed length) -> sequence encoder forward pass -> FAISS nearest-neighbor lookup against training embeddings -> predicted label.

The encoder is a metric-learning model (no classifier head), so predictions come from nearest-neighbor search against `train_embeddings.npz`, not a softmax.

The service keeps one model per language (`pjm`, `asl`) in `storage/models/<language>/` and every recognition request names the language (`?language=pjm`). A model is the package written by `research/isolated-sign-trainer publish --language <language>`.

## Setup

```bash
uv sync
uv run scripts/fetch_artifacts.py
```

This downloads the MediaPipe models into `storage/mediapipe/` (Google's model CDN).

On the first start, when `storage/models/` has no model, the service downloads `<language>.zip` for every language from the GitHub release `models` (`MODEL_SERVICE_RELEASE_URL`). Later starts use what is on disk.

## Run

```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 5001 --reload
```

On Windows, the service copies the MediaPipe `.task` files to the system temp
directory before loading them. This avoids a MediaPipe native-library issue
with project paths that contain non-ASCII characters.

## Endpoints

- `POST /api/v1/predict?language=<language>` - multipart form upload, field name `video`. Returns `{label, score, margin}`.
- `WS /api/v1/frames/stream?language=<language>` - live JPEG frames, sliding-window recognition.
- `GET /api/v1/models` - per language: `{language, loaded, num_classes, faiss_size, manifest}`.
- `GET /api/v1/models/<language>/classes` - class names of that model.
- `PUT /api/v1/models/<language>` - replace the model (multipart field `package`, the zip from `publish`). Needs `Authorization: Bearer $MODEL_SERVICE_ADMIN_TOKEN`.
- `POST /api/v1/models/factory-reset` - replace all models with the packages from the release. Needs the token.
- `GET /api/v1/health` - `{status, device, languages}`.

A missing `language`, an unknown language or a language without a model gives 400.

```bash
curl -F "video=@sample.mp4" "http://localhost:5001/api/v1/predict?language=pjm"
```

## Using it from the language-learning frontend

The language-learning frontend reaches this service through its nginx under
`/model-service/` (lessons and Playground use the frame stream). Writes to
`/model-service/api/v1/models/` are blocked there; only GET passes. To point the
frontend at another deployment, set `VITE_MODEL_SERVICE_URL`.

## Configuration

Settings (env vars, prefix `MODEL_SERVICE_`, or a `.env` file):

| Variable | Default | Meaning |
|---|---|---|
| `MODEL_SERVICE_DEVICE` | auto (`cuda` if available) | inference device |
| `MODEL_SERVICE_MODELS_DIR` | `storage/models` | one directory per language |
| `MODEL_SERVICE_LANGUAGES` | `["pjm","asl"]` | languages with a model |
| `MODEL_SERVICE_RELEASE_URL` | GitHub release `models` | where `<language>.zip` is downloaded from |
| `MODEL_SERVICE_ADMIN_TOKEN` | empty (writes disabled) | token for replacing models and factory reset |
| `MODEL_SERVICE_MAX_MODEL_MB` | `200` | package size limit |
| `MODEL_SERVICE_LANDMARKER_POOL_SIZE` | `2` | number of MediaPipe hand/pose landmarker pairs kept warm for concurrent requests |
| `MODEL_SERVICE_TARGET_LEN` | `60` | frames the sequence is resampled to before the encoder |
| `MODEL_SERVICE_MIN_GESTURE_FRAMES` | `8` | reject videos with fewer detected frames |
| `MODEL_SERVICE_MAX_UPLOAD_MB` | `200` | upload size limit |

## Notes

- `app/model.py`, `app/landmarks.py` are ported from `research/test_version/` (`Models/Transformer_encoder.py`, `DataProcessing/collector.py`, `DataProcessing/preprocessing.py`) so this service has no runtime dependency on the research project. Keep them in sync if the training pipeline changes (e.g. a different target length or preprocessing step would silently break predictions).
- `HandLandmarker`/`PoseLandmarker` run in `RunningMode.VIDEO`, which requires strictly increasing timestamps per instance and isn't safe to call concurrently on one instance. `app/inference.py`'s `LandmarkerPool` keeps a small pool of instances that requests check out/return, each carrying its own running timestamp offset.

## Tests

```bash
uv run --group dev pytest
```

The tests build small model packages in memory and do not need MediaPipe or the network.
