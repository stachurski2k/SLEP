import mimetypes
import os
import secrets
from collections.abc import Callable
from dataclasses import dataclass
import re
import logging
import asyncio
import numpy as np
from botocore.exceptions import ClientError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.crud.dataset import DatasetCrud
from app.crud.export_dataset_job import ExportDatasetJobCrud
from app.crud.gesture_class import GestureClassCrud
from app.crud.gesture_type import GestureTypeCrud
from app.crud.import_dataset_job import ImportDatasetJobCrud
from app.crud.import_video_job import ImportVideoJobCrud
from app.crud.landmark_job import LandmarkJobCrud
from app.models.export_dataset_job import ExportDatasetJobStatusEnum, ExportFormatEnum
from app.models.import_dataset_job import ImportDatasetJobStatusEnum
from app.models.import_video_job import ImportVideoJobStatusEnum
from app.models.landmark_job import LandmarkJobStatusEnum
from app.workers.celery_app import celery_app
from app.services.s3 import S3Service, build_upload_key
from app.services.dataset_archive import DatasetArchiveError, extract_video, open_archive, read_archive
from app.services.landmark_extraction import LandmarkExtractionService, to_current_layout, to_training_features
from app.services.video_normalization import VideoNormalizationError, normalize_video
from app.db.database import AsyncSessionLocal
from app.crud.video import VideoCrud
from app.core.config import config

logger = logging.getLogger(__name__)


RETRY_COUNTDOWN_SECONDS = 5

_loop: asyncio.AbstractEventLoop | None = None


def run_async(coro):
    """Run a coroutine on one event loop kept for the whole worker process.

    The async engine pools asyncpg connections bound to the loop that opened them, so every
    task in a process must reuse the same loop (asyncio.run would break pooled connections).
    """
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop.run_until_complete(coro)


class PermanentTaskError(Exception):
    """A failure that retrying cannot fix (missing job, empty video, nothing to export)."""


def is_permanent_error(exc: Exception) -> bool:
    # A video ffmpeg cannot convert will not convert on a retry either, nor a malformed archive.
    if isinstance(exc, (PermanentTaskError, VideoNormalizationError, DatasetArchiveError)):
        return True
    # Missing foreign keys (deleted dataset, gesture class, ...) will not appear on a retry either.
    if isinstance(exc, IntegrityError):
        return True
    # Neither will a missing S3 object.
    if isinstance(exc, ClientError):
        return exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey"}
    return False


def set_import_job_status(job_id: int, status: ImportVideoJobStatusEnum, error_message: str | None = None):
    async def _update():
        async with AsyncSessionLocal() as session:
            await ImportVideoJobCrud(session).update_status(job_id, status, error_message=error_message)
            await session.commit()

    run_async(_update())


async def ensure_dataset_exists(session, dataset_id: int | None) -> None:
    """An import into a dataset deleted in the meantime cannot succeed, not even on a retry."""
    if dataset_id is not None and not await DatasetCrud(session).read(dataset_id):
        raise PermanentTaskError(f"Dataset {dataset_id} was deleted")


def remove_unused_upload(s3_service: S3Service, key: str, import_job_id: int | None = None) -> None:
    """Remove a file of a failed import: the landmarks it uploaded or the source video.

    The file is kept when a record uses it (e.g. an earlier import of the same video) or, with
    import_job_id, when another import that has not failed still needs it.
    """
    async def _unused():
        async with AsyncSessionLocal() as session:
            if not await VideoCrud(session).unused_files([key]):
                return False
            if import_job_id is not None:
                return not await ImportVideoJobCrud(session).is_file_used_by_other_jobs(
                    key, import_job_id
                )
            return True

    try:
        if run_async(_unused()):
            s3_service.delete(key)
            logger.info(f"Rolled back upload {key}")
    except Exception as exc:
        logger.warning(f"Could not roll back upload {key}: {exc}")


def set_export_job_status(job_id: int, status: ExportDatasetJobStatusEnum, error_message: str | None = None):
    async def _update():
        async with AsyncSessionLocal() as session:
            await ExportDatasetJobCrud(session).update_status(job_id, status, error_message=error_message)
            await session.commit()

    run_async(_update())


