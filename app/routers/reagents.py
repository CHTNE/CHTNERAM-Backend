import math

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select

from app.dependencies import CurrentUser, DbSession
from app.models import Branch, Reagent
from app.schemas import (
    DuplicateMode,
    MoveIn,
    QuantityIn,
    ReagentBatchCreate,
    ReagentBatchOut,
    ReagentCreate,
    ReagentOut,
    ReagentPage,
    ReagentUpdate,
    TakeIn,
)
from app.services import (
    convert_quantity,
    format_quantity,
    generate_reagent_id,
    log_operation,
)

router = APIRouter(prefix="/reagents", tags=["试剂"])


def get_reagent_or_404(db: DbSession, reagent_id: str) -> Reagent:
    reagent = db.get(Reagent, reagent_id)
    if reagent is None:
        raise HTTPException(status_code=404, detail="未找到该试剂")
    return reagent


def converted_or_400(quantity: float, unit: str, target_unit: str) -> float:
    converted = convert_quantity(quantity, unit, target_unit)
    if converted is None:
        raise HTTPException(status_code=400, detail="质量单位与体积单位不可互相换算")
    return converted


def prepare_reagent(
    payload: ReagentCreate, user: CurrentUser, db: DbSession
) -> tuple[Reagent, str]:
    if db.get(Branch, payload.branch) is None:
        raise HTTPException(status_code=404, detail=f"分社「{payload.branch}」不存在，请先创建分社")
    existing = db.scalars(
        select(Reagent).where(
            func.lower(Reagent.name) == payload.name.lower(),
            Reagent.branch == payload.branch,
        )
    ).all()
    if existing and payload.duplicate_mode == DuplicateMode.reject:
        raise HTTPException(
            status_code=409,
            detail={
                "message": f"「{payload.branch}」已存在同名试剂「{payload.name}」",
                "matches": [item.id for item in existing],
            },
        )
    if existing and payload.duplicate_mode == DuplicateMode.overwrite:
        reagent = existing[0]
        reagent.remaining = payload.remaining
        reagent.unit = payload.unit
        reagent.purity = payload.purity
        reagent.manufacturer = payload.manufacturer
        action = "reagent.overwrite"
        summary = f"覆盖「{reagent.name}」为 {format_quantity(reagent.remaining, reagent.unit)}"
    else:
        name = payload.name
        if existing and payload.duplicate_mode == DuplicateMode.create_copy:
            all_names = {
                value.lower()
                for value in db.scalars(
                    select(Reagent.name).where(Reagent.branch == payload.branch)
                )
            }
            suffix = 1
            while f"{name}-{suffix}".lower() in all_names:
                suffix += 1
            name = f"{name}-{suffix}"
        reagent = Reagent(
            id=generate_reagent_id(db),
            name=name,
            branch=payload.branch,
            remaining=payload.remaining,
            unit=payload.unit,
            purity=payload.purity,
            manufacturer=payload.manufacturer,
        )
        db.add(reagent)
        action = "reagent.create"
        summary = f"添加「{name}」{format_quantity(payload.remaining, payload.unit)}"
    log_operation(db, user, action, summary, reagent.id)
    return reagent, action


