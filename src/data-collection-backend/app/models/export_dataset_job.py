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
    # The landmarks as stored: 225 columns per frame (full pose and both hands).
    raw = "raw"
    # Ready for research/test_version training: Features/<class>/*.npy, 144 columns, NaN when missing.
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
        Enum(ExportFormatEnum), default=ExportFormatEnum.raw, server_default=ExportFormatEnum.raw.value
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # post-processing properties
    error_message: Mapped[str | None] = mapped_column()
    exported_dataset_id: Mapped[int | None] = mapped_column()

    # Who started the export; NULL when unknown (the account was deleted).
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("dc_users.id", ondelete="SET NULL"), index=True)
    created_by: Mapped["User | None"] = relationship(lazy="selectin")








