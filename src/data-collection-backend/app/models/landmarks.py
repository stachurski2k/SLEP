from __future__ import annotations
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import BigInteger, Column, String, Integer, Boolean, ForeignKey
from app.db.database import Base

class Landmark(Base):
    __tablename__ = 'landmarks'

    id: Mapped[int] = mapped_column(primary_key=True)
    filepath: Mapped[str] = mapped_column(String) # the landmarks file
    # Frame times (.npy, seconds): row i of the landmarks is shown at timestamps[i]. NULL for
    # landmarks computed before frame times were stored (row i at i / video.fps).
    timestamps_filepath: Mapped[str | None] = mapped_column(String)
    # Bytes in S3 of the landmarks file and the frame times together; NULL when unknown (older
    # files, files added through the API).
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    landmark_on_video_preview_path: Mapped[str | None] = mapped_column()

    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    video: Mapped["Video"] = relationship(back_populates="landmarks")
