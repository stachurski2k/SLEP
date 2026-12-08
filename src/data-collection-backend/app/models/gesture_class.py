from __future__ import annotations
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import Column, String, Integer, Boolean, ForeignKey
from app.db.database import Base

class GestureClass(Base):
    __tablename__ = "gesture_classes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column()

    # Deleting a gesture class deletes its clips: the database does it (ON DELETE CASCADE), so the ORM
    # neither loads the clips nor sets their NOT NULL gesture_class_id to NULL. No delete-orphan here,
    # because a clip has three parents and would be deleted when it is moved to another gesture class.
    clips: Mapped[list["Clip"]] = relationship(
        back_populates="gesture_class", cascade="save-update, merge, delete", passive_deletes=True
    )


