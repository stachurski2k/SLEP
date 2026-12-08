from __future__ import annotations
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import Column, String, Integer, Boolean, ForeignKey
from app.db.database import Base
from app.models.user import User


class Clip(Base):
    __tablename__ = "clips"

    id: Mapped[int] = mapped_column(primary_key=True)
    start_frame_index: Mapped[int] = mapped_column()
    end_frame_index: Mapped[int] = mapped_column()

    #foreign keys
    video_id: Mapped[int] = mapped_column(ForeignKey("videos.id",ondelete="CASCADE"))
    video: Mapped["Video"] = relationship(back_populates="clips")

    gesture_class_id: Mapped[int] = mapped_column(ForeignKey("gesture_classes.id",ondelete="CASCADE"))
    gesture_class: Mapped["GestureClass"] = relationship(back_populates="clips")

    gesture_type_id: Mapped[int] = mapped_column(ForeignKey("gesture_types.id",ondelete="CASCADE"))
    gesture_type: Mapped["GestureType"] = relationship(back_populates="clips")

    # Who created or last edited the clip; NULL when unknown (the account was deleted).
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("dc_users.id", ondelete="SET NULL"), index=True)
    owner: Mapped["User | None"] = relationship(lazy="selectin")


