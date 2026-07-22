from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.dependencies import CurrentUser, DbSession
from app.models import Branch, Invitation, QQBranchBinding, User
from app.schemas import LoginIn, ProfileUpdate, RegisterIn, TokenOut, UserOut
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["认证"])


def issue_token(request: Request, user: User) -> TokenOut:
    settings = request.app.state.settings
    token = create_access_token(user.id, settings.secret_key, settings.access_token_expire_minutes)
    return TokenOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, request: Request, db: DbSession) -> TokenOut:
    if payload.name.lower() == "admin":
        raise HTTPException(status_code=409, detail="该姓名不可注册")
    if db.scalar(select(User).where(User.name == payload.name)):
        raise HTTPException(status_code=409, detail="该姓名已注册")

    invitation = db.scalar(select(Invitation).where(Invitation.code == payload.invitation_code))
    now = datetime.now(UTC).replace(tzinfo=None)
    if (
        invitation is None
        or not invitation.is_active
        or invitation.use_count >= invitation.max_uses
        or (invitation.expires_at is not None and invitation.expires_at <= now)
    ):
        raise HTTPException(status_code=400, detail="邀请码无效、已过期或已用完")

    default_branch = payload.campus if db.get(Branch, payload.campus) else None
    user = User(
        name=payload.name,
        campus=payload.campus,
        password_hash=hash_password(payload.password),
        default_branch=default_branch,
        is_admin=False,
    )
    invitation.use_count += 1
    if invitation.use_count >= invitation.max_uses:
        invitation.is_active = False
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="用户信息与现有记录冲突") from exc
    db.refresh(user)
    return issue_token(request, user)


@router.post("/login", response_model=TokenOut)
def login(payload: LoginIn, request: Request, db: DbSession) -> TokenOut:
    user = db.scalar(select(User).where(User.name == payload.name.strip()))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="姓名或密码错误")
    return issue_token(request, user)


@router.get("/me", response_model=UserOut)
def get_me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserOut)
def update_me(payload: ProfileUpdate, user: CurrentUser, db: DbSession) -> User:
    if "default_branch" in payload.model_fields_set:
        if payload.default_branch and db.get(Branch, payload.default_branch) is None:
            raise HTTPException(status_code=404, detail="默认分社不存在")
        user.default_branch = payload.default_branch

    if "qq" in payload.model_fields_set:
        if payload.qq:
            owner = db.scalar(select(User).where(User.qq == payload.qq, User.id != user.id))
            if owner:
                raise HTTPException(status_code=409, detail="该 QQ 号已被其他用户绑定")
            legacy_binding = db.get(QQBranchBinding, payload.qq)
            if legacy_binding and user.default_branch is None:
                user.default_branch = legacy_binding.branch
        user.qq = payload.qq

    if user.qq and user.default_branch:
        binding = db.get(QQBranchBinding, user.qq)
        if binding:
            binding.branch = user.default_branch
        else:
            db.add(QQBranchBinding(qq=user.qq, branch=user.default_branch))

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="资料与现有记录冲突") from exc
    db.refresh(user)
    return user

