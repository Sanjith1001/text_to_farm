from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


def add_audit(
    db: AsyncSession,
    *,
    user_id: int,
    action: str,
    form: str,
    record_id: int | None,
    after: dict | None,
    before: dict | None = None,
    llm_provider: str | None = None,
    model_used: str | None = None,
) -> None:
    db.add(AuditLog(
        user_id=user_id, action=action, form=form, record_id=record_id,
        before=before, after=after, llm_provider=llm_provider, model_used=model_used,
    ))
