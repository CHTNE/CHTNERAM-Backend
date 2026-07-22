from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app.dependencies import CurrentUser, DbSession
from app.models import Branch, Reagent
from app.schemas import BranchIn, BranchOut
from app.services import log_operation

router = APIRouter(prefix="/branches", tags=["分社"])


@router.get("", response_model=list[BranchOut])
def list_branches(_: CurrentUser, db: DbSession) -> list[BranchOut]:
    rows = db.execute(
        select(Branch, func.count(Reagent.id))
        .outerjoin(Reagent, Reagent.branch == Branch.name)
        .group_by(Branch.name)
        .order_by(Branch.name)
    ).all()
    return [
        BranchOut(name=branch.name, created_at=branch.created_at, reagent_count=count)
        for branch, count in rows
    ]


@router.post("", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
def create_branch(payload: BranchIn, user: CurrentUser, db: DbSession) -> BranchOut:
    if db.get(Branch, payload.name):
        raise HTTPException(status_code=409, detail="该分社已存在")
    branch = Branch(name=payload.name)
    db.add(branch)
    log_operation(db, user, "branch.create", f"新建分社「{payload.name}」")
    db.commit()
    db.refresh(branch)
    return BranchOut(name=branch.name, created_at=branch.created_at, reagent_count=0)

