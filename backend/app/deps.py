from collections.abc import AsyncIterator
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url, future=True)
async_session_maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

DEMO_USER_ID = 1


@dataclass(frozen=True)
class CurrentUser:
    id: int
    name: str = "Test User"


async def get_db_session() -> AsyncIterator[AsyncSession]:
    async with async_session_maker() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def current_user() -> CurrentUser:
    # Single demo user (no login), same approach as the CRM project.
    return CurrentUser(id=DEMO_USER_ID)
