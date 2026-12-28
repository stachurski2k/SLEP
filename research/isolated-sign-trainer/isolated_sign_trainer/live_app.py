"""Test z kamerą w przeglądarce: kamera laptopa, rozpoznawanie na serwerze (FastAPI + WebSocket).

Odpowiada trybowi diagnostycznemu research/test_version/Recognition/live_recognition.py
(``run_live_recognition(is_diagnostic=True)``): program losuje kolejność glos, osoba pokazuje każdą
glosę, a rozpoznawanie decyduje segmentacja po pauzie albo okno przesuwne. Różnice:
- obraz przychodzi z przeglądarki (``live_page.html``) przez WebSocket, więc działa przez tunel SSH:
  ``ssh -L 7860:localhost:7860 serwer`` i ``http://localhost:7860`` na laptopie;
- przeglądarka wysyła klatki jako JPEG i kolejną dopiero po odpowiedzi na poprzednią, więc bufory sieci się
  nie zapychają; serwer odpowiada od razu po odebraniu klatki, a analizę robi osobny wątek, który bierze zawsze
  najnowszą klatkę i pomija starsze (liczba pominiętych trafia do CSV); dłonie i poza są wykrywane równolegle;
- odpowiedź zawiera punkty MediaPipe ostatniej przeanalizowanej klatki, które strona rysuje nad obrazem,
  oraz stan testu; czas od wysłania klatki do odpowiedzi (RTT) strona pokazuje i odsyła, a CSV zapisuje
  jego średnią w próbie;
- każda próba trafia od razu do CSV, razem z czasami: MediaPipe na klatkę i decyzja rozpoznawania;
- narzędzie jest jednoosobowe (jedna sesja testu naraz).
"""
import asyncio
import csv
import json
import random
import struct
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
import torch
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from isolated_sign_trainer.landmarks import create_landmarkers, extract_landmarks
from isolated_sign_trainer.recognition import (
    SEGMENTER_PARAMS,
    SLIDING_PARAMS,
    GestureSegmenter,
    SlidingWindowRecognizer,
    load_package,
)

PAGE = Path(__file__).with_name("live_page.html")
POSE_POINTS = range(11, 17)  # ramiona, łokcie, nadgarstki; na stronie mają indeksy 0–5

CSV_FIELDS = [
    "session", "trial", "signer", "mode", "true_label", "predicted_label", "correct", "score", "margin",
    "decision_ms", "mediapipe_ms_mean", "frames_in_trial", "trial_seconds", "client_fps",
    "frames_skipped", "rtt_ms_mean",
]


def landmark_points(hand_result, pose_result) -> dict:
    """Współrzędne 0–1 do narysowania w przeglądarce (ok. 1 kB na klatkę)."""
    def xy(lm):
        return [round(lm.x, 3), round(lm.y, 3)]

    hands = [{"name": handedness[0].category_name, "pts": [xy(lm) for lm in hand]}
             for hand, handedness in zip(hand_result.hand_landmarks or [], hand_result.handedness or [])]
    pose = [xy(pose_result.pose_landmarks[0][i]) for i in POSE_POINTS] if pose_result.pose_landmarks else []
    return {"hands": hands, "pose": pose}