def is_final_attempt(task, exc: Exception) -> bool:
    """Whether this failure ends the task: it cannot be fixed by a retry, or no retries are left."""
    return is_permanent_error(exc) or task.request.retries >= task.max_retries


def retry_or_fail(task, exc: Exception, set_status, in_queue_status, error_status):
    """Record the failure on the job, then retry the task or give up.

    Transient failures put the job back `in_queue` (with the last error as a note) and retry;
    permanent failures and the last attempt end with status `error`.
    """
    attempt = task.request.retries + 1
    is_final = is_final_attempt(task, exc)
    try:
        if is_final:
            set_status(error_status, str(exc))
        else:
            set_status(in_queue_status, f"Attempt {attempt} failed, retrying: {exc}")
    except Exception as status_exc:
        logger.error(f"Failed to update status of job {task.request.id}: {status_exc}")

    if is_final:
        raise exc
    raise task.retry(exc=exc, countdown=RETRY_COUNTDOWN_SECONDS)


def frame_at(timestamps: np.ndarray, seconds: float) -> int:
    """The frame shown at `seconds`: the last one starting at or before it (tolerating float error)."""
    return max(int(np.searchsorted(timestamps, seconds + 1e-6, side="right")) - 1, 0)


def clamp_frame_range(start_frame: int, end_frame: int, frame_count: int) -> tuple[int, int]:
    last_frame = frame_count - 1
    start_frame = min(max(start_frame, 0), last_frame)
    return start_frame, min(max(end_frame, start_frame), last_frame)


def seconds_to_frame_range(
    start_seconds: float | None,
    end_seconds: float | None,
    timestamps: np.ndarray,
) -> tuple[int, int]:
    """Map a [start, end) time range to inclusive frame indices: the frames shown in it."""
    start_frame = frame_at(timestamps, start_seconds) if start_seconds is not None else 0
    end_frame = (
        int(np.searchsorted(timestamps, end_seconds - 1e-6, side="left")) - 1
        if end_seconds is not None else len(timestamps) - 1
    )
    return clamp_frame_range(start_frame, end_frame, len(timestamps))


def remap_frame_range(
    start_frame: int,
    end_frame: int,
    old_time: Callable[[int], float] | None,
    timestamps: np.ndarray,
) -> tuple[int, int]:
    """The frames of the new landmarks shown at the moments the old frames started.

    old_time gives the start of an old frame (its stored frame time, or i / fps for landmarks
    computed before frame times were stored, as the editor placed them); without it the frames
    are only clamped.
    """
    if old_time is not None:
        start_frame = frame_at(timestamps, old_time(start_frame))
        end_frame = frame_at(timestamps, old_time(end_frame))
    return clamp_frame_range(start_frame, end_frame, len(timestamps))


@dataclass
class ComputedLandmarks:
    # The video the landmarks belong to: the normalized copy, or the source when it already was one.
    video_key: str
    npy_key: str
    timestamps_key: str
    # Seconds at which each landmark row (frame) is shown.
    timestamps: np.ndarray
    fps: float
    length_seconds: float
    # Bytes in S3 of the video and of the landmark files (.npy and frame times together).
    video_size_bytes: int
    landmarks_size_bytes: int

    @property
    def frame_count(self) -> int:
        return len(self.timestamps)

    def uploaded_keys(self, source_key: str) -> list[str]:
        """The files this computation added to S3 (to remove when saving its result fails)."""
        keys = [self.npy_key, self.timestamps_key]
        return [self.video_key] + keys if self.video_key != source_key else keys


