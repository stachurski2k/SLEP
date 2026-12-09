from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import BigInteger, Column, String, Integer, Boolean, ForeignKey, DateTime
from app.db.database import Base
from app.models.user import User

class ExportedDataset(Base):
    __tablename__ = "exported_datasets"

    id: Mapped[int] = mapped_column(primary_key=True)
    filepath: Mapped[str] = mapped_column(String)
    # Bytes of the zip in S3; NULL for exports made before the size was stored.
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    videos_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    original_dataset_id: Mapped[int] = mapped_column(Integer, index=True)
    original_dataset_name: Mapped[str] = mapped_column(String, index=True)
    original_dataset_description: Mapped[str] = mapped_column(String)

    # Who exported the dataset (the author of the export job); NULL when unknown (the account was deleted).
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("dc_users.id", ondelete="SET NULL"), index=True)
    created_by: Mapped["User | None"] = relationship(lazy="selectin")




