from __future__ import annotations
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, DateTime, Double
from app.db.database import Base
from app.models.user import User
import enum
from sqlalchemy import Column, Enum
from datetime import datetime, date

class ImportVideoJobStatusEnum(enum.Enum):
    in_queue = "in_queue"
    processing = "processing"
    done = "done"
    error = "error"

class ImportVideoJob(Base):
    __tablename__ = "import_video_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)

    # processing properties
    status: Mapped[ImportVideoJobStatusEnum] = mapped_column(Enum(ImportVideoJobStatusEnum))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # future video entity properties
    video_name: Mapped[str] = mapped_column()
    video_filepath: Mapped[str] = mapped_column()
    video_description: Mapped[str] = mapped_column()
    dataset_id: Mapped[int | None] = mapped_column()

    # optional clip created together with the video (e.g. browser recordings)
    gesture_class_id: Mapped[int | None] = mapped_column()
    gesture_type_id: Mapped[int | None] = mapped_column()
    clip_start_seconds: Mapped[float | None] = mapped_column(Double)
    clip_end_seconds: Mapped[float | None] = mapped_column(Double)
    # measured client-side; browser recordings often lack duration metadata
    duration_seconds: Mapped[float | None] = mapped_column(Double)

    # post-processing properties
    # they will be set after the video is imported to the system
    error_message: Mapped[str | None] = mapped_column()
    video_id: Mapped[int | None] = mapped_column()

    # Who started the import; becomes the author of the video; NULL when unknown (the account was deleted).
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("dc_users.id", ondelete="SET NULL"), index=True)

    # The dataset import (zip archive) this video came from; NULL for a video imported on its own.
    import_dataset_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_dataset_jobs.id", ondelete="CASCADE"), index=True
    )



