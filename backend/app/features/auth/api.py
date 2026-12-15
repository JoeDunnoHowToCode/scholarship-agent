"""登入認證 API（ADR-154）：Google OAuth 授權碼流程、白名單檢查、Session Cookie 與登出。"""

import hmac
import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.features.auth.deps import OptionalUser, admin_email_list, is_local_owner_mode
from app.features.auth.google import (
    GoogleAuthError,
    build_google_authorize_url,
    exchange_and_verify_google_code,
)
from app.features.auth.service import upsert_admin_from_google
from app.features.auth.session import (
    OAUTH_STATE_COOKIE,
    SESSION_COOKIE,
    create_session_token,
)
from app.shared.db import get_session
from app.shared.settings import settings

DbSession = Annotated[Session, Depends(get_session)]

router = APIRouter(prefix="/api/auth", tags=["認證"])


class AuthUserOut(BaseModel):
    id: int
    email: str
    role: str


class AuthMeOut(BaseModel):
    authenticated: bool
    user: AuthUserOut | None
    auth_mode: Literal["google", "local_owner"]


class LogoutOut(BaseModel):
    ok: bool


def _oauth_configured() -> bool:
    return bool(
        settings.google_oauth_client_id
        and settings.google_oauth_client_secret
        and settings.google_oauth_redirect_uri
        and settings.session_secret
    )


def _cookie_secure() -> bool:
    """直接依環境設定決定 Secure 旗標，避免依賴可被請求偽造的轉發標頭。"""
    return settings.session_cookie_secure


def _clear_state_cookie(response: Response) -> None:
    response.delete_cookie(
        key=OAUTH_STATE_COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
    )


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
def auth_login() -> RedirectResponse:
    """產生一次性加密 state 並導向 Google 登入同意畫面；缺設定採 fail-closed 回 503。"""
    if not _oauth_configured():
        raise HTTPException(status_code=503, detail="Google OAuth 或 Session 金鑰尚未設定")
    state = secrets.token_urlsafe(32)
    resp = RedirectResponse(url=build_google_authorize_url(state), status_code=302)
    resp.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=state,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        path="/",
    )
    return resp


@router.get("/callback")
def auth_callback(
    request: Request,
    session: DbSession,
    code: str | None = None,
    state: str | None = None,
) -> Response:
    """驗證防 CSRF state、換取 Google ID Token、核對白名單並發放全新 Session Cookie。"""
    if not _oauth_configured():
        raise HTTPException(status_code=503, detail="Google OAuth 或 Session 金鑰尚未設定")

    cookie_state = request.cookies.get(OAUTH_STATE_COOKIE)
    if not code or not state or not cookie_state or not hmac.compare_digest(cookie_state, state):
        bad_state = JSONResponse({"detail": "登入狀態驗證失敗，請重新登入"}, status_code=400)
        _clear_state_cookie(bad_state)
        return bad_state

    try:
        identity = exchange_and_verify_google_code(code)
    except GoogleAuthError:
        failed = JSONResponse({"detail": "Google 登入驗證失敗，請重試"}, status_code=401)
        _clear_state_cookie(failed)
        return failed

    whitelist = admin_email_list(settings.allowed_admin_emails)
    if not identity.email_verified or identity.email.strip().lower() not in whitelist:
        forbidden = JSONResponse({"detail": "此 Google 帳號不在管理員白名單內"}, status_code=403)
        _clear_state_cookie(forbidden)
        return forbidden

    user = upsert_admin_from_google(session, sub=identity.sub, email=identity.email)
    secret = settings.session_secret.get_secret_value() if settings.session_secret else ""
    token = create_session_token(user.id, user.role, secret, settings.session_max_age_seconds)

    ok_resp = RedirectResponse(url="/", status_code=302)
    _clear_state_cookie(ok_resp)
    ok_resp.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=settings.session_max_age_seconds,
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
        path="/",
    )
    return ok_resp


@router.post("/logout", response_model=LogoutOut)
def auth_logout(response: Response) -> LogoutOut:
    """清除 Session Cookie 登出。"""
    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_cookie_secure(),
    )
    return LogoutOut(ok=True)
