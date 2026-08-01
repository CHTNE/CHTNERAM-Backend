from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.dependencies import DbSession, PluginAccess, PluginQQ, PluginUser
from app.models import Branch, OperationLog, QQBranchBinding, User
from app.routers import branches, reagents
from app.schemas import (
    BranchIn,
    BranchOut,
    MoveIn,
    OperationOut,
    PluginBindIn,
    PluginDefaultBranchIn,
    PluginIdentityOut,
    QuantityIn,
    ReagentCreate,
    ReagentOut,
    ReagentPage,
    ReagentUpdate,
    TakeIn,
    UserOut,
)

router = APIRouter(prefix="/plugin", tags=["AstrBot 插件"])


@router.get("/health")
def plugin_health(_: PluginAccess) -> dict[str, str]:
    return {"status": "ok"}


@router.get("/me", response_model=PluginIdentityOut)
def get_plugin_identity(qq: PluginQQ, db: DbSession) -> PluginIdentityOut:
    user = db.scalar(select(User).where(User.qq == qq))
    return PluginIdentityOut(
        qq=qq,
        user=UserOut.model_validate(user) if user is not None else None,
    )


@router.post("/bind", response_model=PluginIdentityOut)
def bind_plugin_identity(payload: PluginBindIn, qq: PluginQQ, db: DbSession) -> PluginIdentityOut:
    current = db.scalar(select(User).where(User.qq == qq))
    if current is not None:
        if current.name != payload.name:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"该 QQ 已绑定用户「{current.name}」，不能重复绑定",
            )
        return PluginIdentityOut(qq=qq, user=UserOut.model_validate(current))

    user = db.scalar(select(User).where(User.name == payload.name))
    if user is None:
        raise HTTPException(status_code=404, detail="未找到该姓名对应的用户")
    if user.qq is not None and user.qq != qq:
        raise HTTPException(status_code=409, detail="该用户已绑定其他 QQ 号")

    user.qq = qq
    legacy_binding = db.get(QQBranchBinding, qq)
    if legacy_binding is not None and user.default_branch is None:
        user.default_branch = legacy_binding.branch
    if user.default_branch:
        if legacy_binding is None:
            db.add(QQBranchBinding(qq=qq, branch=user.default_branch))
        else:
            legacy_binding.branch = user.default_branch
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="QQ 绑定与现有记录冲突") from exc
    db.refresh(user)
    return PluginIdentityOut(qq=qq, user=UserOut.model_validate(user))


@router.patch("/me/default-branch", response_model=PluginIdentityOut)
def set_plugin_default_branch(
    payload: PluginDefaultBranchIn,
    qq: PluginQQ,
    user: PluginUser,
    db: DbSession,
) -> PluginIdentityOut:
    if payload.branch and db.get(Branch, payload.branch) is None:
        raise HTTPException(status_code=404, detail="默认分社不存在")
    user.default_branch = payload.branch
    binding = db.get(QQBranchBinding, qq)
    if payload.branch:
        if binding is None:
            db.add(QQBranchBinding(qq=qq, branch=payload.branch))
        else:
            binding.branch = payload.branch
    elif binding is not None:
        db.delete(binding)
    db.commit()
    db.refresh(user)
    return PluginIdentityOut(qq=qq, user=UserOut.model_validate(user))


@router.get("/branches", response_model=list[BranchOut])
def list_plugin_branches(_: PluginAccess, db: DbSession) -> list[BranchOut]:
    return branches.list_branches(_, db)


@router.post("/branches", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
def create_plugin_branch(payload: BranchIn, user: PluginUser, db: DbSession) -> BranchOut:
    return branches.create_branch(payload, user, db)


@router.get("/reagents", response_model=ReagentPage)
def list_plugin_reagents(
    access: PluginAccess,
    db: DbSession,
    search: str | None = None,
    branch: str | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=10, ge=1, le=200),
) -> ReagentPage:
    return reagents.list_reagents(access, db, search, branch, page, size)


@router.get("/reagents/{reagent_id}", response_model=ReagentOut)
def get_plugin_reagent(reagent_id: str, access: PluginAccess, db: DbSession) -> ReagentOut:
    return reagents.get_reagent(reagent_id, access, db)


@router.get("/reagents/{reagent_id}/operations", response_model=list[OperationOut])
def list_plugin_reagent_operations(
    reagent_id: str,
    _: PluginAccess,
    db: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
) -> list[OperationOut]:
    logs = db.scalars(
        select(OperationLog)
        .where(OperationLog.reagent_id == reagent_id)
        .options(joinedload(OperationLog.user))
        .order_by(OperationLog.created_at.desc(), OperationLog.id.desc())
        .limit(limit)
    ).all()
    return [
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


@router.post("/reagents", response_model=ReagentOut, status_code=status.HTTP_201_CREATED)
def create_plugin_reagent(payload: ReagentCreate, user: PluginUser, db: DbSession) -> ReagentOut:
    return reagents.create_reagent(payload, user, db)


@router.patch("/reagents/{reagent_id}", response_model=ReagentOut)
def update_plugin_reagent(
    reagent_id: str, payload: ReagentUpdate, user: PluginUser, db: DbSession
) -> ReagentOut:
    return reagents.update_reagent(reagent_id, payload, user, db)


@router.delete("/reagents/{reagent_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_plugin_reagent(
    reagent_id: str, user: PluginUser, db: DbSession, response: Response
) -> Response:
    return reagents.delete_reagent(reagent_id, user, db, response)


@router.post("/reagents/{reagent_id}/take", response_model=ReagentOut)
def take_plugin_reagent(
    reagent_id: str, payload: TakeIn, user: PluginUser, db: DbSession
) -> ReagentOut:
    return reagents.take_reagent(reagent_id, payload, user, db)


@router.post("/reagents/{reagent_id}/return", response_model=ReagentOut)
def return_plugin_reagent(
    reagent_id: str, payload: QuantityIn, user: PluginUser, db: DbSession
) -> ReagentOut:
    return reagents.return_reagent(reagent_id, payload, user, db)


@router.post("/reagents/{reagent_id}/move", response_model=ReagentOut)
def move_plugin_reagent(
    reagent_id: str, payload: MoveIn, user: PluginUser, db: DbSession
) -> ReagentOut:
    return reagents.move_reagent(reagent_id, payload, user, db)
