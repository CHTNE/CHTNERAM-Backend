from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.dependencies import CurrentUser, DbSession
from app.models import Branch, OperationLog, Reagent, User
from app.schemas import OperationOut, OverviewOut

router = APIRouter(prefix="/stats", tags=["概览"])


@router.get("/overview", response_model=OverviewOut)
def overview(user: CurrentUser, db: DbSession) -> OverviewOut:
    reagent_count = db.scalar(select(func.count(Reagent.id))) or 0
    branch_count = db.scalar(select(func.count(Branch.name))) or 0
    exhausted_count = (
        db.scalar(select(func.count(Reagent.id)).where(Reagent.remaining <= 0)) or 0
    )
    user_count = db.scalar(select(func.count(User.id))) if user.is_admin else None
    logs = db.scalars(
        select(OperationLog)
        .options(joinedload(OperationLog.user))
        .order_by(OperationLog.created_at.desc())
        .limit(8)
    ).all()
    recent = [
        OperationOut(
            id=log.id,
            action=log.action,
            summary=log.summary,
            reagent_id=log.reagent_id,
            created_at=log.created_at,
            user_name=log.user.name if log.user else None,
        )
        for log in logs
    ]
    return OverviewOut(
        reagent_count=reagent_count,
        branch_count=branch_count,
        exhausted_count=exhausted_count,
        user_count=user_count,
        recent_operations=recent,
    )

