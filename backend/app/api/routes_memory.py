from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser, current_user, get_db_session
from app.services import memory_service

router = APIRouter(tags=["memory"])


@router.get("/memory")
async def list_memory(db: AsyncSession = Depends(get_db_session), user: CurrentUser = Depends(current_user)):
    """Long-term memory: what the assistant remembers about this user across chats."""
    return [
        {"id": f.id, "fact": f.fact, "created_at": f.created_at.isoformat(timespec="seconds") if f.created_at else None}
        for f in await memory_service.list_facts(db, user.id)
    ]


@router.delete("/memory/{fact_id}")
async def forget_fact(fact_id: int, db: AsyncSession = Depends(get_db_session),
                      user: CurrentUser = Depends(current_user)):
    if not await memory_service.delete_fact(db, user.id, fact_id):
        raise HTTPException(404, "Memory not found.")
    return {"status": "forgotten"}


@router.delete("/memory")
async def forget_everything(db: AsyncSession = Depends(get_db_session),
                            user: CurrentUser = Depends(current_user)):
    await memory_service.clear_facts(db, user.id)
    return {"status": "cleared"}
