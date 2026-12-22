"""Test z kamerą w przeglądarce (Gradio): kamera laptopa, rozpoznawanie na serwerze.

Odpowiada trybowi diagnostycznemu research/test_version/Recognition/live_recognition.py
(``run_live_recognition(is_diagnostic=True)``): program losuje kolejność glos, osoba pokazuje każdą
glosę, a rozpoznawanie decyduje segmentacja po pauzie albo okno przesuwne. Różnice:
- obraz przychodzi z przeglądarki (strumień klatek przez WebSocket), więc działa przez tunel SSH:
  ``ssh -L 7860:localhost:7860 serwer`` i ``http://localhost:7860`` na laptopie;
- każda próba trafia od razu do CSV, razem z czasami: MediaPipe na klatkę i decyzja rozpoznawania;
- narzędzie jest jednoosobowe (jedna sesja testu naraz).
"""
import csv
import random
import threading
import time
from pathlib import Path

import gradio as gr
import mediapipe as mp
import numpy as np
import torch

from isolated_sign_trainer.landmarks import create_landmarkers, extract_landmarks
from isolated_sign_trainer.recognition import (
    SEGMENTER_PARAMS,
    SLIDING_PARAMS,
    GestureSegmenter,
    SlidingWindowRecognizer,
    load_package,
)

CSV_FIELDS = [
    "session", "trial", "signer", "mode", "true_label", "predicted_label", "correct", "score", "margin",
    "decision_ms", "mediapipe_ms_mean", "frames_in_trial", "trial_seconds", "client_fps",
]


class LiveSession:
    def __init__(self, package: Path, out_dir: Path, thresholds: str = "auto"):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.bundle, self.index, self.db_labels, self.id_to_label, index_kind = load_package(package, self.device)
        self.package = package
        self.out_dir = out_dir
        self.custom_database = (index_kind if thresholds == "auto" else thresholds) == "custom"
        self.lock = threading.Lock()
        self.reset_state()

    def reset_state(self):
        self.running = False
        self.trials: list[str] = []
        self.trial_idx = 0
        self.results: list[dict] = []
        self.last_prediction = "-"
        self.csv_path: Path | None = None

    def start(self, mode: str, labels: list[str], repeats: int, shuffle: bool, signer: str):
        self.stop()
        with self.lock:
            self.reset_state()
            pool = labels or [str(label) for label in self.id_to_label]
            self.trials = [label for label in pool for _ in range(int(repeats))]
            if shuffle:
                random.shuffle(self.trials)
            self.mode = mode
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

    def stop(self):
        with self.lock:
            self.running = False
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
        }
        self.results.append(row)
        with open(self.csv_path, "a", newline="") as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writerow(row)
        self.last_prediction = row["predicted_label"]
        self.trial_idx += 1
        self._start_trial()
        if self.trial_idx >= len(self.trials):
            self.running = False

    def process(self, frame: np.ndarray):
        with self.lock:
            if not self.running or frame is None:
                return
            now = time.monotonic()
            timestamp_ms = max(int((now - self.t0) * 1000), self.last_ts + 1)  # MediaPipe wymaga rosnących czasów
            self.last_ts = timestamp_ms
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame[:, :, :3]))
            t = time.perf_counter()
            hand_result = self.hands.detect_for_video(image, timestamp_ms)
            pose_result = self.pose.detect_for_video(image, timestamp_ms)
            feature_vector = extract_landmarks(hand_result, pose_result)
            self.mediapipe_ms.append((time.perf_counter() - t) * 1000)
            self.frame_times.append(now)
            self.hand_detected = bool(hand_result.hand_landmarks)

            t = time.perf_counter()
            result = self.recognizer.update(feature_vector, self.hand_detected)
            decision_ms = (time.perf_counter() - t) * 1000
            if result is not None:
                self._record(result, decision_ms)

    def status_markdown(self) -> str:
        if not self.trials:
            return "Wybierz ustawienia i kliknij **Start**."
        done = self.trial_idx >= len(self.trials)
        correct = sum(r["correct"] for r in self.results)
        summary = f"Wynik: **{correct}/{len(self.results)}**" if self.results else ""
        if done:
            return f"### Koniec testu\n{summary}  \nCSV: `{self.csv_path}`"
        state = self.recognizer.status if self.running else "zatrzymany"
        hand = "tak" if getattr(self, "hand_detected", False) else "nie"
        return (f"## Pokaż: {self.trials[self.trial_idx]}\n"
                f"Próba {self.trial_idx + 1}/{len(self.trials)} · stan: `{state}` · dłoń: {hand} · "
                f"ostatni wynik: **{self.last_prediction}**  \n{summary}")

    def table(self):
        return [[r["trial"], r["true_label"], r["predicted_label"], r["score"], r["margin"], r["decision_ms"]]
                for r in reversed(self.results)]