def compute_landmarks(s3_service: S3Service, source_key: str, normalize: bool) -> ComputedLandmarks:
    """Download the video, normalize it if asked, extract its landmarks and upload the results.

    Shared by the import and the recomputation of an existing video. Every file gets a new key
    (a random token), so nothing the video still uses is overwritten; the caller removes the
    uploads when saving its record fails (uploaded_keys) and the replaced files after the commit.
    """
    stem = os.path.splitext(source_key)[0]
    base_name = os.path.basename(stem)
    token = secrets.token_hex(4)
    local_source = os.path.join(config.tmp_dir, f"{token}_{os.path.basename(source_key)}")
    # A name of its own: the source may be an .mp4 too, and ffmpeg cannot write over its input.
    local_video = (
        os.path.join(config.tmp_dir, f"{token}_{base_name}_normalized.mp4") if normalize else local_source
    )
    npy_key = f"{base_name}_{token}_landmarks.npy"
    timestamps_key = f"{base_name}_{token}_timestamps.npy"
    local_npy = os.path.join(config.tmp_dir, npy_key)
    local_timestamps = os.path.join(config.tmp_dir, timestamps_key)
    video_key = f"{stem}_{token}.mp4" if normalize else source_key
    uploaded: list[str] = []

    try:
        s3_service.download(source_key, local_source)
        if normalize:
            logger.info(f"{source_key}: normalizing...")
            normalize_video(local_source, local_video)

        logger.info(f"{source_key}: extracting landmarks...")
        extracted = LandmarkExtractionService().extract_from_video(local_video)
        frame_count = len(extracted.timestamps)
        if frame_count == 0:
            raise PermanentTaskError("Video contains no frames")
        logger.info(
            f"{source_key}: {frame_count} frames, {extracted.fps:.2f} fps on average, "
            f"{extracted.length_seconds:.2f} s"
        )

        np.save(local_npy, extracted.landmarks)
        np.save(local_timestamps, extracted.timestamps)
        if normalize:
            s3_service.upload(local_video, video_key, content_type="video/mp4")
            uploaded.append(video_key)
        s3_service.upload(local_npy, npy_key)
        uploaded.append(npy_key)
        s3_service.upload(local_timestamps, timestamps_key)
        uploaded.append(timestamps_key)
        logger.info(f"{source_key}: uploaded {video_key}, {npy_key} and {timestamps_key}")
        return ComputedLandmarks(
            video_key=video_key,
            npy_key=npy_key,
            timestamps_key=timestamps_key,
            timestamps=extracted.timestamps,
            fps=extracted.fps,
            length_seconds=extracted.length_seconds,
            video_size_bytes=os.path.getsize(local_video),
            landmarks_size_bytes=os.path.getsize(local_npy) + os.path.getsize(local_timestamps),
        )
    except Exception:
        for key in uploaded:
            remove_unused_upload(s3_service, key)
        raise
    finally:
        for path in {local_source, local_video, local_npy, local_timestamps}:
            if os.path.exists(path):
                os.remove(path)


