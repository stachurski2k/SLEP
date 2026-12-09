import logging
import math
from contextlib import ExitStack

import imageio
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Landmarks are computed like in the training (research/test_version/DataProcessing/collector.py)
# and in the live recognition (src/model-service/app/landmarks.py): separate hand and pose models
# in video mode, with the same thresholds and the same assignment of the hands to the body sides.
# Keep the three in step.
# ---------------------------------------------------------------------------
NUM_POSE_LANDMARKS = 33
NUM_HAND_LANDMARKS = 21  # per hand (left and right are stored separately)

# ---------------------------------------------------------------------------
# Per-frame row layout (all values are float32, order: x, y, z per landmark)
#
#   Columns 0   – 98   : POSE (33 landmarks × 3)
#   Columns 99  – 161  : LEFT HAND (21 landmarks × 3), the person's left hand
#   Columns 162 – 224  : RIGHT HAND (21 landmarks × 3)
#
#   Total columns: 225. A part not detected in a frame is NaN.
# ---------------------------------------------------------------------------

# Slice helpers for extracting individual components from a loaded .npy array
POSE_SLICE       = slice(0,   99)   # landmarks[:, POSE_SLICE]       → (F, 99)
LEFT_HAND_SLICE  = slice(99,  162)  # landmarks[:, LEFT_HAND_SLICE]  → (F, 63)
RIGHT_HAND_SLICE = slice(162, 225)  # landmarks[:, RIGHT_HAND_SLICE] → (F, 63)

LANDMARK_ROW_SIZE = (NUM_POSE_LANDMARKS + NUM_HAND_LANDMARKS * 2) * 3

# Files extracted before the face mesh was dropped: pose 0–98, face 99–1532 (478 × 3), then the
# hands 1533–1658. Read through to_current_layout until their landmarks are recomputed.
LEGACY_LANDMARK_ROW_SIZE = 1659
LEGACY_FACE_SLICE = slice(99, 1533)


def to_current_layout(landmarks: np.ndarray) -> np.ndarray:
    """The landmarks in the current row layout (drops the face columns of legacy files)."""
    if landmarks.shape[1] == LANDMARK_ROW_SIZE:
        return landmarks
    if landmarks.shape[1] == LEGACY_LANDMARK_ROW_SIZE:
        return np.concatenate(
            [landmarks[:, :LEGACY_FACE_SLICE.start], landmarks[:, LEGACY_FACE_SLICE.stop:]], axis=1
        )
    raise ValueError(f"Unknown landmark row size {landmarks.shape[1]}")


# Training features (research/test_version): pose points 11–16 (shoulders, elbows, wrists), then
# the left and the right hand; 144 columns.
TRAINING_POSE_POINTS = slice(11 * 3, 17 * 3)
TRAINING_FEATURE_SIZE = 144


def to_training_features(landmarks: np.ndarray) -> np.ndarray:
    """The landmarks of a clip as the training reads them: (frames, 144) float32, NaN when missing.

    Files from the former holistic extraction stored missing parts as zeros; those become NaN too.
    """
    current = to_current_layout(landmarks)
    features = np.concatenate(
        [current[:, TRAINING_POSE_POINTS], current[:, LEFT_HAND_SLICE], current[:, RIGHT_HAND_SLICE]], axis=1
    ).astype(np.float32)
    points = features.reshape(len(features), -1, 3)
    points[(points == 0).all(axis=2)] = np.nan
    return features


FFMPEG_PASSTHROUGH = ["-fps_mode", "passthrough"]


MODELS_DIR = "/app/models"
POSE_LEFT_WRIST = 15
POSE_RIGHT_WRIST = 16
DEFAULT_FPS = 30.0
MAX_TIMESTAMP_FPS = 240


def _coords(landmarks) -> np.ndarray:
    return np.array([[lm.x, lm.y, lm.z] for lm in landmarks], dtype=np.float32).flatten()


def _wrist_distance(hand_landmarks, pose_landmark) -> float:
    wrist = hand_landmarks[0]
    return float(np.hypot(wrist.x - pose_landmark.x, wrist.y - pose_landmark.y))


