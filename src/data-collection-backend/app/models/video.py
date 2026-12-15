from __future__ import annotations
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import BigInteger, Column, String, Integer, Boolean, ForeignKey, Double
from app.db.database import Base
from app.models.user import User
from app.models.dataset import Dataset


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[int] = mapped_column(primary_key=True)

    # user defined properties
    name: Mapped[str] = mapped_column(String, index=True)
    filepath: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(String, default="", server_default="")

    # backend processed properties
    # Average frame rate, for display. The landmarks' frame times place the frames; for landmarks
    # computed before those were stored, row i belongs to i / fps seconds of the video.
    fps: Mapped[float] = mapped_column(Double, default=0, server_default="0")
    total_length_seconds: Mapped[float] = mapped_column(Double, default=0,server_default="0")
    # The file is in the normalized format (H.264 MP4, see services/video_normalization.py);
    # False for videos imported before normalization, until their landmarks are recomputed.
    normalized: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Bytes of the video file in S3; NULL until measured by an import or a landmark recomputation.
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)

    # Children go together with the video: the database deletes them (ON DELETE CASCADE), so the ORM
    # neither loads them nor tries to set their video_id to NULL (which is NOT NULL).
    landmarks: Mapped[list["Landmark"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", passive_deletes=True
    )
    clips: Mapped[list["Clip"]] = relationship(
        back_populates="video", cascade="all, delete-orphan", passive_deletes=True
    )

    dataset_id: Mapped[int | None] = mapped_column(ForeignKey("datasets.id", ondelete="SET NULL"))
    dataset: Mapped["Dataset | None"] = relationship(back_populates='videos')

    # Who added the video (the author of its import); NULL when unknown (the account was deleted).
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("dc_users.id", ondelete="SET NULL"), index=True)
    created_by: Mapped["User | None"] = relationship(lazy="selectin")



