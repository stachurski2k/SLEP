from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class ImportDatasetJobStatusEnum(enum.Enum):
    in_queue = "in_queue"
    processing = "processing"
    done = "done"
    error = "error"


class ImportDatasetJob(Base):
    """Import of a dataset from a zip archive: one folder per gesture class, videos inside.

    The job unpacks the archive: it creates the missing gesture classes, the dataset and one
    import video job per video (import_video_jobs.import_dataset_job_id), which then run as usual.
    Its status covers only the unpacking; the progress of the videos is in their own jobs.
    """
    __tablename__ = "import_dataset_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)

    status: Mapped[ImportDatasetJobStatusEnum] = mapped_column(Enum(ImportDatasetJobStatusEnum))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # The uploaded archive in S3 (removed once unpacked) and its original file name.
    archive_filepath: Mapped[str] = mapped_column()
    archive_name: Mapped[str] = mapped_column()

    # The future dataset.
    dataset_name: Mapped[str] = mapped_column()
    dataset_description: Mapped[str] = mapped_column(default="", server_default="")

    # Set once unpacked: the created dataset (NULL again if it is deleted), its videos and the
    # gesture classes the import added.
    dataset_id: Mapped[int | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"))
    video_count: Mapped[int | None] = mapped_column()
    created_class_count: Mapped[int | None] = mapped_column()
    error_message: Mapped[str | None] = mapped_column()

    # Who started the import; becomes the author of the dataset and its videos.
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("dc_users.id", ondelete="SET NULL"), index=True
    )
