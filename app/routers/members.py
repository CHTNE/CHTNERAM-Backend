from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.dependencies import CurrentUser, DbSession
from app.models import User
from app.schemas import UserOut

router = APIRouter(prefix="/members", tags=["成员"])


@router.get("", response_model=list[UserOut])
def list_members(_: CurrentUser, db: DbSession) -> list[User]:
    return list(
        db.scalars(
            select(User).order_by(User.is_admin.desc(), func.lower(User.name), User.id)
        )
    )


@router.get("/{member_id}", response_model=UserOut)
def get_member(member_id: int, _: CurrentUser, db: DbSession) -> User:
    member = db.get(User, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="成员不存在")
    return member
