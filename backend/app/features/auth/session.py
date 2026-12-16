"""HMAC-SHA256 簽章 Session Cookie 工具（ADR-154）。"""

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass

SESSION_COOKIE = "sa_session"
OAUTH_STATE_COOKIE = "sa_oauth_state"


@dataclass(frozen=True)
class SessionPayload:
    """通過驗簽且尚未過期的 Session 內容。"""

    user_id: int
    role: str
    exp: int


def _sign(payload_b64: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii")


def create_session_token(
    user_id: int,
    role: str,
    secret: str,
    max_age: int,
    *,
    now: int | None = None,
) -> str:
    """產生含隨機 nonce 的 HMAC-SHA256 簽章權杖；每次重新登入都會得到不同字串以防 session fixation。"""
    if not secret:
        raise ValueError("session_secret 不可為空")
    issued_at = int(time.time()) if now is None else now
    body = {
        "uid": user_id,
        "role": role,
        "exp": issued_at + max_age,
        "nonce": secrets.token_urlsafe(16),
    }
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(raw).decode("ascii")
    return f"{payload_b64}.{_sign(payload_b64, secret)}"


def verify_session_token(
    token: str,
    secret: str,
    *,
    now: int | None = None,
) -> SessionPayload | None:
    """以常數時間 compare_digest 驗簽並檢查效期；無效或過期一律回傳 None。"""
    if not token or not secret:
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    payload_b64, sig = parts
    expected = _sign(payload_b64, secret)
    # 使用 compare_digest 避免簽章比對的計時攻擊
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        decoded = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
        data = json.loads(decoded.decode("utf-8"))
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    uid = data.get("uid")
    role = data.get("role")
    exp = data.get("exp")
    if (
        not isinstance(uid, int)
        or isinstance(uid, bool)
        or not isinstance(role, str)
        or not isinstance(exp, int)
        or isinstance(exp, bool)
    ):
        return None
    current_time = int(time.time()) if now is None else now
    if exp <= current_time:
        return None
    return SessionPayload(user_id=uid, role=role, exp=exp)