@celery_app.task(bind=True, max_retries=3)
def process_video(self, job_id: int):
    s3_service = None
    video_job = None

    try:
        logger.info(f"Starting task for video {job_id}")
        s3_service = S3Service()

        async def _get_video_job():
            async with AsyncSessionLocal() as session:
                crud = ImportVideoJobCrud(session)
                video_job = await crud.read(job_id)
                if not video_job:
                    raise PermanentTaskError(f"Video job {job_id} not found")
                return video_job

        async def _check_dataset():
            async with AsyncSessionLocal() as session:
                await ensure_dataset_exists(session, video_job.dataset_id)

        video_job = run_async(_get_video_job())
        # Checked before the expensive landmark extraction (once the job is known, so a failure
        # still removes its uploaded file).
        run_async(_check_dataset())
        set_import_job_status(job_id, ImportVideoJobStatusEnum.processing)
        computed = compute_landmarks(s3_service, video_job.video_filepath, normalize=True)

        async def _save_video():
            async with AsyncSessionLocal() as session:
                try:
                    # The dataset may have been deleted during the extraction.
                    await ensure_dataset_exists(session, video_job.dataset_id)
                    crud = VideoCrud(session)
                    video = await crud.create(
                        video_job.video_name,
                        computed.video_key,
                        video_job.video_description,
                        computed.fps,
                        computed.length_seconds,
                        video_job.dataset_id,
                        created_by_id=video_job.created_by_id,
                        size_bytes=computed.video_size_bytes,
                        normalized=True,
                    )
                    await crud.add_landmark(
                        video.id,
                        computed.npy_key,
                        size_bytes=computed.landmarks_size_bytes,
                        timestamps_filepath=computed.timestamps_key,
                    )
                    if video_job.gesture_class_id is not None and video_job.gesture_type_id is not None:
                        start_frame, end_frame = seconds_to_frame_range(
                            video_job.clip_start_seconds, video_job.clip_end_seconds,
                            computed.timestamps,
                        )
                        await crud.add_clip(
                            video.id,
                            start_frame,
                            end_frame,
                            video_job.gesture_class_id,
                            video_job.gesture_type_id,
                            owner_id=video_job.created_by_id,
                        )
                        logger.info(f"Video {job_id}: Created clip frames {start_frame}-{end_frame}")
                    await ImportVideoJobCrud(session).update_status(
                        job_id, ImportVideoJobStatusEnum.done, video_id=video.id
                    )
                    await session.commit()
                except Exception as e:
                    await session.rollback()
                    raise e

        try:
            run_async(_save_video())
        except Exception:
            # The database changes were rolled back; roll back the uploads too. A retry makes them again.
            for key in computed.uploaded_keys(video_job.video_filepath):
                remove_unused_upload(s3_service, key)
            raise

        # The video keeps its normalized copy; the upload goes unless another pending import reads it.
        remove_unused_upload(s3_service, video_job.video_filepath, import_job_id=job_id)
        return computed.npy_key

    except Exception as exc:
        logger.error(f"Error processing video {job_id}: {exc}")
        if is_final_attempt(self, exc) and s3_service and video_job:
            # No video will be created from this upload, so nothing would ever reference it.
            remove_unused_upload(s3_service, video_job.video_filepath, import_job_id=job_id)
        retry_or_fail(
            self,
            exc,
            lambda status, message: set_import_job_status(job_id, status, error_message=message),
            ImportVideoJobStatusEnum.in_queue,
            ImportVideoJobStatusEnum.error,
        )


def set_landmark_job_status(job_id: int, status: LandmarkJobStatusEnum, error_message: str | None = None):
    async def _update():
        async with AsyncSessionLocal() as session:
            await LandmarkJobCrud(session).update_status(job_id, status, error_message=error_message)
            await session.commit()

    run_async(_update())


def old_frame_time(s3_service: S3Service, video) -> Callable[[int], float] | None:
    """When the current landmark frame i was shown: its stored frame time, else i / fps.

    None when neither is known (only clamps the clips). Frames past the stored times keep the
    spacing of the last frame.
    """
    landmark = video.landmarks[0] if video.landmarks else None
    if landmark and landmark.timestamps_filepath:
        local_path = os.path.join(config.tmp_dir, f"{secrets.token_hex(4)}_old_timestamps.npy")
        try:
            s3_service.download(landmark.timestamps_filepath, local_path)
            timestamps = np.load(local_path)
        finally:
            if os.path.exists(local_path):
                os.remove(local_path)
        if len(timestamps):
            step = float(timestamps[-1] - timestamps[-2]) if len(timestamps) > 1 else 0.0
            last = len(timestamps) - 1
            return lambda i: float(timestamps[i]) if i <= last else float(timestamps[last]) + (i - last) * step
    if video.fps > 0:
        return lambda i: i / video.fps
    return None


