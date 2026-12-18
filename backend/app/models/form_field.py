from sqlalchemy import Boolean, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class FormField(Base):
    """Form definitions live in the DB so required fields and ranges are config, not code."""

    __tablename__ = "form_field"

    id: Mapped[int] = mapped_column(primary_key=True)
    form: Mapped[str] = mapped_column(String(40))          # "DO" | "Temperature"
    form_label: Mapped[str] = mapped_column(String(80))
    field_key: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))          # "pond" | "location" | "number" | "choice"
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    required: Mapped[bool] = mapped_column(Boolean, default=True)
    auto_filled: Mapped[bool] = mapped_column(Boolean, default=False)
    min_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    warn_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    warn_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    warn_low_message: Mapped[str | None] = mapped_column(String(200), nullable=True)
    warn_high_message: Mapped[str | None] = mapped_column(String(200), nullable=True)
    options: Mapped[str | None] = mapped_column(String(200), nullable=True)  # choice fields: "A|B|C"
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
