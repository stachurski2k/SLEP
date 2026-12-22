"""Wyznaczanie punktów charakterystycznych z wideo (MediaPipe Tasks).

Funkcje ``create_landmarkers``, ``extract_landmarks`` i ``process_video`` są przeniesione bez zmian
z research/test_version/DataProcessing/collector.py (jedyna zmiana: ścieżka do modeli MediaPipe jest
argumentem). Ten sam układ 144 wartości tworzy data-collection (eksport ``training``) i model-service.
"""
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("GLOG_minloglevel", "2")

import cv2
import mediapipe as mp
import numpy as np
from tqdm import tqdm

HAND_MODEL_FILE = "hand_landmarker.task"
POSE_MODEL_FILE = "pose_landmarker_full.task"
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
MEDIAPIPE_DIR_CANDIDATES = [
    PACKAGE_ROOT / "data" / "mediapipe",
    PACKAGE_ROOT.parent / "test_version" / "MediapipeModels",
]

BaseOptions = mp.tasks.BaseOptions
RunningMode = mp.tasks.vision.RunningMode
HandLandmarker = mp.tasks.vision.HandLandmarker
HandLandmarkerOptions = mp.tasks.vision.HandLandmarkerOptions
PoseLandmarker = mp.tasks.vision.PoseLandmarker
PoseLandmarkerOptions = mp.tasks.vision.PoseLandmarkerOptions


def find_mediapipe_dir(mediapipe_dir: Path | None = None) -> Path:
    candidates = [Path(mediapipe_dir)] if mediapipe_dir else MEDIAPIPE_DIR_CANDIDATES
    for candidate in candidates:
        if (candidate / HAND_MODEL_FILE).exists() and (candidate / POSE_MODEL_FILE).exists():
            return candidate
    raise FileNotFoundError(
        f"Brak modeli MediaPipe ({HAND_MODEL_FILE}, {POSE_MODEL_FILE}) w: "
        + ", ".join(str(c) for c in candidates)
    )


POSE_KEY_POINTS = [11, 12, 13, 14, 15, 16]
LEFT_WRIST_POSE_INDEX = 15
RIGHT_WRIST_POSE_INDEX = 16
FEATURE_SIZE = 144


def create_landmarkers(mediapipe_dir: Path | None = None):
    mediapipe_dir = find_mediapipe_dir(mediapipe_dir)
    hands_options = HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(mediapipe_dir / HAND_MODEL_FILE)),
        running_mode=RunningMode.VIDEO,
        num_hands=2,
        min_hand_detection_confidence=0.25,
        min_hand_presence_confidence=0.25,
        min_tracking_confidence=0.3,
    )

    pose_options = PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(mediapipe_dir / POSE_MODEL_FILE)),
        running_mode=RunningMode.VIDEO,
        num_poses=1,
        min_pose_detection_confidence=0.5,
        min_pose_presence_confidence=0.5,
        min_tracking_confidence=0.5,
        output_segmentation_masks=False,
    )

    return (
        HandLandmarker.create_from_options(hands_options),
        PoseLandmarker.create_from_options(pose_options),
    )


def landmark_xy_distance(hand_landmarks, pose_landmark) -> float:
    wrist = hand_landmarks[0]
    return float(np.hypot(wrist.x - pose_landmark.x, wrist.y - pose_landmark.y))


def extract_landmarks(hands_result, pose_result) -> np.ndarray:
    features = []
    pose_landmarks = None

    if pose_result.pose_landmarks:
        pose_landmarks = pose_result.pose_landmarks[0]
        for idx in POSE_KEY_POINTS:
            lm = pose_landmarks[idx]
            features.extend([lm.x, lm.y, lm.z])
    else:
        features.extend([np.nan] * 18)

    left_hand = None
    right_hand = None
    detected_hands = []

    for hand_landmarks, handedness in zip(
        hands_result.hand_landmarks,
        hands_result.handedness,
    ):
        label = handedness[0].category_name
        coords = np.array(
            [[lm.x, lm.y, lm.z] for lm in hand_landmarks],
            dtype=np.float32,
        ).flatten()
        detected_hands.append((hand_landmarks, label, coords))

    if pose_landmarks and len(detected_hands) == 1:
        hand_landmarks, _, coords = detected_hands[0]
        left_dist = landmark_xy_distance(
            hand_landmarks,
            pose_landmarks[LEFT_WRIST_POSE_INDEX],
        )
        right_dist = landmark_xy_distance(
            hand_landmarks,
            pose_landmarks[RIGHT_WRIST_POSE_INDEX],
        )

        if left_dist <= right_dist:
            left_hand = coords
        else:
            right_hand = coords

    elif pose_landmarks and len(detected_hands) == 2:
        first_hand, _, first_coords = detected_hands[0]
        second_hand, _, second_coords = detected_hands[1]

        direct_distance = (
            landmark_xy_distance(first_hand, pose_landmarks[LEFT_WRIST_POSE_INDEX])
            + landmark_xy_distance(second_hand, pose_landmarks[RIGHT_WRIST_POSE_INDEX])
        )
        swapped_distance = (
            landmark_xy_distance(first_hand, pose_landmarks[RIGHT_WRIST_POSE_INDEX])
            + landmark_xy_distance(second_hand, pose_landmarks[LEFT_WRIST_POSE_INDEX])
        )

        if direct_distance <= swapped_distance:
            left_hand = first_coords
            right_hand = second_coords
        else:
            left_hand = second_coords
            right_hand = first_coords

    else:
        for _, label, coords in detected_hands:
            if label == "Right":
                left_hand = coords
            else:
                right_hand = coords

    features.extend(left_hand if left_hand is not None else [np.nan] * 63)
    features.extend(right_hand if right_hand is not None else [np.nan] * 63)

    if len(features) != FEATURE_SIZE:
        raise ValueError(f"Invalid feature vector size: {len(features)}")

    return np.array(features, dtype=np.float32)


