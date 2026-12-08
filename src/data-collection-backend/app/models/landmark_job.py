import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class LandmarkJobStatusEnum(enum.Enum):
    in_queue = "in_queue"
    processing = "processing"
    done = "done"
    error = "error"


ACTIVE_LANDMARK_JOB_STATUSES = (LandmarkJobStatusEnum.in_queue, LandmarkJobStatusEnum.processing)


class LandmarkJob(Base):
    """Recomputation of an existing video's landmarks; the latest one is the video's status."""

    __tablename__ = "landmark_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The jobs go together with their video (ON DELETE CASCADE).
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)
    status: Mapped[LandmarkJobStatusEnum] = mapped_column(Enum(LandmarkJobStatusEnum))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column()

    __table_args__ = (
        # At most one unfinished recomputation per video, also under concurrent requests.
        Index(
            "uq_landmark_jobs_active_video",
            "video_id",
            unique=True,
            postgresql_where=status.in_(ACTIVE_LANDMARK_JOB_STATUSES),
        ),
    )
