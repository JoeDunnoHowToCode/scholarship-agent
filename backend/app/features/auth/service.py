"""使用者帳號服務（ADR-154）：管理員白名單首次登入自動綁定 id = 1。"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.auth.models import User


def upsert_admin_from_google(
    session: Session,
    *,
    sub: str,
    email: str,
    now: datetime | None = None,
) -> User:
    """依 Google sub 與 Email 建立或更新管理員帳號；首次登入自動綁定 id = 1。"""
    normalized_email = email.strip().lower()
    timestamp = now or datetime.now(UTC)

    # 1. 優先依不可變的 google_sub 查找，避免擁有者日後更改 Gmail 主信箱後被鎖定或重複建號
    user = session.scalars(select(User).where(User.google_sub == sub)).first()
    if user is not None:
        user.email = normalized_email
        user.role = "admin"
        session.commit()
        return user

    # 2. 檢查是否已有相同 Email 的紀錄（例如手動建立但尚未綁定 google_sub）
    user = session.scalars(select(User).where(User.email == normalized_email)).first()
    if user is not None:
        user.google_sub = sub
        user.role = "admin"
        session.commit()
        return user

    # 3. 尚未建號：若預留的 id = 1 尚空，優先配發 id = 1 給擁有者以對齊既有個人資料；否則由 DB sequence (>=2) 自動配號
    if session.get(User, 1) is None:
        user = User(
            id=1,
            google_sub=sub,
            email=normalized_email,
            role="admin",
            created_at=timestamp,
        )
    else:
        user = User(
            google_sub=sub,
            email=normalized_email,
            role="admin",
            created_at=timestamp,
        )
    session.add(user)
    session.commit()
    return user