def build_app(session: LiveSession) -> gr.Blocks:
    labels = [str(label) for label in session.id_to_label]
    with gr.Blocks(title="Test rozpoznawania z kamerą") as app:
        gr.Markdown(f"Model: `{session.package}` · glos w słowniku: {len(labels)} · urządzenie: {session.device} · "
                    f"progi okna przesuwnego: {'własna baza' if session.custom_database else 'baza podstawowa'}  \n"
                    "Parametry rozpoznawania są w klatkach (jak w test_version przy ok. 30 kl./s); "
                    "rzeczywiste tempo klatek z przeglądarki zapisuje się w CSV (`client_fps`).")
        with gr.Row():
            with gr.Column(scale=1):
                mode = gr.Radio(["segmentacja", "okno przesuwne"], value="segmentacja", label="Tryb")
                chosen = gr.Dropdown(labels, multiselect=True, label="Glosy (puste = wszystkie)")
                repeats = gr.Number(3, precision=0, minimum=1, label="Powtórzeń każdej glosy")
                shuffle = gr.Checkbox(True, label="Losowa kolejność")
                signer = gr.Textbox(label="Osoba migająca (zapisywana w CSV)")
                with gr.Row():
                    start = gr.Button("Start", variant="primary")
                    skip = gr.Button("Pomiń próbę")
                    stop = gr.Button("Stop")
            with gr.Column(scale=2):
                status = gr.Markdown(session.status_markdown())
                camera = gr.Image(sources=["webcam"], streaming=True, type="numpy", label="Kamera",
                                  webcam_options=gr.WebcamOptions(
                                      mirror=False,  # jak kamera cv2 w test_version (obraz nieodbity)
                                      constraints={"video": {"width": {"ideal": 1280}, "height": {"ideal": 720},
                                                             "frameRate": {"ideal": 30}}},
                                  ))
        results = gr.Dataframe(headers=["Próba", "Glosa", "Wynik", "score", "margin", "decyzja [ms]"],
                               label="Próby (najnowsze na górze)")

        def on_frame(frame):
            session.process(frame)
            return session.status_markdown(), session.table()

        def on_start(m, c, r, s, who):
            session.start(m, c, r, s, who)
            return session.status_markdown(), session.table()

        def on_skip():
            session.skip()
            return session.status_markdown(), session.table()

        def on_stop():
            session.stop()
            return session.status_markdown(), session.table()

        camera.stream(on_frame, inputs=camera, outputs=[status, results], stream_every=0.04,
                      concurrency_limit=1, time_limit=3600, show_progress="hidden")
        start.click(on_start, [mode, chosen, repeats, shuffle, signer], [status, results])
        skip.click(on_skip, None, [status, results])
        stop.click(on_stop, None, [status, results])
    return app


def run(package: str, port: int = 7860, out_dir: str = "runs/live", thresholds: str = "auto"):
    session = LiveSession(Path(package), Path(out_dir), thresholds)
    build_app(session).launch(server_name="127.0.0.1", server_port=port)