@celery_app.task(bind=True, max_retries=3)
def recompute_landmarks(self, job_id: int):
    """Compute the landmarks of an existing video again and swap them in.

    A video not normalized yet (imported before normalization) is converted first and its new
    file replaces the source. The new landmarks, frame times, frame rate and length replace the
    old ones in one transaction, with the clips moved to the frames shown at the same moments;
    the replaced files are removed after the commit.
    """
    s3_service = None

    try:
        logger.info(f"Starting landmark recomputation {job_id}")
        s3_service = S3Service()

        async def _read_video():
            async with AsyncSessionLocal() as session:
                job = await LandmarkJobCrud(session).read(job_id)
                if not job:
                    raise PermanentTaskError(f"Landmark job {job_id} not found")
                video = await VideoCrud(session).read(job.video_id)
                if not video:
                    raise PermanentTaskError(f"Video {job.video_id} was deleted")
                return video

        video = run_async(_read_video())
        set_landmark_job_status(job_id, LandmarkJobStatusEnum.processing)
        old_time = old_frame_time(s3_service, video)
        computed = compute_landmarks(s3_service, video.filepath, normalize=not video.normalized)

        async def _swap():
            async with AsyncSessionLocal() as session:
                try:
                    crud = VideoCrud(session)
                    # Locked so clip edits and deletes wait for the swap (and see the new rate).
                    locked = await crud.lock(video.id)
                    if not locked:
                        raise PermanentTaskError(f"Video {video.id} was deleted")
                    old_keys = await crud.replace_landmark_file(
                        video.id,
                        computed.npy_key,
                        computed.landmarks_size_bytes,
                        timestamps_filepath=computed.timestamps_key,
                    )
                    await crud.rescale_clips(
                        video.id,
                        lambda start, end: remap_frame_range(start, end, old_time, computed.timestamps),
                    )
                    if locked.filepath != computed.video_key:
                        old_keys.append(locked.filepath)
                    locked.filepath = computed.video_key
                    locked.normalized = True
                    locked.fps = computed.fps
                    locked.total_length_seconds = computed.length_seconds
                    # Also fills the size of videos imported before sizes were stored.
                    locked.size_bytes = computed.video_size_bytes
                    await LandmarkJobCrud(session).update_status(job_id, LandmarkJobStatusEnum.done)
                    await session.commit()
                    return old_keys
                except Exception:
                    await session.rollback()
                    raise

        try:
            old_keys = run_async(_swap())
        except Exception:
            for key in computed.uploaded_keys(video.filepath):
                remove_unused_upload(s3_service, key)
            raise

        # After the commit; kept when another video imported from the same source still uses it.
        for key in old_keys:
            remove_unused_upload(s3_service, key)
        return computed.npy_key

    except Exception as exc:
        logger.error(f"Error recomputing landmarks {job_id}: {exc}")
        retry_or_fail(
            self,
            exc,
            lambda status, message: set_landmark_job_status(job_id, status, error_message=message),
            LandmarkJobStatusEnum.in_queue,
            LandmarkJobStatusEnum.error,
        )


_UNSAFE_PATH_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


TRAINING_FEATURES_DIR = "Features"


def class_folder_name(gesture_class) -> str:
    """Folder for a class's clips in the export zip: its name, made safe as a path segment."""
    name = _UNSAFE_PATH_CHARS.sub("_", gesture_class.name).strip().strip(".")
    return name or f"class_{gesture_class.id}"


def video_frame_times(s3_service: S3Service, video, landmark, frame_count: int, temp_dir: str):
    """Seconds at which each landmark row of the video is shown: the stored frame times, else
    i / fps for landmarks computed before those were stored; None when neither is known."""
    if landmark.timestamps_filepath:
        local_path = os.path.join(temp_dir, f"video_{video.id}_timestamps.npy")
        s3_service.download(landmark.timestamps_filepath, local_path)
        try:
            return np.load(local_path)
        finally:
            os.remove(local_path)
    if video.fps > 0:
        return np.arange(frame_count) / video.fps
    return None


