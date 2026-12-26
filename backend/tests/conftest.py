"""全部測試共用的設定。"""

import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine, create_engine, text

from app.features.publish import cloud as publishing
from app.features.sources import fetch
from app.shared.db import engine

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def snapshots_in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """快照資料夾換成這個測試自己的暫存資料夾：不讀也不寫真的 backend/data/snapshots/。"""
    monkeypatch.setattr(fetch, "SNAPSHOT_DIR", tmp_path)


@pytest.fixture(autouse=True)
def no_real_cloud(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """測試讀不到真的 .env.cloud：不會把測試資料送到公開的網站。"""
    monkeypatch.setattr(publishing, "CLOUD_ENV_FILE", tmp_path / ".env.cloud")
    monkeypatch.delenv("CLOUD_DATABASE_DIRECT_URL", raising=False)


def run_sql(statement: str) -> None:
    """CREATE／DROP DATABASE 不能在交易裡跑。"""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(statement))


@pytest.fixture(scope="session")
def template() -> Iterator[str]:
    """套用全部遷移的空資料庫；每個測試從它複製，不用重跑遷移。"""
    name = f"publish_test_{uuid4().hex[:12]}"
    run_sql(f"CREATE DATABASE {name}")
    url = engine.url.set(database=name).render_as_string(hide_password=False)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True,
                   env=os.environ | {"DATABASE_URL": url}, capture_output=True)
    yield name
    run_sql(f"DROP DATABASE {name} WITH (FORCE)")


def copy_of(template: str) -> Iterator[Engine]:
    name = f"publish_test_{uuid4().hex[:12]}"
    run_sql(f"CREATE DATABASE {name} TEMPLATE {template}")
    copied = create_engine(engine.url.set(database=name))
    yield copied
    copied.dispose()
    run_sql(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def mac(template: str) -> Iterator[Engine]:
    yield from copy_of(template)


@pytest.fixture
def cloud(template: str) -> Iterator[Engine]:
    yield from copy_of(template)
