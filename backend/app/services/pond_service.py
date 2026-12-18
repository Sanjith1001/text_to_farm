from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Pond, User


async def list_ponds(db: AsyncSession) -> list[Pond]:
    result = await db.execute(select(Pond).order_by(Pond.id))
    return list(result.scalars().all())


async def get_pond_by_name(db: AsyncSession, name: str | None) -> Pond | None:
    """Exact (case-insensitive) lookup. Understanding typos is the LLM's job; this only verifies."""
    if not name:
        return None
    result = await db.execute(select(Pond).where(func.lower(Pond.name) == name.strip().lower()))
    return result.scalar_one_or_none()


async def get_user(db: AsyncSession, user_id: int) -> User | None:
    return await db.get(User, user_id)


async def get_last_pond(db: AsyncSession, user_id: int) -> Pond | None:
    user = await get_user(db, user_id)
    if not user or not user.last_pond_id:
        return None
    return await db.get(Pond, user.last_pond_id)


async def set_last_pond(db: AsyncSession, user_id: int, pond_id: int) -> None:
    user = await get_user(db, user_id)
    if user:
        user.last_pond_id = pond_id
