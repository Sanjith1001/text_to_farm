from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class _ReadingMixin:
    id: Mapped[int] = mapped_column(primary_key=True)
    pond_id: Mapped[int] = mapped_column(ForeignKey("pond.id"))
    pond_location: Mapped[str] = mapped_column(String(120))
    recorded_at: Mapped[datetime] = mapped_column(DateTime)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"))
    raw_text: Mapped[str] = mapped_column(Text, default="")
    time_slot: Mapped[str | None] = mapped_column(String(20), nullable=True)
    depth: Mapped[str | None] = mapped_column(String(20), nullable=True)
    llm_provider: Mapped[str | None] = mapped_column(String(20), nullable=True)
    model_used: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DoReading(_ReadingMixin, Base):
    __tablename__ = "do_reading"

    do_value: Mapped[float] = mapped_column(Float)


class TemperatureReading(_ReadingMixin, Base):
    __tablename__ = "temperature_reading"

    temperature: Mapped[float] = mapped_column(Float)
