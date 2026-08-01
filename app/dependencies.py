import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database import get_db
from app.models import User
from app.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)
DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    request: Request,
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="登录状态无效或已过期",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    settings: Settings = request.app.state.settings
    user_id = decode_access_token(credentials.credentials, settings.secret_key)
    if user_id is None:
        raise unauthorized
    user = db.get(User, user_id)
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="仅管理员可执行此操作")
    return user


AdminUser = Annotated[User, Depends(require_admin)]


def require_plugin_api_key(
    request: Request,
    plugin_key: Annotated[str | None, Header(alias="X-CHTNERAM-Plugin-Key")] = None,
) -> None:
    configured_key = request.app.state.settings.plugin_api_key
    if not configured_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="插件 API 未启用",
        )
    if plugin_key is None or not secrets.compare_digest(plugin_key, configured_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="插件密钥无效",
        )


PluginAccess = Annotated[None, Depends(require_plugin_api_key)]


def get_plugin_qq(
    _: PluginAccess,
    qq: Annotated[str | None, Header(alias="X-CHTNERAM-QQ")] = None,
) -> str:
    value = (qq or "").strip()
    if not value.isdigit() or not 5 <= len(value) <= 12:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="缺少有效的 QQ 号请求头",
        )
    return value


PluginQQ = Annotated[str, Depends(get_plugin_qq)]


def get_plugin_user(qq: PluginQQ, db: DbSession) -> User:
    user = db.scalar(select(User).where(User.qq == qq))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="当前 QQ 尚未绑定用户，请先使用 /ram bindqq <姓名>",
        )
    return user


PluginUser = Annotated[User, Depends(get_plugin_user)]