@router.get("", response_model=ReagentPage)
def list_reagents(
    _: CurrentUser,
    db: DbSession,
    search: str | None = None,
    branch: str | None = None,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=50, ge=1, le=200),
) -> ReagentPage:
    filters = []
    if branch:
        filters.append(Reagent.branch == branch)
    if search and search.strip():
        keyword = f"%{search.strip()}%"
        filters.append(or_(Reagent.name.ilike(keyword), Reagent.id.ilike(keyword)))

    total = db.scalar(select(func.count(Reagent.id)).where(*filters)) or 0
    items = db.scalars(
        select(Reagent)
        .where(*filters)
        .order_by(Reagent.branch, Reagent.name, Reagent.id)
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    return ReagentPage(
        items=list(items),
        total=total,
        page=page,
        size=size,
        pages=max(1, math.ceil(total / size)),
    )


@router.post("/batch", response_model=ReagentBatchOut, status_code=status.HTTP_201_CREATED)
def create_reagents_batch(
    payload: ReagentBatchCreate, user: CurrentUser, db: DbSession
) -> ReagentBatchOut:
    imported: list[Reagent] = []
    created = 0
    overwritten = 0
    for item in payload.items:
        reagent, action = prepare_reagent(item, user, db)
        imported.append(reagent)
        created += action == "reagent.create"
        overwritten += action == "reagent.overwrite"
        # Session autoflush is disabled. Flushing here lets later rows detect
        # duplicates created earlier in the same transaction.
        db.flush()
    db.commit()
    for reagent in {item.id: item for item in imported}.values():
        db.refresh(reagent)
    return ReagentBatchOut(
        created=created,
        overwritten=overwritten,
        items=imported,
    )


@router.get("/{reagent_id}", response_model=ReagentOut)
def get_reagent(reagent_id: str, _: CurrentUser, db: DbSession) -> Reagent:
    return get_reagent_or_404(db, reagent_id)


@router.post("", response_model=ReagentOut, status_code=status.HTTP_201_CREATED)
def create_reagent(payload: ReagentCreate, user: CurrentUser, db: DbSession) -> Reagent:
    reagent, _ = prepare_reagent(payload, user, db)
    db.commit()
    db.refresh(reagent)
    return reagent


@router.patch("/{reagent_id}", response_model=ReagentOut)
def update_reagent(
    reagent_id: str, payload: ReagentUpdate, user: CurrentUser, db: DbSession
) -> Reagent:
    reagent = get_reagent_or_404(db, reagent_id)
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("name", reagent.name) is None or changes.get("unit", reagent.unit) is None:
        raise HTTPException(status_code=422, detail="名称和单位不可清空")
    if "unit" in changes and "remaining" not in changes:
        raise HTTPException(status_code=422, detail="修改单位时必须同时提交对应余量")
    for field, value in changes.items():
        setattr(reagent, field, value)
    log_operation(db, user, "reagent.update", f"修改「{reagent.name}」信息", reagent.id, changes)
    db.commit()
    db.refresh(reagent)
    return reagent


@router.delete("/{reagent_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reagent(
    reagent_id: str, user: CurrentUser, db: DbSession, response: Response
) -> Response:
    reagent = get_reagent_or_404(db, reagent_id)
    log_operation(db, user, "reagent.delete", f"删除「{reagent.name}」", reagent.id)
    db.delete(reagent)
    db.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/{reagent_id}/take", response_model=ReagentOut)
def take_reagent(
    reagent_id: str, payload: TakeIn, user: CurrentUser, db: DbSession
) -> Reagent:
    reagent = get_reagent_or_404(db, reagent_id)
    if reagent.remaining <= 0:
        raise HTTPException(status_code=409, detail="该试剂余量已为 0")
    quantity = (
        reagent.remaining
        if payload.take_all
        else converted_or_400(payload.quantity or 0, payload.unit or reagent.unit, reagent.unit)
    )
    if quantity > reagent.remaining:
        raise HTTPException(
            status_code=409,
            detail=f"余量不足，当前仅有 {format_quantity(reagent.remaining, reagent.unit)}",
        )
    reagent.remaining -= quantity
    log_operation(
        db,
        user,
        "reagent.take",
        f"领用「{reagent.name}」{format_quantity(quantity, reagent.unit)}",
        reagent.id,
    )
    db.commit()
    db.refresh(reagent)
    return reagent


@router.post("/{reagent_id}/return", response_model=ReagentOut)
def return_reagent(
    reagent_id: str, payload: QuantityIn, user: CurrentUser, db: DbSession
) -> Reagent:
    reagent = get_reagent_or_404(db, reagent_id)
    quantity = converted_or_400(payload.quantity, payload.unit, reagent.unit)
    reagent.remaining += quantity
    log_operation(
        db,
        user,
        "reagent.return",
        f"补充「{reagent.name}」{format_quantity(quantity, reagent.unit)}",
        reagent.id,
    )
    db.commit()
    db.refresh(reagent)
    return reagent


@router.post("/{reagent_id}/move", response_model=ReagentOut)
def move_reagent(
    reagent_id: str, payload: MoveIn, user: CurrentUser, db: DbSession
) -> Reagent:
    source = get_reagent_or_404(db, reagent_id)
    if payload.destination_branch == source.branch:
        raise HTTPException(status_code=400, detail="源分社和目的分社不能相同")
    if db.get(Branch, payload.destination_branch) is None:
        raise HTTPException(status_code=404, detail="目的分社不存在")
    quantity = (
        source.remaining
        if payload.move_all
        else converted_or_400(payload.quantity or 0, payload.unit or source.unit, source.unit)
    )
    if quantity <= 0:
        raise HTTPException(status_code=400, detail="调拨数量必须大于 0")
    if quantity > source.remaining:
        raise HTTPException(status_code=409, detail="源分社余量不足")

    destination = db.scalar(
        select(Reagent).where(
            func.lower(Reagent.name) == source.name.lower(),
            Reagent.branch == payload.destination_branch,
            Reagent.unit == source.unit,
            Reagent.purity == source.purity,
            Reagent.manufacturer == source.manufacturer,
        )
    )
    source.remaining -= quantity
    if destination:
        destination.remaining += quantity
    else:
        destination = Reagent(
            id=generate_reagent_id(db),
            name=source.name,
            branch=payload.destination_branch,
            remaining=quantity,
            unit=source.unit,
            purity=source.purity,
            manufacturer=source.manufacturer,
        )
        db.add(destination)
    log_operation(
        db,
        user,
        "reagent.move",
        (
            f"从「{source.branch}」调拨 {format_quantity(quantity, source.unit)}"
            f"「{source.name}」到「{payload.destination_branch}」"
        ),
        source.id,
        {"destination_reagent_id": destination.id},
    )
    db.commit()
    db.refresh(destination)
    return destination
