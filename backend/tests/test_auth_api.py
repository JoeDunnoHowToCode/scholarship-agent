"""Google OAuth 認證、保護區權限與公開獎學金去個資 API 測試（ADR-154）。"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Self
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.features.auth import api as auth_api
from app.features.auth.models import User
from app.features.auth.session import (
    OAUTH_STATE_COOKIE,
    SESSION_COOKIE,
    create_session_token,
    verify_session_token,
)
from app.features.matching.models import Match
from app.features.profiles.models import Profile
from app.features.scholarships import api as scholarships_api
from app.features.scholarships.models import Change, Scholarship
from app.features.sources.models import Source, SourceKind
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


@dataclass(frozen=True)
class _FakeGoogleIdentity:
    sub: str
    email: str
    email_verified: bool = True


def _configure_oauth(monkeypatch: pytest.MonkeyPatch, allowed_emails: str = "owner@example.com") -> str:
    secret = "test-session-secret-0123456789abcdef"
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setattr(settings, "auth_mode", "google")
    monkeypatch.setattr(settings, "google_oauth_client_id", "gid-client-123")
    monkeypatch.setattr(settings, "google_oauth_client_secret", SecretStr("gsec-client-456"))
    monkeypatch.setattr(settings, "google_oauth_redirect_uri", "https://testserver/api/auth/callback")
    monkeypatch.setattr(settings, "session_secret", SecretStr(secret))
    monkeypatch.setattr(settings, "allowed_admin_emails", allowed_emails)
    monkeypatch.setattr(settings, "session_cookie_secure", True)
    return secret


def _cookie_header(resp: Any, name: str) -> str:
    for header in resp.headers.get_list("set-cookie"):
        if header.startswith(f"{name}="):
            return str(header)
    raise AssertionError(f"回應缺少 Set-Cookie: {name}")


def test_protection_non_admin_role_returns_403(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = _configure_oauth(monkeypatch)
    viewer = User(google_sub="sub-viewer", email="viewer@example.com", role="user", created_at=datetime.now(UTC))
    db.add(viewer)
    db.flush()
    assert viewer.id >= 2

    client = _client()
    # 即使 Cookie 內舊 payload 寫 admin，後端也必須查資料庫最新 role 決定放行
    token = create_session_token(viewer.id, "admin", secret, 3600)
    client.cookies.set(SESSION_COOKIE, token)

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["authenticated"] is True
    assert me.json()["user"] == {"id": viewer.id, "email": "viewer@example.com", "role": "user"}

    assert client.get("/api/profile").status_code == 403
    assert client.get("/api/settings").status_code == 403
    assert client.post("/api/scholarships/1/seen").status_code == 403


def test_oauth_login_sets_state_cookie_and_redirects_to_google(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_oauth(monkeypatch)
    client = _client()

    resp = client.get("/api/auth/login", follow_redirects=False)
    assert resp.status_code == 302

    location = urlparse(resp.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == "https://accounts.google.com/o/oauth2/v2/auth"
    query = parse_qs(location.query)
    assert query["client_id"] == ["gid-client-123"]
    assert query["redirect_uri"] == ["https://testserver/api/auth/callback"]
    assert query["response_type"] == ["code"]
    assert {"openid", "email"} <= set(query["scope"][0].split())
    state = query["state"][0]
    assert len(state) >= 16

    cookie_line = _cookie_header(resp, OAUTH_STATE_COOKIE).lower()
    assert f"{OAUTH_STATE_COOKIE}={state}".lower() in cookie_line
    assert "httponly" in cookie_line
    assert "samesite=lax" in cookie_line
    assert "secure" in cookie_line


def test_oauth_callback_rejects_missing_or_mismatched_state(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_oauth(monkeypatch)

    client_missing = _client()
    missing_resp = client_missing.get("/api/auth/callback?code=abc&state=xyz", follow_redirects=False)
    assert missing_resp.status_code == 400

    client_mismatch = _client()
    client_mismatch.cookies.set(OAUTH_STATE_COOKIE, "expected-state")
    mismatch_resp = client_mismatch.get("/api/auth/callback?code=abc&state=wrong-state", follow_redirects=False)
    assert mismatch_resp.status_code == 400
    cleared_line = _cookie_header(mismatch_resp, OAUTH_STATE_COOKIE).lower()
    assert "max-age=0" in cleared_line


def test_oauth_callback_rejects_non_whitelisted_or_unverified_email_with_403(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_oauth(monkeypatch, allowed_emails="owner@example.com")
    assert hasattr(auth_api, "exchange_and_verify_google_code"), "auth.api 尚未串接 Google token 交換驗證"

    for fake_user in (
        _FakeGoogleIdentity(sub="sub-stranger", email="stranger@example.com", email_verified=True),
        _FakeGoogleIdentity(sub="sub-owner-1", email="owner@example.com", email_verified=False),
    ):
        monkeypatch.setattr(auth_api, "exchange_and_verify_google_code", lambda _code, u=fake_user: u)
        client = _client()
        login = client.get("/api/auth/login", follow_redirects=False)
        assert login.status_code == 302
        state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]

        cb = client.get(f"/api/auth/callback?code=auth-code&state={state}", follow_redirects=False)
        assert cb.status_code == 403
        assert db.scalars(select(User)).all() == []
        assert SESSION_COOKIE not in client.cookies


def test_oauth_callback_first_login_binds_owner_id_1_and_sequence_starts_at_2(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_oauth(monkeypatch, allowed_emails="owner@example.com")
    assert hasattr(auth_api, "exchange_and_verify_google_code"), "auth.api 尚未串接 Google token 交換驗證"
    monkeypatch.setattr(
        auth_api,
        "exchange_and_verify_google_code",
        lambda _code: _FakeGoogleIdentity(sub="sub-owner-1", email="Owner@Example.com", email_verified=True),
    )
    client = _client()
    login = client.get("/api/auth/login", follow_redirects=False)
    assert login.status_code == 302
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]

    cb = client.get(f"/api/auth/callback?code=good-code&state={state}", follow_redirects=False)
    assert cb.status_code == 302
    assert cb.headers["location"] == "/"

    session_header = _cookie_header(cb, SESSION_COOKIE).lower()
    assert "httponly" in session_header
    assert "samesite=lax" in session_header
    assert "secure" in session_header

    owner = db.get(User, 1)
    assert owner is not None
    assert owner.google_sub == "sub-owner-1"
    assert owner.email == "owner@example.com"
    assert owner.role == "admin"

    # 不指定 id 新增第二筆資料，驗證 identity sequence 從 2 起算不會撞號
    other = User(google_sub="sub-other", email="other@example.com", role="user", created_at=datetime.now(UTC))
    db.add(other)
    db.flush()
    assert other.id >= 2

    me = client.get("/api/auth/me").json()
    assert me == {
        "authenticated": True,
        "user": {"id": 1, "email": "owner@example.com", "role": "admin"},
        "auth_mode": "google",
    }
    assert client.get("/api/settings").status_code == 200


def test_oauth_relogin_matches_google_sub_and_rotates_session_cookie(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_oauth(monkeypatch, allowed_emails="owner@example.com,new-owner@example.com")
    assert hasattr(auth_api, "exchange_and_verify_google_code"), "auth.api 尚未串接 Google token 交換驗證"
    client = _client()

    monkeypatch.setattr(
        auth_api,
        "exchange_and_verify_google_code",
        lambda _code: _FakeGoogleIdentity(sub="sub-owner-1", email="owner@example.com", email_verified=True),
    )
    login1 = client.get("/api/auth/login", follow_redirects=False)
    state1 = parse_qs(urlparse(login1.headers["location"]).query)["state"][0]
    cb1 = client.get(f"/api/auth/callback?code=c1&state={state1}", follow_redirects=False)
    assert cb1.status_code == 302
    cookie1 = client.cookies.get(SESSION_COOKIE)
    assert cookie1 is not None

    monkeypatch.setattr(
        auth_api,
        "exchange_and_verify_google_code",
        lambda _code: _FakeGoogleIdentity(sub="sub-owner-1", email="New-Owner@Example.com", email_verified=True),
    )
    login2 = client.get("/api/auth/login", follow_redirects=False)
    state2 = parse_qs(urlparse(login2.headers["location"]).query)["state"][0]
    cb2 = client.get(f"/api/auth/callback?code=c2&state={state2}", follow_redirects=False)
    assert cb2.status_code == 302
    cookie2 = client.cookies.get(SESSION_COOKIE)
    assert cookie2 is not None
    assert cookie2 != cookie1

    users = db.scalars(select(User)).all()
    assert len(users) == 1
    assert users[0].id == 1
    assert users[0].email == "new-owner@example.com"


def test_session_rejects_tampered_or_expired_cookie_and_logout_clears_session(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = _configure_oauth(monkeypatch)
    owner = User(id=1, google_sub="sub-1", email="owner@example.com", role="admin", created_at=datetime.now(UTC))
    db.add(owner)
    db.flush()

    valid = create_session_token(1, "admin", secret, 3600)
    assert verify_session_token(valid, "wrong-secret") is None

    # 竄改簽章
    tampered_sig = f"{valid[:-1]}{'A' if valid[-1] != 'A' else 'B'}"
    bad_client = _client()
    bad_client.cookies.set(SESSION_COOKIE, tampered_sig)
    assert bad_client.get("/api/settings").status_code == 401
    assert bad_client.get("/api/auth/me").json()["authenticated"] is False

    # 過期權杖
    expired = create_session_token(1, "admin", secret, max_age=-1)
    expired_client = _client()
    expired_client.cookies.set(SESSION_COOKIE, expired)
    assert expired_client.get("/api/settings").status_code == 401
    assert expired_client.get("/api/auth/me").json()["authenticated"] is False

    # 有效權杖登入後登出
    client = _client()
    client.cookies.set(SESSION_COOKIE, valid, domain="testserver.local")
    assert client.get("/api/settings").status_code == 200
    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}
    assert SESSION_COOKIE not in client.cookies
    assert client.get("/api/settings").status_code == 401
    assert client.get("/api/auth/me").json()["authenticated"] is False


def _seed_personal_scholarship(db: Session, unique_tag: str) -> Scholarship:
    source = Source(
        name=f"Public Test Source {unique_tag}",
        url=f"https://public-test-{unique_tag}.example/",
        kind=SourceKind.UNIVERSITY,
    )
    db.add(source)
    db.flush()

    scholarship = Scholarship(
        source_id=source.id,
        name=f"UniqueGrant-{unique_tag}",
        countries=["FR"],
        degrees=["master"],
        nationality_scope="all",
        nationalities=[],
        extracted={},
    )
    db.add(scholarship)
    db.flush()

    db.execute(delete(Profile).where(Profile.user_id == 1))
    db.add(
        Profile(
            user_id=1,
            nationality="TW",
            target_degree="master",
            current_major="Computer Science",
            target_fields=["AI"],
            target_countries=["FR"],
            version=2,
            updated_at=datetime.now(UTC),
        )
    )
    db.add(
        Match(
            user_id=1,
            scholarship_id=scholarship.id,
            category_name="General",
            total=88.0,
            cap=None,
            checks={"time": {"result": "pass", "reason": "開放申請中"}},
            sub_scores={},
            unclear=["degree"],
            failed=[],
            profile_version=1,
            computed_at=datetime.now(UTC),
        )
    )
    db.add(
        Change(
            scholarship_id=scholarship.id,
            field="degrees",
            old_value=["bachelor"],
            new_value=["master"],
            changed_at=datetime.now(UTC),
        )
    )
    db.flush()
    return scholarship


def test_public_scholarships_list_strips_personal_data_and_skips_embedder(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_oauth(monkeypatch)
    unique_tag = uuid4().hex[:10]
    row = _seed_personal_scholarship(db, unique_tag)

    def _forbid_embedder(*_args: object, **_kwargs: object) -> Any:
        pytest.fail("公開搜尋不得建立 GeminiEmbedder")

    monkeypatch.setattr(scholarships_api, "GeminiEmbedder", _forbid_embedder)
    client = _client()

    listed = client.get("/api/scholarships")
    assert listed.status_code == 200
    body = listed.json()
    assert body["scores_outdated"] is False
    item = next(r for r in body["rows"] if r["id"] == row.id)
    assert item["score"] is None
    assert item["category"] is None
    assert item["group"] is None
    assert item["time_reason"] is None
    assert item["unclear"] == []
    assert item["failed"] == []
    assert item["has_unseen_changes"] is False

    searched = client.get("/api/scholarships", params={"q": unique_tag})
    assert searched.status_code == 200
    search_body = searched.json()
    assert search_body["semantic"] is False
    assert [r["id"] for r in search_body["rows"]] == [row.id]


def test_public_scholarship_detail_strips_scores_and_unseen_flags(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_oauth(monkeypatch)
    row = _seed_personal_scholarship(db, uuid4().hex[:10])
    client = _client()

    detail = client.get(f"/api/scholarships/{row.id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["scores"] == []
    assert body["has_unseen_changes"] is False
    assert len(body["changes"]) == 1
    assert all(change["unseen"] is False for change in body["changes"])


def test_admin_scholarships_keep_scores_and_unseen_bell(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = _configure_oauth(monkeypatch)
    owner = User(id=1, google_sub="sub-1", email="owner@example.com", role="admin", created_at=datetime.now(UTC))
    db.add(owner)
    row = _seed_personal_scholarship(db, uuid4().hex[:10])

    client = _client()
    client.cookies.set(SESSION_COOKIE, create_session_token(1, "admin", secret, 3600), domain="testserver.local")

    listed = client.get("/api/scholarships")
    assert listed.status_code == 200
    body = listed.json()
    assert body["scores_outdated"] is True
    item = next(r for r in body["rows"] if r["id"] == row.id)
    assert item["score"] == 88.0
    assert item["category"] == "General"
    assert item["group"] == "pass"
    assert item["time_reason"] == "開放申請中"
    assert item["unclear"] == ["degree"]
    assert item["has_unseen_changes"] is True

    detail = client.get(f"/api/scholarships/{row.id}")
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["has_unseen_changes"] is True
    assert len(detail_body["scores"]) == 1
    assert detail_body["scores"][0]["total"] == 88.0
    assert [c["unseen"] for c in detail_body["changes"]] == [True]
