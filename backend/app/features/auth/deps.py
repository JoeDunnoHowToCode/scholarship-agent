"""FastAPI 認證與權限依賴（ADR-154）：預設採 fail-closed。"""

import os
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.features.auth.models import User
from app.features.auth.session import SESSION_COOKIE, verify_session_token
from app.shared.db import get_session
from app.shared.settings import settings

DbSession = Annotated[Session, Depends(get_session)]


@dataclass(frozen=True)
class AuthUser:
    """已登入使用者的簡要身分（不直接外露 ORM 物件）。"""

    id: int
    email: str
    role: str


def admin_email_list(raw: str) -> list[str]:
    """將逗號分隔的白名單 Email 正規化為小寫清單。"""
    return [item.strip().lower() for item in raw.split(",") if item.strip()]


def is_local_owner_mode() -> bool:
    """僅在本機開發明確設定 auth_mode=local_owner 且不在 Vercel 上執行時才放行單機擁有者。"""
    if os.environ.get("VERCEL"):
        return False
    return settings.auth_mode == "local_owner"


def optional_user(request: Request, session: DbSession) -> AuthUser | None:
    """讀取目前請求的使用者；未登入、驗簽失敗、過期或無效一律回傳 None。"""
    if is_local_owner_mode():
        return AuthUser(id=1, email="local-owner@localhost", role="admin")
    token = request.cookies.get(SESSION_COOKIE)
    secret = settings.session_secret.get_secret_value() if settings.session_secret else ""
    if not token or not secret:
        return None
    payload = verify_session_token(token, secret)
    if payload is None:
        return None
    # 永遠從資料庫讀取最新角色，避免管理員被降權後舊 Cookie 繼續放行
    row = session.get(User, payload.user_id)
    if row is None:
        return None
    return AuthUser(id=row.id, email=row.email, role=row.role)


OptionalUser = Annotated[AuthUser | None, Depends(optional_user)]


def require_admin(user: OptionalUser) -> AuthUser:
    """保護區強制依賴：未登入回 401，非白名單管理員回 403。"""
    if user is None:
        raise HTTPException(status_code=401, detail="請先登入管理員帳號")
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="沒有管理員權限")
    return user


AdminUser = Annotated[AuthUser, Depends(require_admin)]
