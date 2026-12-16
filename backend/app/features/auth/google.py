"""Google OAuth 2.0（OIDC）授權碼流程與 ID Token 驗簽（ADR-154）。"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, cast
from urllib.parse import urlencode

import httpx
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from app.shared.settings import settings


class _VerifyTokenFn(Protocol):
    def __call__(
        self, id_token: str, request: object, audience: str | None = None
    ) -> Mapping[str, object]: ...

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
VALID_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})


class GoogleAuthError(Exception):
    """Google 登入換取或驗證 Token 失敗時拋出的領域例外。"""


@dataclass(frozen=True)
class GoogleIdentity:
    """通過 Google 驗簽後的使用者基本識別資訊。"""

    sub: str
    email: str
    email_verified: bool


def build_google_authorize_url(state: str) -> str:
    """組出導向 Google 同意畫面的授權網址（含 state 防 CSRF）。"""
    client_id = settings.google_oauth_client_id
    redirect_uri = settings.google_oauth_redirect_uri
    if not client_id or not redirect_uri:
        raise GoogleAuthError("Google OAuth client_id 或 redirect_uri 尚未設定")
    query = urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email",
            "state": state,
            "prompt": "select_account",
        }
    )
    return f"{GOOGLE_AUTH_URL}?{query}"


def exchange_and_verify_google_code(code: str) -> GoogleIdentity:
    """用一次性授權碼向 Google 換取 ID Token，並驗證簽章、aud 與 iss。"""
    client_id = settings.google_oauth_client_id
    client_secret = settings.google_oauth_client_secret.get_secret_value() if settings.google_oauth_client_secret else None
    redirect_uri = settings.google_oauth_redirect_uri
    if not client_id or not client_secret or not redirect_uri:
        raise GoogleAuthError("Google OAuth 設定不完整")

    try:
        resp = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise GoogleAuthError("無法連線至 Google Token 端點") from exc

    if resp.status_code != 200:
        raise GoogleAuthError(f"Google Token 交換失敗（HTTP {resp.status_code}）")

    try:
        data = resp.json()
    except ValueError as exc:
        raise GoogleAuthError("Google Token 回應非有效 JSON") from exc
    raw_id_token = data.get("id_token") if isinstance(data, dict) else None
    if not isinstance(raw_id_token, str) or not raw_id_token:
        raise GoogleAuthError("Google 回應缺少 id_token")

    try:
        # verify_oauth2_token 會向 Google 公鑰端點抓憑證（含快取）並驗證 JWT 簽章與 aud
        verify_token = cast(_VerifyTokenFn, google_id_token.verify_oauth2_token)
        claims = verify_token(
            raw_id_token,
            google_requests.Request(),
            audience=client_id,
        )
    except ValueError as exc:
        raise GoogleAuthError("Google ID Token 驗證無效") from exc

    if claims.get("iss") not in VALID_ISSUERS:
        raise GoogleAuthError("Google ID Token 簽發者不符")

    sub = claims.get("sub")
    email = claims.get("email")
    if not isinstance(sub, str) or not sub or not isinstance(email, str) or not email:
        raise GoogleAuthError("Google ID Token 缺少 sub 或 email")

    return GoogleIdentity(
        sub=sub,
        email=email.strip().lower(),
        email_verified=bool(claims.get("email_verified")),
    )
