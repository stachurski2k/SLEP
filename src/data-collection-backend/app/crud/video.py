from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import BigInteger, func, select
from sqlalchemy.orm import selectinload

from app.models.video import Video
from app.models.clip import Clip
from app.models.gesture_class import GestureClass
from app.models.landmarks import Landmark
from app.models.user import User
from app.crud.landmark_job import LandmarkJobCrud
from app.schemas.video import VideoSchema, VideoSummarySchema
from app.schemas.clip import ClipSchema
from app.schemas.landmark import LandmarkSchema


def landmark_keys(landmark: Landmark) -> list[str | None]:
    """The S3 files of a landmark record (None for the ones it does not have)."""
    return [landmark.filepath, landmark.landmark_on_video_preview_path, landmark.timestamps_filepath]


class VideoCrud:
    def __init__(self, db: AsyncSession):
        self.db = db

    # ------------------------------------------------------------------
    # Video
    # ------------------------------------------------------------------

    async def create(
        self,
        name: str,
        filepath: str,
        description: str = "",
        fps: float = 0,
        total_length_seconds: float = 0,
        dataset_id: int | None = None,
        created_by_id: int | None = None,
        size_bytes: int | None = None,
        normalized: bool = False,
    ) -> VideoSummarySchema:
        video = Video(
            name=name,
            filepath=filepath,
            description=description,
            fps=fps,
            total_length_seconds=total_length_seconds,
            dataset_id=dataset_id,
            created_by_id=created_by_id,
            size_bytes=size_bytes,
            normalized=normalized,
        )
        self.db.add(video)
        await self.db.flush()
        await self.db.refresh(video)
        return VideoSummarySchema.model_validate(video)

    async def read(self, video_id: int) -> VideoSchema | None:
        result = await self.db.execute(
            select(Video)
            .options(
                selectinload(Video.landmarks),
                selectinload(Video.clips).options(
                    selectinload(Clip.gesture_class),
                    selectinload(Clip.gesture_type),
                ),
            )
            .where(Video.id == video_id)
        )
        video = result.scalar_one_or_none()
        if not video:
            return None
        jobs = await LandmarkJobCrud(self.db).read_latest_for_videos([video.id])
        return VideoSchema.model_validate(video).model_copy(update={"landmarks_job": jobs.get(video.id)})

    @staticmethod
    def _filter(
        query,
        dataset_id: int | None,
        unassigned: bool,
        name: str | None = None,
        gesture_class: str | None = None,
        unlabeled: bool = False,
        author: str | None = None,
    ):
        """Text filters match a part of the name, ignoring case; all filters must hold."""
        if unassigned:
            query = query.where(Video.dataset_id.is_(None))
        elif dataset_id is not None:
            query = query.where(Video.dataset_id == dataset_id)
        if name:
            query = query.where(Video.name.icontains(name, autoescape=True))
        if gesture_class:
            query = query.where(
                select(Clip.id)
                .join(GestureClass, GestureClass.id == Clip.gesture_class_id)
                .where(Clip.video_id == Video.id, GestureClass.name.icontains(gesture_class, autoescape=True))
                .exists()
            )
        if unlabeled:
            query = query.where(~select(Clip.id).where(Clip.video_id == Video.id).exists())
        if author:
            query = query.where(
                select(User.id)
                .where(User.id == Video.created_by_id, User.email.icontains(author, autoescape=True))
                .exists()
            )
        return query

    async def count(
        self,
        dataset_id: int | None = None,
        unassigned: bool = False,
        name: str | None = None,
        gesture_class: str | None = None,
        unlabeled: bool = False,
        author: str | None = None,
    ) -> int:
        """Number of videos read_list pages through with the same filter."""
        query = select(func.count(Video.id))
        return await self.db.scalar(
            self._filter(query, dataset_id, unassigned, name, gesture_class, unlabeled, author)
        )

    async def read_list(
        self,
        page: int = 0,
        limit: int = 100,
        dataset_id: int | None = None,
        unassigned: bool = False,
        name: str | None = None,
        gesture_class: str | None = None,
        unlabeled: bool = False,
        author: str | None = None,
    ) -> list[VideoSummarySchema]:
        landmarks_size = (
            select(func.sum(Landmark.size_bytes).cast(BigInteger))
            .where(Landmark.video_id == Video.id)
            .scalar_subquery()
        )
        clips_count = select(func.count(Clip.id)).where(Clip.video_id == Video.id).scalar_subquery()
        query = self._filter(
            select(Video, landmarks_size, clips_count),
            dataset_id, unassigned, name, gesture_class, unlabeled, author,
        ).order_by(Video.id.asc())
        result = await self.db.execute(query.offset(page * limit).limit(limit))
        rows = result.all()
        jobs = await LandmarkJobCrud(self.db).read_latest_for_videos([video.id for video, _, _ in rows])
        return [
            VideoSummarySchema.model_validate(video).model_copy(
                update={
                    "landmarks_job": jobs.get(video.id),
                    "landmarks_size_bytes": size,
                    "clips_count": clips,
                }
            )
            for video, size, clips in rows
        ]

    async def update(
        self,
        video_id: int,
        name: str,
        description: str,
        dataset_id: int | None = None,
    ) -> VideoSummarySchema | None:
        video = await self.db.get(Video, video_id)
        if not video:
            return None
        video.name = name
        video.description = description
        video.dataset_id = dataset_id
        await self.db.flush()
        await self.db.refresh(video)
        return VideoSummarySchema.model_validate(video)

    async def delete(self, video_id: int) -> list[str] | None:
        """Delete the video with its clips and landmarks.

        Returns the S3 keys of its files (for the caller to remove after commit, see unused_files),
        or None when there is no such video.
        """
        video = await self.db.get(Video, video_id)
        if not video:
            return None
        landmarks = (
            await self.db.execute(select(Landmark).where(Landmark.video_id == video_id))
        ).scalars().all()
        keys = [video.filepath]
        for landmark in landmarks:
            keys += landmark_keys(landmark)

        await self.db.delete(video)
        await self.db.flush()
        return [key for key in dict.fromkeys(keys) if key]

    async def lock(self, video_id: int) -> Video | None:
        """Read the video and lock its row until commit (e.g. against a landmark swap)."""
        return await self.db.get(Video, video_id, with_for_update=True)

    async def lock_many(self, video_ids: list[int]) -> list[Video]:
        """Read the videos and lock their rows until commit."""
        result = await self.db.execute(
            select(Video).where(Video.id.in_(video_ids)).order_by(Video.id).with_for_update()
        )
        return list(result.scalars().all())

    async def read_ids_in_dataset(self, dataset_id: int) -> list[int]:
        result = await self.db.execute(select(Video.id).where(Video.dataset_id == dataset_id))
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # Clips (managed through video as aggregate root)
    # ------------------------------------------------------------------

    async def read_clips(
        self,
        video_id: int,
        gesture_class_id: int | None = None,
        gesture_type_id: int | None = None,
        page: int = 0,
        limit: int | None = None,
    ) -> tuple[list[ClipSchema], int]:
        """One page of the video's clips in timeline order (all of them without a limit), and the
        number of all matching clips."""
        filters = [Clip.video_id == video_id]
        if gesture_class_id is not None:
            filters.append(Clip.gesture_class_id == gesture_class_id)
        if gesture_type_id is not None:
            filters.append(Clip.gesture_type_id == gesture_type_id)
        total = await self.db.scalar(select(func.count(Clip.id)).where(*filters))
        query = (
            select(Clip)
            .options(
                selectinload(Clip.gesture_class),
                selectinload(Clip.gesture_type),
            )
            .where(*filters)
            .order_by(Clip.start_frame_index.asc(), Clip.id.asc())
        )
        if limit is not None:
            query = query.offset(page * limit).limit(limit)
        result = await self.db.execute(query)
        return [ClipSchema.model_validate(row) for row in result.scalars().all()], total

    async def add_clip(
        self,
        video_id: int,
        start_frame_index: int,
        end_frame_index: int,
        gesture_class_id: int,
        gesture_type_id: int,
        owner_id: int | None = None,
    ) -> ClipSchema | None:
        # Locked so a clip cannot be added while a landmark recomputation rescales the clips.
        video = await self.lock(video_id)
        if not video:
            return None
        clip = Clip(
            video_id=video_id,
            start_frame_index=start_frame_index,
            end_frame_index=end_frame_index,
            gesture_class_id=gesture_class_id,
            gesture_type_id=gesture_type_id,
            owner_id=owner_id,
        )
        self.db.add(clip)
        await self.db.flush()
        result = await self.db.execute(
            select(Clip)
            .options(
                selectinload(Clip.gesture_class),
                selectinload(Clip.gesture_type),
            )
            .where(Clip.id == clip.id)
        )
        return ClipSchema.model_validate(result.scalar_one())

    async def update_clip(
        self,
        clip_id: int,
        start_frame_index: int,
        end_frame_index: int,
        gesture_class_id: int,
        gesture_type_id: int,
        owner_id: int | None = None,
    ) -> ClipSchema | None:
        """Editing a clip makes the editor its owner."""
        clip = await self.db.get(Clip, clip_id)
        if not clip:
            return None
        await self.lock(clip.video_id)
        clip.start_frame_index = start_frame_index
        clip.end_frame_index = end_frame_index
        clip.gesture_class_id = gesture_class_id
        clip.gesture_type_id = gesture_type_id
        clip.owner_id = owner_id
        await self.db.flush()
        result = await self.db.execute(
            select(Clip)
            .options(
                selectinload(Clip.gesture_class),
                selectinload(Clip.gesture_type),
            )
            .where(Clip.id == clip_id)
            # The clip is already in the session; reload its relations (the owner) after the change.
            .execution_options(populate_existing=True)
        )
        return ClipSchema.model_validate(result.scalar_one())

    async def delete_clip(self, clip_id: int) -> bool:
        clip = await self.db.get(Clip, clip_id)
        if not clip:
            return False
        await self.db.delete(clip)
        await self.db.flush()
        return True

    async def rescale_clips(
        self, video_id: int, rescale: Callable[[int, int], tuple[int, int]]
    ) -> None:
        """Map every clip's (start, end) frames through `rescale`, e.g. to a new frame rate."""
        clips = (await self.db.execute(select(Clip).where(Clip.video_id == video_id))).scalars().all()
        for clip in clips:
            clip.start_frame_index, clip.end_frame_index = rescale(
                clip.start_frame_index, clip.end_frame_index
            )
        await self.db.flush()

    # ------------------------------------------------------------------
    # Landmarks (managed through video as aggregate root)
    # ------------------------------------------------------------------

    async def replace_landmark_file(
        self,
        video_id: int,
        filepath: str,
        size_bytes: int | None = None,
        timestamps_filepath: str | None = None,
    ) -> list[str]:
        """Point the video's landmarks at new files; returns the S3 keys of the replaced files."""
        landmarks = (
            await self.db.execute(select(Landmark).where(Landmark.video_id == video_id))
        ).scalars().all()
        old_keys: list[str] = []
        for landmark in landmarks:
            old_keys += landmark_keys(landmark)
            await self.db.delete(landmark)
        self.db.add(Landmark(
            video_id=video_id,
            filepath=filepath,
            size_bytes=size_bytes,
            timestamps_filepath=timestamps_filepath,
        ))
        await self.db.flush()
        return [key for key in dict.fromkeys(old_keys) if key and key not in (filepath, timestamps_filepath)]

    async def read_landmarks(self, video_id: int) -> list[LandmarkSchema]:
        result = await self.db.execute(
            select(Landmark).where(Landmark.video_id == video_id)
        )
        return [LandmarkSchema.model_validate(row) for row in result.scalars().all()]

    async def add_landmark(
        self,
        video_id: int,
        filepath: str,
        landmark_on_video_preview_path: str | None = None,
        size_bytes: int | None = None,
        timestamps_filepath: str | None = None,
    ) -> LandmarkSchema | None:
        video = await self.db.get(Video, video_id)
        if not video:
            return None
        landmark = Landmark(
            video_id=video_id,
            filepath=filepath,
            landmark_on_video_preview_path=landmark_on_video_preview_path,
            size_bytes=size_bytes,
            timestamps_filepath=timestamps_filepath,
        )
        self.db.add(landmark)
        await self.db.flush()
        await self.db.refresh(landmark)
        return LandmarkSchema.model_validate(landmark)

    async def update_landmark(
        self,
        landmark_id: int,
        landmark_on_video_preview_path: str | None,
    ) -> LandmarkSchema | None:
        landmark = await self.db.get(Landmark, landmark_id)
        if not landmark:
            return None
        landmark.landmark_on_video_preview_path = landmark_on_video_preview_path
        await self.db.flush()
        await self.db.refresh(landmark)
        return LandmarkSchema.model_validate(landmark)

    async def delete_landmark(self, landmark_id: int) -> list[str] | None:
        """Delete the landmark; returns its S3 keys like delete(), or None when not found."""
        landmark = await self.db.get(Landmark, landmark_id)
        if not landmark:
            return None
        keys = landmark_keys(landmark)
        await self.db.delete(landmark)
        await self.db.flush()
        return [key for key in dict.fromkeys(keys) if key]

    async def unused_files(self, keys: list[str]) -> list[str]:
        """The keys no remaining record uses; call after deleting, before removing files from S3."""
        return [key for key in dict.fromkeys(keys) if not await self._is_file_used(key)]

    async def _is_file_used(self, key: str) -> bool:
        """An S3 file can be shared (e.g. two videos imported from the same key), so keep it while referenced."""
        count = await self.db.scalar(
            select(func.count()).select_from(Video).where(Video.filepath == key)
        )
        count += await self.db.scalar(
            select(func.count())
            .select_from(Landmark)
            .where(
                (Landmark.filepath == key)
                | (Landmark.landmark_on_video_preview_path == key)
                | (Landmark.timestamps_filepath == key)
            )
        )
        return count > 0