def assign_hands(hands_result, pose_landmarks) -> tuple:
    """The person's left and right hand (landmarks or None), as in the training.

    With a body, a hand goes to the nearer wrist (two hands: the pairing with the smaller total
    distance). Without one, the handedness label decides; the hand model assumes a mirrored
    image, so its "Right" is the person's left hand.
    """
    hands = list(zip(hands_result.hand_landmarks, hands_result.handedness))
    if pose_landmarks and len(hands) == 1:
        hand = hands[0][0]
        left = _wrist_distance(hand, pose_landmarks[POSE_LEFT_WRIST])
        right = _wrist_distance(hand, pose_landmarks[POSE_RIGHT_WRIST])
        return (hand, None) if left <= right else (None, hand)
    if pose_landmarks and len(hands) == 2:
        first, second = hands[0][0], hands[1][0]
        direct = (_wrist_distance(first, pose_landmarks[POSE_LEFT_WRIST])
                  + _wrist_distance(second, pose_landmarks[POSE_RIGHT_WRIST]))
        swapped = (_wrist_distance(first, pose_landmarks[POSE_RIGHT_WRIST])
                   + _wrist_distance(second, pose_landmarks[POSE_LEFT_WRIST]))
        return (first, second) if direct <= swapped else (second, first)
    left = right = None
    for hand, handedness in hands:
        if handedness[0].category_name == "Right":
            left = hand
        else:
            right = hand
    return left, right


def landmark_row(hands_result, pose_result) -> np.ndarray:
    """One frame in the stored layout (225 values), NaN for the parts not detected."""
    pose_landmarks = pose_result.pose_landmarks[0] if pose_result.pose_landmarks else None
    left, right = assign_hands(hands_result, pose_landmarks)
    parts = [(pose_landmarks, NUM_POSE_LANDMARKS), (left, NUM_HAND_LANDMARKS), (right, NUM_HAND_LANDMARKS)]
    return np.concatenate([
        _coords(landmarks) if landmarks else np.full(count * 3, np.nan, dtype=np.float32)
        for landmarks, count in parts
    ])


class LandmarkExtractionService:
    def __init__(self, models_dir: str = MODELS_DIR):
        self.hand_model_path = f"{models_dir}/hand_landmarker.task"
        self.pose_model_path = f"{models_dir}/pose_landmarker_full.task"

    def _create_landmarkers(self):
        hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=self.hand_model_path),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.25,
            min_hand_presence_confidence=0.25,
            min_tracking_confidence=0.3,
        ))
        pose = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=self.pose_model_path),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
            min_pose_detection_confidence=0.5,
            min_pose_presence_confidence=0.5,
            min_tracking_confidence=0.5,
            output_segmentation_masks=False,
        ))
        return hands, pose

    def read_timing(self, video_path: str) -> tuple[float, float]:
        """Return the frame rate and duration in seconds stored in the container (0 when unknown)."""
        with imageio.get_reader(video_path) as reader:
            meta = reader.get_meta_data()
        fps = meta.get("fps") or 0
        duration = meta.get("duration") or 0
        if not math.isfinite(duration):
            duration = 0
        return float(fps), float(duration)

    def extract_from_video(self, video_path: str) -> np.ndarray:
        """
        Process a video file and return a NumPy array of landmarks.
        Shape: (num_frames, LANDMARK_ROW_SIZE)
        """
        container_fps, _ = self.read_timing(video_path)
        # Video mode tracks the landmarks between frames and needs increasing timestamps. Like the
        # training: frame i at i / fps, with 30 fps when the container rate is implausible (browser
        # recordings report their 1 ms timebase).
        fps = container_fps if 0 < container_fps <= MAX_TIMESTAMP_FPS else DEFAULT_FPS
        all_frames_data = []

        with ExitStack() as stack:
            hands, pose = self._create_landmarkers()
            stack.enter_context(hands)
            stack.enter_context(pose)
            # Decode the frames as stored. Without passthrough ffmpeg resamples to a constant rate:
            # browser recordings (webm, 1 ms timebase) come out at 1000 fps with duplicated frames.
            reader = stack.enter_context(
                imageio.get_reader(video_path, "ffmpeg", output_params=FFMPEG_PASSTHROUGH)
            )

            for frame_idx, frame in enumerate(reader):
                mp_frame = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(frame))
                timestamp_ms = int(frame_idx * 1000 / fps)
                all_frames_data.append(landmark_row(
                    hands.detect_for_video(mp_frame, timestamp_ms),
                    pose.detect_for_video(mp_frame, timestamp_ms),
                ))

                if frame_idx % 50 == 0:
                    logger.info(f"Processed {frame_idx} frames")

        return np.array(all_frames_data, dtype=np.float32).reshape(-1, LANDMARK_ROW_SIZE)
