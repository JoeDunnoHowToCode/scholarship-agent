"""Google OAuth 認證、保護區權限與公開獎學金去個資 API 測試（ADR-154）。"""

from collections.abc import Iterator
from typing import Any, Self

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.features.auth.models import User
from app.main import app
from app.shared.db import SessionLocal, get_session
from app.shared.settings import settings


class NoCommit:
    """將 API 的 commit 轉為 flush，測試結束整筆交易回滾，不污染開發資料庫。"""

    def __init__(self, session: Session) -> None:
        self.session = session

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def commit(self) -> None:
        self.session.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.session, name)


@pytest.fixture
def db() -> Iterator[Session]:
    session = SessionLocal()
    # 先清空本交易視角內的 users，確保所有測試從乾淨的使用者表開始
    session.execute(delete(User))
    app.dependency_overrides[get_session] = lambda: NoCommit(session)
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.rollback()
        session.close()


def _client() -> TestClient:
    """每個測試獨立建立用戶端，避免跨測試殘留 Cookie。"""
    return TestClient(app, base_url="https://testserver")


def test_protection_unauthenticated_returns_401_and_health_is_public(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    if hasattr(settings, "auth_mode"):
        monkeypatch.setattr(settings, "auth_mode", "google")
    monkeypatch.delenv("VERCEL", raising=False)
    client = _client()

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"authenticated": False, "user": None, "auth_mode": "google"}

    protected: list[tuple[str, str, dict[str, Any] | None]] = [
        ("GET", "/api/profile", None),
        (
            "PUT",
            "/api/profile",
            {
                "nationality": "TW",
                "target_degree": "master",
                "current_major": None,
                "target_fields": [],
                "target_countries": [],
            },
        ),
        ("GET", "/api/profile/countries", None),
        ("GET", "/api/matches", None),
        ("POST", "/api/ask", {"question": "推薦法國碩士獎學金"}),
        ("GET", "/api/events", None),
        ("GET", "/api/settings", None),
        ("PUT", "/api/settings", {"notify_threshold": 60, "monthly_cap_ntd": 5000}),
        ("POST", "/api/settings/breaker/reset", None),
        ("GET", "/api/discovery/sources", None),
        ("PATCH", "/api/discovery/sources/1", {"enabled": True}),
        ("GET", "/api/settings/review", None),
        ("POST", "/api/settings/review/1", {"action": "keep"}),
        ("GET", "/api/costs", None),
        ("GET", "/api/agent-runs", None),
        ("GET", "/api/agent-runs/1/steps", None),
        ("POST", "/api/scholarships/1/seen", None),
    ]
    for method, path, payload in protected:
        resp = client.request(method, path, json=payload) if payload is not None else client.request(method, path)
        assert resp.status_code == 401, f"{method} {path} 應回 401，實際為 {resp.status_code}"


def test_fail_closed_auth_login_returns_503_when_oauth_unconfigured(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert hasattr(settings, "auth_mode"), "Settings 尚未定義認證設定欄位"
    monkeypatch.setattr(settings, "auth_mode", "google")
    monkeypatch.setattr(settings, "google_oauth_client_id", None)
    monkeypatch.setattr(settings, "google_oauth_client_secret", None)
    monkeypatch.setattr(settings, "google_oauth_redirect_uri", None)
    monkeypatch.setattr(settings, "session_secret", None)
    client = _client()

    login = client.get("/api/auth/login", follow_redirects=False)
    assert login.status_code == 503
    assert client.get("/api/settings").status_code == 401


def test_protection_vercel_blocks_local_owner_mode(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert hasattr(settings, "auth_mode"), "Settings 尚未定義 auth_mode"
    monkeypatch.setattr(settings, "auth_mode", "local_owner")
    client = _client()

    monkeypatch.delenv("VERCEL", raising=False)
    assert client.get("/api/settings").status_code == 200
    me_local = client.get("/api/auth/me").json()
    assert me_local["authenticated"] is True
    assert me_local["user"]["role"] == "admin"

    monkeypatch.setenv("VERCEL", "1")
    assert client.get("/api/settings").status_code == 401
    me_vercel = client.get("/api/auth/me").json()
    assert me_vercel["authenticated"] is False
    assert me_vercel["user"] is None
