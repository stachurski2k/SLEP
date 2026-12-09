import math
import os
import secrets
from dataclasses import dataclass
import re
import logging
import asyncio
import subprocess
import imageio_ffmpeg
import numpy as np
from botocore.exceptions import ClientError
from sqlalchemy.exc import IntegrityError

from app.crud.dataset import DatasetCrud
from app.crud.export_dataset_job import ExportDatasetJobCrud
from app.crud.import_video_job import ImportVideoJobCrud
from app.crud.landmark_job import LandmarkJobCrud
from app.models.export_dataset_job import ExportDatasetJobStatusEnum, ExportFormatEnum
from app.models.import_video_job import ImportVideoJobStatusEnum
from app.models.landmark_job import LandmarkJobStatusEnum
from app.workers.celery_app import celery_app
from app.services.s3 import S3Service
from app.services.landmark_extraction import LandmarkExtractionService, to_current_layout, to_training_features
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
    if isinstance(exc, PermanentTaskError):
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


def seconds_to_frame_range(
    start_seconds: float | None,
    end_seconds: float | None,
    fps: float,
    frame_count: int,
) -> tuple[int, int]:
    """Map a [start, end) time range to inclusive frame indices within the video."""
    last_frame = frame_count - 1
    start_frame = math.floor(start_seconds * fps) if start_seconds is not None else 0
    end_frame = math.ceil(end_seconds * fps) - 1 if end_seconds is not None else last_frame
    start_frame = min(max(start_frame, 0), last_frame)
    end_frame = min(max(end_frame, start_frame), last_frame)
    return start_frame, end_frame


# Containers of browser recordings (webm) report their 1 ms timebase (1000) or 0 as the frame rate.
MAX_PLAUSIBLE_FPS = 240


def choose_fps(
    frame_count: int,
    container_fps: float,
    container_duration: float,
    client_duration: float | None,
) -> float:
    """Frame rate that maps frame i of the landmarks to i / fps seconds of the video.

    The container frame rate when it is plausible; otherwise (browser recordings) the decoded
    frames spread over the container duration, which the browser player also uses, or else over
    the duration the client measured. 0 when unknown.
    """
    if 0 < container_fps <= MAX_PLAUSIBLE_FPS:
        return container_fps
    duration = container_duration or client_duration
    return frame_count / duration if duration else 0.0


@dataclass
class ComputedLandmarks:
    npy_key: str
    fps: float
    frame_count: int
    length_seconds: float
    # Bytes of the video (after a remux) and of the landmarks file, as stored in S3.
    video_size_bytes: int
    npy_size_bytes: int
    # The source video was rewritten in S3 (see make_seekable).
    source_rewritten: bool = False


def make_seekable(path: str) -> bool:
    """Rewrite a webm without a stored duration (browser MediaRecorder output) in place.

    A lossless remux (no re-encoding) writes the duration and the seek index (Cues), so the
    browser player knows the length and seeks quickly. False when nothing was changed.
    """
    if not path.lower().endswith(".webm"):
        return False
    remuxed_path = f"{path}.remuxed.webm"
    try:
        subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y",
             "-i", path, "-map", "0", "-c", "copy", remuxed_path],
            check=True, capture_output=True, timeout=300,
        )
        os.replace(remuxed_path, path)
        return True
    except (subprocess.SubprocessError, OSError) as exc:
        # The landmarks do not need it; the editor copes with an unknown duration.
        logger.warning(f"Could not remux {path}: {exc}")
        return False
    finally:
        if os.path.exists(remuxed_path):
            os.remove(remuxed_path)