class LiveSession:
    def __init__(self, package: Path, out_dir: Path, thresholds: str = "auto"):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.bundle, self.index, self.db_labels, self.id_to_label, index_kind = load_package(package, self.device)
        self.labels = [str(label) for label in self.id_to_label]
        self.package = package
        self.out_dir = out_dir
        self.custom_database = (index_kind if thresholds == "auto" else thresholds) == "custom"
        self.lock = threading.Lock()
        # Najnowsza klatka z przeglądarki; starsze, nieprzeanalizowane, są nadpisywane (bez kolejki).
        self.frame_lock = threading.Lock()
        self.frame_ready = threading.Event()
        self.latest_frame: np.ndarray | None = None
        self.detector = ThreadPoolExecutor(max_workers=1)  # dłonie w tle, poza w wątku analizy
        self.reset_state()
        threading.Thread(target=self._worker, daemon=True).start()

    def reset_state(self):
        self.running = False
        self.trials: list[str] = []
        self.trial_idx = 0
        self.results: list[dict] = []
        self.last_prediction = "-"
        self.csv_path: Path | None = None
        self.points: dict | None = None
        self.frame_size = "-"
        self.hands_seen = 0
        self.pose_seen = False
        self.state = "zatrzymany"
        self._start_trial()

    def start(self, mode: str, labels: list[str], repeats: int, shuffle: bool, signer: str):
        self.stop()
        with self.lock:
            self.reset_state()
            pool = [label for label in labels if label in self.labels] or self.labels
            self.trials = [label for label in pool for _ in range(max(1, int(repeats)))]
            if shuffle:
                random.shuffle(self.trials)
            self.mode = "okno przesuwne" if mode == "okno przesuwne" else "segmentacja"
            self.signer = signer.strip() or "-"
            self.session_id = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
            self.out_dir.mkdir(parents=True, exist_ok=True)
            self.csv_path = self.out_dir / f"live-{self.session_id}.csv"
            with open(self.csv_path, "w", newline="") as f:
                csv.DictWriter(f, fieldnames=CSV_FIELDS).writeheader()
            self.hands, self.pose = create_landmarkers()
            self.recognizer = self._new_recognizer()
            self.t0 = time.monotonic()
            self.last_ts = -1
            self._start_trial()
            self.running = True

    def _new_recognizer(self):
        common = dict(encoder_bundle=self.bundle, faiss_index=self.index, train_labels=self.db_labels,
                      id_to_label=self.id_to_label, device=self.device)
        if self.mode == "segmentacja":
            return GestureSegmenter(**common, **SEGMENTER_PARAMS, top_k=1)
        return SlidingWindowRecognizer(**common, **SLIDING_PARAMS, top_k=5, is_custom_database=self.custom_database)

    def _start_trial(self):
        self.trial_started = time.monotonic()
        self.frame_times: list[float] = []
        self.mediapipe_ms: list[float] = []
        self.rtt_ms: list[float] = []
        with self.frame_lock:
            self.frames_skipped = 0

    def stop(self):
        with self.lock:
            self.running = False
            self.points = None
            if hasattr(self, "hands"):
                self.hands.close()
                self.pose.close()
                del self.hands, self.pose

    def skip(self):
        with self.lock:
            if self.running and self.trial_idx < len(self.trials):
                self._record(None, 0.0)
                self.recognizer = self._new_recognizer()  # niedokończony gest nie przechodzi na kolejną próbę

    def _record(self, result, decision_ms):
        frames = len(self.frame_times)
        span = (self.frame_times[-1] - self.frame_times[0]) if frames > 1 else 0.0
        row = {
            "session": self.session_id,
            "trial": self.trial_idx + 1,
            "signer": self.signer,
            "mode": self.mode,
            "true_label": self.trials[self.trial_idx],
            "predicted_label": result.label if result else "(pominięta)",
            "correct": bool(result and result.label == self.trials[self.trial_idx]),
            "score": round(result.score, 4) if result else "",
            "margin": round(result.margin, 4) if result and np.isfinite(result.margin) else "",
            "decision_ms": round(decision_ms, 2),
            "mediapipe_ms_mean": round(float(np.mean(self.mediapipe_ms)), 2) if self.mediapipe_ms else "",
            "frames_in_trial": frames,
            "trial_seconds": round(time.monotonic() - self.trial_started, 2),
            "client_fps": round((frames - 1) / span, 1) if span > 0 else "",
            "frames_skipped": self.frames_skipped,
            "rtt_ms_mean": round(float(np.mean(self.rtt_ms)), 1) if self.rtt_ms else "",
        }
        self.results.append(row)
        with open(self.csv_path, "a", newline="") as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writerow(row)
        self.last_prediction = row["predicted_label"]
        self.trial_idx += 1
        self._start_trial()
        if self.trial_idx >= len(self.trials):
            self.running = False

    def submit(self, frame: np.ndarray, rtt_ms: float | None = None):
        """Wywoływane dla każdej klatki z przeglądarki; zapisuje ją i od razu wraca."""
        with self.frame_lock:
            if self.latest_frame is not None:
                self.frames_skipped += 1  # poprzednia nie zdążyła być przeanalizowana
            self.latest_frame = frame
            if rtt_ms and self.running:
                self.rtt_ms.append(rtt_ms)
            self.frame_ready.set()

    def _worker(self):
        while True:
            self.frame_ready.wait()
            with self.frame_lock:
                frame = self.latest_frame
                self.latest_frame = None
                self.frame_ready.clear()
            try:
                self.process(frame)
            except Exception:
                traceback.print_exc()

    def process(self, frame: np.ndarray):
        with self.lock:
            if not self.running or frame is None:
                return
            now = time.monotonic()
            timestamp_ms = max(int((now - self.t0) * 1000), self.last_ts + 1)  # MediaPipe wymaga rosnących czasów
            self.last_ts = timestamp_ms
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame))
            t = time.perf_counter()
            hand_future = self.detector.submit(self.hands.detect_for_video, image, timestamp_ms)
            pose_result = self.pose.detect_for_video(image, timestamp_ms)
            hand_result = hand_future.result()
            feature_vector = extract_landmarks(hand_result, pose_result)
            self.mediapipe_ms.append((time.perf_counter() - t) * 1000)
            self.frame_times.append(now)
            hand_detected = bool(hand_result.hand_landmarks)
            self.frame_size = f"{frame.shape[1]}×{frame.shape[0]}"
            self.hands_seen = len(hand_result.hand_landmarks or [])
            self.pose_seen = bool(pose_result.pose_landmarks)
            self.points = landmark_points(hand_result, pose_result)

            t = time.perf_counter()
            result = self.recognizer.update(feature_vector, hand_detected)
            decision_ms = (time.perf_counter() - t) * 1000
            self.state = str(self.recognizer.status)
            if result is not None:
                self._record(result, decision_ms)

    def status(self) -> dict:
        done = bool(self.trials) and self.trial_idx >= len(self.trials)
        return {
            "running": self.running,
            "done": done,
            "target": self.trials[self.trial_idx] if self.trials and not done else None,
            "trial": min(self.trial_idx + 1, len(self.trials)),
            "trials": len(self.trials),
            "state": self.state if self.running else "zatrzymany",
            "last_prediction": self.last_prediction,
            "correct": sum(r["correct"] for r in self.results),
            "recorded": len(self.results),
            "frame_size": self.frame_size,
            "hands": self.hands_seen,
            "pose": self.pose_seen,
            "csv": str(self.csv_path) if self.csv_path else None,
        }

    def rows(self) -> list[dict]:
        keys = ("trial", "true_label", "predicted_label", "correct", "score", "margin", "decision_ms", "rtt_ms_mean")
        return [{k: r[k] for k in keys} for r in reversed(self.results)]