@celery_app.task(bind=True, max_retries=3)
def export_dataset_task(self, job_id: int):
    import zipfile
    import tempfile
    import shutil
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    
    from app.crud.exported_dataset import ExportedDatasetCrud
    from app.models.video import Video
    from app.models.clip import Clip

    local_zip_path = None
    temp_dir = None

    try:
        logger.info(f"Starting export dataset task for job {job_id}")
        s3_service = S3Service()

        # 1. Fetch export job and dataset details from DB
        async def _get_job_and_dataset():
            async with AsyncSessionLocal() as session:
                job_crud = ExportDatasetJobCrud(session)
                job = await job_crud.read(job_id)
                if not job:
                    raise PermanentTaskError(f"Export job {job_id} not found")
                
                # Update status to processing
                await job_crud.update_status(job_id, ExportDatasetJobStatusEnum.processing)
                await session.commit()
                
                # Fetch dataset
                dataset_crud = DatasetCrud(session)
                dataset = await dataset_crud.read(job.original_dataset_id)
                if not dataset:
                    raise PermanentTaskError(f"Dataset {job.original_dataset_id} not found")
                
                # Fetch all videos in dataset with landmarks and clips
                query = (
                    select(Video)
                    .options(
                        selectinload(Video.landmarks),
                        selectinload(Video.clips).selectinload(Clip.gesture_class)
                    )
                    .where(Video.dataset_id == dataset.id)
                )
                result = await session.execute(query)
                videos = result.scalars().all()
                
                return job, dataset, list(videos)

        job, dataset, videos = run_async(_get_job_and_dataset())

        # Create temporary directory for landmarks inside config.tmp_dir
        os.makedirs(config.tmp_dir, exist_ok=True)
        temp_dir = tempfile.mkdtemp(dir=config.tmp_dir)
        exported_clips_count = 0
        video_count = len(videos)

        for video in videos:
            if not video.landmarks:
                logger.warning(f"Video {video.id} has no landmarks associated, skipping.")
                continue
            
            # Download landmarks .npy from S3
            landmark_record = video.landmarks[0]
            s3_key = landmark_record.filepath
            
            # Temporary path for video landmark file
            local_npy_temp_path = os.path.join(temp_dir, f"video_{video.id}_raw.npy")
            try:
                s3_service.download(s3_key, local_npy_temp_path)
                # Load with memory mapping to avoid high RAM usage
                landmarks_array = np.load(local_npy_temp_path, mmap_mode='r')
                frame_times = (
                    video_frame_times(s3_service, video, landmark_record, len(landmarks_array), temp_dir)
                    if job.format == ExportFormatEnum.raw else None
                )
                
                # Slice and save each clip
                if video.clips:
                    for clip in video.clips:
                        start = clip.start_frame_index
                        end = clip.end_frame_index
                        
                        # Bound checking
                        if start < 0:
                            start = 0
                        if end >= len(landmarks_array):
                            end = len(landmarks_array) - 1
                        
                        # Force in-memory array copy to release the memmap handle after slicing;
                        # files from before the face mesh was dropped get the same columns.
                        clip_frames = landmarks_array[start : end + 1]
                        if job.format == ExportFormatEnum.training:
                            # research/test_version reads Features/<class>/*.npy (144 columns).
                            clip_landmarks = to_training_features(clip_frames)
                            class_dir = os.path.join(
                                temp_dir, TRAINING_FEATURES_DIR, class_folder_name(clip.gesture_class)
                            )
                        else:
                            clip_landmarks = np.array(to_current_layout(clip_frames))
                            class_dir = os.path.join(temp_dir, class_folder_name(clip.gesture_class))
                        os.makedirs(class_dir, exist_ok=True)
                        clip_filepath = os.path.join(class_dir, f"{video.id}_{clip.id}.npy")
                        np.save(clip_filepath, clip_landmarks)
                        if frame_times is not None:
                            # When each frame of the clip is shown, in seconds of the video.
                            np.save(
                                os.path.join(class_dir, f"{video.id}_{clip.id}_timestamps.npy"),
                                frame_times[start : end + 1],
                            )
                        exported_clips_count += 1
                else:
                    logger.info(f"Video {video.id} has no clips. Skipping exporting as no gesture label is present.")
                
                # Release memory mapped file handle explicitly
                if hasattr(landmarks_array, '_mmap') and landmarks_array._mmap is not None:
                    landmarks_array._mmap.close()
                del landmarks_array
            except Exception as e:
                logger.error(f"Failed to process landmarks for video {video.id}: {e}")
            finally:
                if os.path.exists(local_npy_temp_path):
                    try:
                        os.remove(local_npy_temp_path)
                    except Exception as e:
                        logger.warning(f"Could not remove temporary file {local_npy_temp_path}: {e}")

        if exported_clips_count == 0:
            raise PermanentTaskError("No clips were exported. The dataset is empty or videos have no clips.")

        # Zip the directory
        zip_filename = f"dataset_{dataset.id}_export_{job_id}_{job.format.value}.zip"
        local_zip_path = os.path.join(config.tmp_dir, zip_filename)
        
        with zipfile.ZipFile(local_zip_path, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for root, dirs, files in os.walk(temp_dir):
                for file in files:
                    if file.endswith('.npy') and not file.endswith('_raw.npy'):
                        file_path = os.path.join(root, file)
                        # Keep the class folder: [Features/]<class name>/<video>_<clip>.npy
                        zip_file.write(file_path, arcname=os.path.relpath(file_path, temp_dir))

        # Upload zip to S3
        s3_zip_key = f"exports/{zip_filename}"
        s3_service.upload(local_zip_path, s3_zip_key, content_type="application/zip")
        zip_size_bytes = os.path.getsize(local_zip_path)

        # Save exported dataset and update job status
        async def _save_export_results():
            async with AsyncSessionLocal() as session:
                exported_crud = ExportedDatasetCrud(session)
                exported_record = await exported_crud.create(
                    filepath=s3_zip_key,
                    size_bytes=zip_size_bytes,
                    videos_count=video_count,
                    original_dataset_id=dataset.id,
                    original_dataset_name=dataset.name,
                    original_dataset_description=dataset.description,
                    created_by_id=job.created_by.id if job.created_by else None,
                )
                
                job_crud = ExportDatasetJobCrud(session)
                await job_crud.update_status(
                    job_id=job_id,
                    status=ExportDatasetJobStatusEnum.done,
                    exported_dataset_id=exported_record.id
                )
                await session.commit()

        run_async(_save_export_results())
        logger.info(f"Export job {job_id} finished successfully. Exported {exported_clips_count} clips.")
        return s3_zip_key

    except Exception as exc:
        logger.error(f"Error exporting dataset job {job_id}: {exc}")
        retry_or_fail(
            self,
            exc,
            lambda status, message: set_export_job_status(job_id, status, error_message=message),
            ExportDatasetJobStatusEnum.in_queue,
            ExportDatasetJobStatusEnum.error,
        )

    finally:
        if temp_dir and os.path.exists(temp_dir):
            shutil.rmtree(temp_dir)
        if local_zip_path and os.path.exists(local_zip_path):
            os.remove(local_zip_path)


# Every clip of an imported dataset gets this gesture type (created when missing).
DEFAULT_GESTURE_TYPE = "Dynamic"
# Transaction lock taken by dataset imports while they create gesture classes, so two imports do
# not both add a class of the same name.
_DATASET_IMPORT_LOCK = 0x534C4550


def set_dataset_import_job_status(
    job_id: int, status: ImportDatasetJobStatusEnum, error_message: str | None = None
):
    async def _update():
        async with AsyncSessionLocal() as session:
            await ImportDatasetJobCrud(session).update_status(job_id, status, error_message=error_message)
            await session.commit()

    run_async(_update())


def remove_archive(s3_service: S3Service, key: str) -> None:
    try:
        s3_service.delete(key)
    except Exception as exc:
        logger.warning(f"Could not remove the dataset archive {key}: {exc}")


async def unpack_dataset_archive(s3_service: S3Service, job, archive, videos) -> list[int]:
    """In one transaction: create the missing gesture classes, the dataset and an import video
    job per video (a clip of the whole video, in its folder's class), uploading each video.

    Returns the import video jobs to queue. On failure nothing is saved and the uploaded videos
    are removed.
    """
    uploaded: list[str] = []
    async with AsyncSessionLocal() as session:
        try:
            await session.execute(
                text("SELECT pg_advisory_xact_lock(:key)"), {"key": _DATASET_IMPORT_LOCK}
            )
            dataset_crud = DatasetCrud(session)
            if await dataset_crud.name_taken(job.dataset_name):
                raise PermanentTaskError(f"A dataset named '{job.dataset_name}' already exists")
            gesture_type_id = await GestureTypeCrud(session).get_or_create(DEFAULT_GESTURE_TYPE)
            class_ids, created_classes = await GestureClassCrud(session).get_or_create_many(
                [video.class_name for video in videos]
            )
            dataset = await dataset_crud.create(
                job.dataset_name, job.dataset_description, created_by_id=job.created_by_id
            )

            video_job_crud = ImportVideoJobCrud(session)
            video_job_ids: list[int] = []
            for video in videos:
                key = build_upload_key(dataset.id, video.file_name)
                local_video = os.path.join(config.tmp_dir, os.path.basename(key))
                try:
                    extract_video(archive, video, local_video)
                    content_type = mimetypes.guess_type(video.file_name)[0] or "application/octet-stream"
                    s3_service.upload(local_video, key, content_type=content_type)
                    uploaded.append(key)
                finally:
                    if os.path.exists(local_video):
                        os.remove(local_video)
                video_job = await video_job_crud.create(
                    os.path.splitext(video.file_name)[0],
                    key,
                    "",
                    dataset.id,
                    # No clip range: the clip covers the whole video.
                    gesture_class_id=class_ids[video.class_name.lower()],
                    gesture_type_id=gesture_type_id,
                    created_by_id=job.created_by_id,
                    import_dataset_job_id=job.id,
                )
                video_job_ids.append(video_job.id)

            await ImportDatasetJobCrud(session).update_status(
                job.id,
                ImportDatasetJobStatusEnum.done,
                dataset_id=dataset.id,
                video_count=len(videos),
                created_class_count=created_classes,
            )
            await session.commit()
            return video_job_ids
        except Exception:
            await session.rollback()
            for key in uploaded:
                try:
                    s3_service.delete(key)
                except Exception as exc:
                    logger.warning(f"Could not roll back upload {key}: {exc}")
            raise


@celery_app.task(bind=True, max_retries=3)
def import_dataset_archive(self, job_id: int):
    """Import a dataset from a zip archive (services/dataset_archive.py describes the format).

    Unpacks it all or nothing, then queues process_video for each video and removes the archive.
    """
    s3_service = None
    job = None
    local_zip = None

    try:
        logger.info(f"Starting dataset import {job_id}")
        s3_service = S3Service()

        async def _read_job():
            async with AsyncSessionLocal() as session:
                found = await ImportDatasetJobCrud(session).read(job_id)
                if not found:
                    raise PermanentTaskError(f"Dataset import job {job_id} not found")
                return found

        job = run_async(_read_job())
        if job.status == ImportDatasetJobStatusEnum.done:
            # Delivered again after it finished (the worker stopped before acknowledging it).
            return job.video_count

        set_dataset_import_job_status(job_id, ImportDatasetJobStatusEnum.processing)
        local_zip = os.path.join(config.tmp_dir, f"{secrets.token_hex(4)}_dataset_{job_id}.zip")
        s3_service.download(job.archive_filepath, local_zip)
        with open_archive(local_zip) as archive:
            videos = read_archive(archive)
            logger.info(f"Dataset import {job_id}: {len(videos)} videos")
            video_job_ids = run_async(unpack_dataset_archive(s3_service, job, archive, videos))

        for video_job_id in video_job_ids:
            try:
                process_video.delay(video_job_id)
            except Exception as exc:
                logger.error(f"Could not queue the import of video job {video_job_id}: {exc}")
                set_import_job_status(
                    video_job_id, ImportVideoJobStatusEnum.error, f"Could not queue the task: {exc}"
                )
        remove_archive(s3_service, job.archive_filepath)
        logger.info(f"Dataset import {job_id}: queued {len(video_job_ids)} videos")
        return len(video_job_ids)

    except Exception as exc:
        logger.error(f"Error importing dataset {job_id}: {exc}")
        if is_final_attempt(self, exc) and s3_service and job:
            remove_archive(s3_service, job.archive_filepath)
        retry_or_fail(
            self,
            exc,
            lambda status, message: set_dataset_import_job_status(job_id, status, error_message=message),
            ImportDatasetJobStatusEnum.in_queue,
            ImportDatasetJobStatusEnum.error,
        )

    finally:
        if local_zip and os.path.exists(local_zip):
            os.remove(local_zip)
