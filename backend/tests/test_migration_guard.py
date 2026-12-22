"""worktree 不能對本機真實資料庫 scholar 套用遷移（ADR-166）。

真的執行 alembic 指令，但連接埠用沒有程式在聽的 1：防護壞掉時只會「連線被拒」，絕不會碰到真實資料庫。
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
REAL_DB = "postgresql+psycopg://scholar:scholar@localhost:1/scholar"
TEST_DB = "postgresql+psycopg://scholar:scholar@localhost:1/scholar_t143"


def run_alembic(repo: Path, url: str, *args: str) -> str:
    """在假的 repo 裡跑 alembic，回傳全部輸出；連不到資料庫，所以每個指令都該失敗。"""
    shutil.copytree(BACKEND / "migrations", repo / "backend" / "migrations")
    shutil.copy(BACKEND / "alembic.ini", repo / "backend")
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(repo / "backend" / "alembic.ini"), *args],
        cwd=BACKEND, env={**os.environ, "DATABASE_URL": url}, capture_output=True, text=True, timeout=60, check=False,
    )
    assert result.returncode != 0
    return result.stdout + result.stderr


@pytest.mark.parametrize("args", [("upgrade", "head"), ("downgrade", "-1"), ("stamp", "head")])
def test_worktree_cannot_change_real_db(tmp_path: Path, args: tuple[str, ...]) -> None:
    (tmp_path / ".git").write_text("gitdir: /somewhere/.git/worktrees/x\n")  # worktree 的 .git 是檔案
    output = run_alembic(tmp_path, REAL_DB, *args)
    assert "worktree 不能對本機真實資料庫 scholar 套用遷移" in output
    assert "DATABASE_URL=" in output  # 訊息要教人怎麼改用測試資料庫


@pytest.mark.parametrize(
    ("in_worktree", "url", "args"),
    [
        (True, TEST_DB, ("upgrade", "head")),  # 測試資料庫可以改
        (True, REAL_DB, ("current",)),  # 唯讀指令可以連真實資料庫
        (False, REAL_DB, ("upgrade", "head")),  # main checkout 與 CI 的 .git 是資料夾
    ],
)
def test_guard_lets_safe_cases_through(
    tmp_path: Path, in_worktree: bool, url: str, args: tuple[str, ...]
) -> None:
    git = tmp_path / ".git"
    if in_worktree:
        git.write_text("gitdir: /somewhere/.git/worktrees/x\n")
    else:
        git.mkdir()
    output = run_alembic(tmp_path, url, *args)
    # 走到「連線被拒」才算沒被擋：只檢查沒有防護訊息的話，其他錯誤也會通過
    assert "OperationalError" in output
    assert "套用遷移" not in output