def compute_landmarks(s3_service: S3Service, source_key: str, client_duration: float | None) -> ComputedLandmarks:
    """Download the video, extract its landmarks and upload them as a new .npy file.

    Shared by the import and the recomputation of an existing video. The .npy gets a new key
    every time, so a recomputation never overwrites the file the video still uses; the caller
    removes the upload when saving its record fails.
    """
    base_name = os.path.splitext(os.path.basename(source_key))[0]
    token = secrets.token_hex(4)
    local_path = os.path.join(config.tmp_dir, f"{token}_{os.path.basename(source_key)}")
    npy_key = f"{base_name}_{token}_landmarks.npy"
    local_npy_path = os.path.join(config.tmp_dir, npy_key)
    landmark_service = LandmarkExtractionService()

    try:
        s3_service.download(source_key, local_path)

        container_fps, container_duration = landmark_service.read_timing(local_path)
        source_rewritten = False
        if not container_duration and make_seekable(local_path):
            # Same frames under the same key, now with a duration and a seek index.
            s3_service.upload(local_path, source_key)
            source_rewritten = True
            container_fps, container_duration = landmark_service.read_timing(local_path)
            logger.info(f"{source_key}: remuxed, duration {container_duration:.2f} s")

        logger.info(f"{source_key}: extracting landmarks...")
        landmarks_array = landmark_service.extract_from_video(local_path)
        frame_count = len(landmarks_array)
        if frame_count == 0:
            raise PermanentTaskError("Video contains no frames")
        fps = choose_fps(frame_count, container_fps, container_duration, client_duration)
        length_seconds = frame_count / fps if fps > 0 else 0.0
        logger.info(f"{source_key}: {frame_count} frames, {fps:.2f} fps, {length_seconds:.2f} s")

        np.save(local_npy_path, landmarks_array)
        s3_service.upload(local_npy_path, npy_key)
        logger.info(f"{source_key}: uploaded landmarks shape={landmarks_array.shape} as {npy_key}")
        return ComputedLandmarks(
            npy_key,
            fps,
            frame_count,
            length_seconds,
            video_size_bytes=os.path.getsize(local_path),
            npy_size_bytes=os.path.getsize(local_npy_path),
            source_rewritten=source_rewritten,
        )
    finally:
        for path in (local_path, local_npy_path):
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
        computed = compute_landmarks(s3_service, video_job.video_filepath, video_job.duration_seconds)
        s3_key = computed.npy_key
        fps = computed.fps

        async def _save_video():
            async with AsyncSessionLocal() as session:
                try:
                    # The dataset may have been deleted during the extraction.
                    await ensure_dataset_exists(session, video_job.dataset_id)
                    crud = VideoCrud(session)
                    video = await crud.create(
                        video_job.video_name,
                        video_job.video_filepath,
                        video_job.video_description,
                        fps,
                        computed.length_seconds,
                        video_job.dataset_id,
                        created_by_id=video_job.created_by_id,
                        size_bytes=computed.video_size_bytes,
                    )
                    await crud.add_landmark(video.id, s3_key, size_bytes=computed.npy_size_bytes)
                    if video_job.gesture_class_id is not None and video_job.gesture_type_id is not None:
                        if fps <= 0:
                            raise PermanentTaskError("Cannot place clip: video fps is unknown")
                        start_frame, end_frame = seconds_to_frame_range(
                            video_job.clip_start_seconds, video_job.clip_end_seconds, fps,
                            computed.frame_count,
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
            # The database changes were rolled back; roll back the uploaded landmarks too.
            # A retry uploads them again.
            remove_unused_upload(s3_service, s3_key)
            raise

        return s3_key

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


def rescale_frame_range(
    start_frame: int, end_frame: int, old_fps: float, new_fps: float, frame_count: int
) -> tuple[int, int]:
    """The frames covering the same moments of the video at a new frame rate.

    Frame i spans [i / fps, (i + 1) / fps); the small tolerance absorbs float error so an
    unchanged rate maps every frame onto itself. Without a known old rate only clamps.
    """
    last_frame = frame_count - 1
    if old_fps > 0 and new_fps > 0:
        ratio = new_fps / old_fps
        start_frame = math.floor(start_frame * ratio + 1e-6)
        end_frame = math.ceil((end_frame + 1) * ratio - 1e-6) - 1
    start_frame = min(max(start_frame, 0), last_frame)
    end_frame = min(max(end_frame, start_frame), last_frame)
    return start_frame, end_frame


def set_landmark_job_status(job_id: int, status: LandmarkJobStatusEnum, error_message: str | None = None):
    async def _update():
        async with AsyncSessionLocal() as session:
            await LandmarkJobCrud(session).update_status(job_id, status, error_message=error_message)
            await session.commit()

    run_async(_update())


@celery_app.task(bind=True, max_retries=3)
def recompute_landmarks(self, job_id: int):
    """Compute the landmarks of an existing video again and swap them in.

    The new .npy, frame rate and length replace the old ones in one transaction, with the clips
    moved to the same moments at the new frame rate; the old file is removed after the commit.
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
        # The stored length is the client-measured one for browser recordings without metadata.
        computed = compute_landmarks(s3_service, video.filepath, video.total_length_seconds or None)

        async def _swap():
            async with AsyncSessionLocal() as session:
                try:
                    crud = VideoCrud(session)
                    # Locked so clip edits and deletes wait for the swap (and see the new rate).
                    locked = await crud.lock(video.id)
                    if not locked:
                        raise PermanentTaskError(f"Video {video.id} was deleted")
                    old_fps = locked.fps
                    old_keys = await crud.replace_landmark_file(
                        video.id, computed.npy_key, computed.npy_size_bytes
                    )
                    await crud.rescale_clips(
                        video.id,
                        lambda start, end: rescale_frame_range(
                            start, end, old_fps, computed.fps, computed.frame_count
                        ),
                    )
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
            remove_unused_upload(s3_service, computed.npy_key)
            if computed.source_rewritten:
                # Uploaded again by the remux; removed when the video was deleted meanwhile.
                remove_unused_upload(s3_service, video.filepath)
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