def process_video(video_path: Path, hands, pose, timestamp_offset_ms: int):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return None, timestamp_offset_ms

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    frame_index = 0
    sequence = []

    try:
        while cap.isOpened():
            ret, frame = cap.read()
            if not ret:
                break

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            timestamp_ms = timestamp_offset_ms + int(frame_index * 1000 / fps)

            hands_result = hands.detect_for_video(image, timestamp_ms)
            pose_result = pose.detect_for_video(image, timestamp_ms)

            sequence.append(extract_landmarks(hands_result, pose_result))
            frame_index += 1
    finally:
        cap.release()

    next_timestamp_offset_ms = timestamp_offset_ms + int((frame_index + 1) * 1000 / fps)

    if not sequence:
        return None, next_timestamp_offset_ms

    return np.array(sequence, dtype=np.float32), next_timestamp_offset_ms


# --- Ekstrakcja wielu filmów w procesach ---------------------------------------------------
# Każdy film dostaje świeżą parę landmarkerów. W test_version/collector.py para w procesie roboczym
# była używana dla kolejnych filmów, a w trybie VIDEO stan śledzenia przechodzi z poprzedniego filmu,
# więc wynik zależał od kolejności zadań i liczby procesów. Tu każdy film daje zawsze ten sam wynik.
_mediapipe_dir = None


def _init_worker(mediapipe_dir):
    global _mediapipe_dir
    _mediapipe_dir = mediapipe_dir


def _process_video_task(video_path: Path, output_path: Path):
    hands, pose = create_landmarkers(_mediapipe_dir)
    try:
        sequence, _ = process_video(video_path, hands, pose, 0)
    finally:
        hands.close()
        pose.close()
    if sequence is None:
        return False
    output_path.parent.mkdir(parents=True, exist_ok=True)
    np.save(output_path, sequence)
    return True


def extract_directory(videos_dir: Path, output_dir: Path, mediapipe_dir: Path | None = None,
                      workers: int | None = None) -> int:
    """Katalog ``<glosa>/*.mp4`` -> ``<output_dir>/<glosa>/<nazwa>.npy`` (surowe punkty, bez przetwarzania)."""
    videos_dir, output_dir = Path(videos_dir), Path(output_dir)
    mediapipe_dir = find_mediapipe_dir(mediapipe_dir)
    tasks = [
        (video, output_dir / video.parent.name / f"{video.stem}.npy")
        for gesture_dir in sorted(d for d in videos_dir.iterdir() if d.is_dir())
        for video in sorted(gesture_dir.glob("*.mp4"))
    ]
    if not tasks:
        raise FileNotFoundError(f"Brak plików <glosa>/*.mp4 w {videos_dir}")
    done = 0
    with ProcessPoolExecutor(max_workers=workers or os.cpu_count() or 1, initializer=_init_worker,
                             initargs=(mediapipe_dir,)) as executor:
        futures = {executor.submit(_process_video_task, v, o): v for v, o in tasks}
        for future in tqdm(as_completed(futures), total=len(futures), desc="ekstrakcja"):
            try:
                ok = future.result()
            except Exception as exc:  # jeden zły film nie przerywa całości (jak collector.py)
                tqdm.write(f"błąd: {futures[future]}: {exc}")
                continue
            if ok:
                done += 1
            else:
                tqdm.write(f"pusty lub nieczytelny film: {futures[future]}")
    return done
