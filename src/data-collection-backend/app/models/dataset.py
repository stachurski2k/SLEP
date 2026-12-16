from __future__ import annotations
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import Column, String, Integer, Boolean, ForeignKey, Index, text
from app.db.database import Base
from app.models.user import User

class Dataset(Base):
    __tablename__ = "datasets"
    # Names are unique, ignoring case and surrounding spaces.
    __table_args__ = (
        Index("uq_datasets_name", text("lower(trim(name))"), unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, index=True)
    description: Mapped[str] = mapped_column(String)

    # Who created the dataset; NULL when unknown (the account was deleted).
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("dc_users.id", ondelete="SET NULL"), index=True)
    created_by: Mapped["User | None"] = relationship(lazy="selectin")

    videos: Mapped[list["Video"]] = relationship(back_populates="dataset")



