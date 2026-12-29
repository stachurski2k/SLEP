from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, DateTime, Enum
from app.db.database import Base
from app.models.user import User


class ExportDatasetJobStatusEnum(enum.Enum):
    in_queue = "in_queue"
    processing = "processing"
    done = "done"
    error = "error"

class ExportFormatEnum(enum.Enum):
    # Whole recordings with their clips (see export_dataset_task); the only format of new exports.
    sequences = "sequences"
    # Former formats, kept for the history of finished exports: clips only, as stored (225 columns)
    # or as research/test_version read them (Features/<class>/*.npy, 144 columns).
    raw = "raw"
    training = "training"


class ExportDatasetJob(Base):
    __tablename__ = "export_dataset_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)

    # properties
    # NULL once the dataset is deleted: finished exports outlive their dataset
    # (the exported dataset keeps a copy of its name and description).
    original_dataset_id: Mapped[int | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"))

    # processing properties
    status: Mapped[ExportDatasetJobStatusEnum] = mapped_column(Enum(ExportDatasetJobStatusEnum))
    format: Mapped[ExportFormatEnum] = mapped_column(
        Enum(ExportFormatEnum), default=ExportFormatEnum.sequences,
        server_default=ExportFormatEnum.sequences.value,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # post-processing properties
    error_message: Mapped[str | None] = mapped_column()
    exported_dataset_id: Mapped[int | None] = mapped_column()

    # Who started the export; NULL when unknown (the account was deleted).
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("dc_users.id", ondelete="SET NULL"), index=True)
    created_by: Mapped["User | None"] = relationship(lazy="selectin")








