from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class UserMemory(Base):
    """Long-term memory: durable facts about a user, kept across chat sessions.

    Written by the classify node when the LLM spots something worth remembering
    (e.g. "calls P3 the big pond", "measures DO at the bottom"), removed when the user asks to forget it.
    """

    __tablename__ = "user_memory"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), index=True)
    fact: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
