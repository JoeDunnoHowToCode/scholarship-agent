"""資料庫連線：Base、engine 與 Session（ADR-016 PostgreSQL、ADR-017 同步 Session）。"""

import os
from collections.abc import Iterator

from sqlalchemy import Engine, NullPool, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.shared.settings import settings


class Base(DeclarativeBase):
    """所有資料表類別的父類別；Alembic 從 Base.metadata 找出有哪些表。"""


def make_engine(url: str) -> Engine:
    if os.environ.get("VERCEL"):
        # Vercel 的函式隨時會被暫停，留著的連線會斷掉、也占 Neon 的名額：用完就關（NullPool）。
        # 連的是 Neon 的 pooler，同一條連線背後會換人，所以不用伺服器端的預先準備語法
        return create_engine(url, poolclass=NullPool, connect_args={"prepare_threshold": None})
    return create_engine(url)


# engine 管理到資料庫的連線；SessionLocal() 開出一個 Session，代表「一次工作」與它的交易
engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(engine)


def get_session() -> Iterator[Session]:
    """給 FastAPI 用的依賴（dependency）：每個請求開一個 Session，回應完自動關掉。"""
    with SessionLocal() as session:
        yield session