def decode_jpeg(data: bytes) -> np.ndarray | None:
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    return None if image is None else cv2.cvtColor(image, cv2.COLOR_BGR2RGB)


def build_app(session: LiveSession) -> FastAPI:
    app = FastAPI(title="Test rozpoznawania z kamerą")

    @app.get("/")
    def page():
        return FileResponse(PAGE)

    @app.get("/config")
    def config():
        return {"package": str(session.package), "labels": session.labels, "device": session.device,
                "thresholds": "własna baza" if session.custom_database else "baza podstawowa"}

    @app.websocket("/ws")
    async def frames(websocket: WebSocket):
        await websocket.accept()
        sent_rows = -1
        try:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    # 4 bajty: RTT poprzedniej klatki w ms (float32, little-endian), dalej JPEG.
                    data = message["bytes"]
                    rtt_ms = struct.unpack("<f", data[:4])[0]
                    frame = await asyncio.to_thread(decode_jpeg, data[4:])
                    if frame is not None:
                        session.submit(frame, rtt_ms)
                else:
                    command = json.loads(message["text"])
                    if command.get("type") == "start":
                        await asyncio.to_thread(session.start, command.get("mode", "segmentacja"),
                                                command.get("labels") or [], command.get("repeats", 3),
                                                bool(command.get("shuffle", True)), command.get("signer", ""))
                    elif command.get("type") == "skip":
                        session.skip()
                    elif command.get("type") == "stop":
                        session.stop()
                # "ack" mówi stronie, czy to odpowiedź na klatkę (może wysłać następną), czy na polecenie.
                reply = {"type": "state", "ack": "frame" if message.get("bytes") is not None else "command",
                         "status": session.status(), "points": session.points}
                if len(session.results) != sent_rows:
                    sent_rows = len(session.results)
                    reply["rows"] = session.rows()
                await websocket.send_json(reply)
        except WebSocketDisconnect:
            pass

    return app


def run(package: str, port: int = 7860, out_dir: str = "runs/live", thresholds: str = "auto"):
    import uvicorn

    session = LiveSession(Path(package), Path(out_dir), thresholds)
    print(f"Test z kamerą: http://localhost:{port} (na laptopie: ssh -L {port}:localhost:{port} <serwer>)")
    uvicorn.run(build_app(session), host="127.0.0.1", port=port, log_level="warning")
