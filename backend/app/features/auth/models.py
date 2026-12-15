"""users 資料表（ADR-154）：極簡使用者白名單與 Google OIDC 主識別碼。"""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Identity, String
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.db import Base


class User(Base):
    """網站使用者帳號；擁有者固定綁定 id = 1，一般使用者從 id = 2 起算。"""

    __tablename__ = "users"

    # start=2 預留 id = 1 給首次登入的擁有者（沿用既有 user_id = 1 的個人資料與評分），避免自動配號搶走 1 號
    id: Mapped[int] = mapped_column(BigInteger, Identity(start=2), primary_key=True)
    # Google OIDC 的永久帳號識別碼（sub），即使之後改綁定 Email 仍能認出同一個人
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # admin 或 user
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
