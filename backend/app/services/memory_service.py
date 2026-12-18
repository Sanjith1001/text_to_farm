"""Long-term memory: durable facts about a user, kept across chat sessions."""
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import UserMemory


def _norm(text: str) -> str:
    return " ".join(str(text).lower().split()).rstrip(".")


async def list_facts(db: AsyncSession, user_id: int) -> list[UserMemory]:
    result = await db.execute(
        select(UserMemory).where(UserMemory.user_id == user_id).order_by(UserMemory.id)
    )
    return list(result.scalars().all())


async def apply_changes(db: AsyncSession, user_id: int, remember: list, forget: list) -> dict:
    """Add new facts (skipping duplicates) and remove forgotten ones. Returns what changed."""
    facts = await list_facts(db, user_id)
    by_norm = {_norm(f.fact): f for f in facts}

    removed: list[str] = []
    for text in forget or []:
        row = by_norm.pop(_norm(text), None)
        if row is not None:
            await db.delete(row)
            removed.append(row.fact)

    added: list[str] = []
    for text in remember or []:
        text = " ".join(str(text).split())[:300]
        if text and _norm(text) not in by_norm:
            row = UserMemory(user_id=user_id, fact=text)
            db.add(row)
            by_norm[_norm(text)] = row
            added.append(text)

    if added or removed:
        await db.flush()
        # Keep the newest facts only.
        kept = [f.id for f in await list_facts(db, user_id)]
        extra = kept[:-settings.max_user_facts] if len(kept) > settings.max_user_facts else []
        if extra:
            await db.execute(delete(UserMemory).where(UserMemory.id.in_(extra)))
        await db.commit()
    return {"added": added, "removed": removed}


async def delete_fact(db: AsyncSession, user_id: int, fact_id: int) -> bool:
    row = await db.get(UserMemory, fact_id)
    if row is None or row.user_id != user_id:
        return False
    await db.delete(row)
    await db.commit()
    return True


async def clear_facts(db: AsyncSession, user_id: int) -> None:
    await db.execute(delete(UserMemory).where(UserMemory.user_id == user_id))
    await db.commit()
