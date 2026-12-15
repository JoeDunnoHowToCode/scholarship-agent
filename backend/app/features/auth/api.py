"""登入認證 API（ADR-154）：目前階段提供身分查詢與 OAuth 登入入口（缺設定採 fail-closed 回 503）。"""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.features.auth.deps import OptionalUser, is_local_owner_mode
from app.shared.settings import settings

router = APIRouter(prefix="/api/auth", tags=["認證"])


class AuthUserOut(BaseModel):
    id: int
    email: str
    role: str


class AuthMeOut(BaseModel):
    authenticated: bool
    user: AuthUserOut | None
    auth_mode: Literal["google", "local_owner"]


@router.get("/me", response_model=AuthMeOut)
def auth_me(user: OptionalUser) -> AuthMeOut:
    """回傳目前登入狀態供前端切換公開／管理介面；未登入時不會報錯。"""
    mode: Literal["google", "local_owner"] = "local_owner" if is_local_owner_mode() else "google"
    if user is None:
        return AuthMeOut(authenticated=False, user=None, auth_mode=mode)
    return AuthMeOut(
        authenticated=True,
        user=AuthUserOut(id=user.id, email=user.email, role=user.role),
        auth_mode=mode,
    )


@router.get("/login")
def auth_login() -> dict[str, str]:
    """未設齊 Google OAuth 與 Session 金鑰時一律 503 fail-closed 拒絕登入流程。"""
    if (
        not settings.google_oauth_client_id
        or not settings.google_oauth_client_secret
        or not settings.google_oauth_redirect_uri
        or not settings.session_secret
    ):
        raise HTTPException(status_code=503, detail="Google OAuth 或 Session 金鑰尚未設定")
    raise HTTPException(status_code=501, detail="Google OAuth 重新導向將於下一切片完成")
