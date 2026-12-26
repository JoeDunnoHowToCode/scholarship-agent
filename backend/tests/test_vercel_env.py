"""在 Vercel 的環境啟動（issue #178）：沒有 Redis、Gemini 金鑰、快照檔案，資料庫也還沒連上。

引擎在載入模組時就建好，所以另開一個 Python 程序，環境變數才會從頭讀。
"""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PROGRAM = """
from fastapi.testclient import TestClient
from app.main import app
from app.shared.db import engine
print(engine.url.drivername, type(engine.pool).__name__, TestClient(app).get("/health").status_code)
"""


def start(**env: str) -> str:
    # 1 號埠沒有人在聽：啟動時只要碰到資料庫或 Redis 就會失敗
    nowhere = {"DATABASE_URL": "postgresql://someone:secret@127.0.0.1:1/nothing", "REDIS_URL": "redis://127.0.0.1:1/0"}
    base = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "PYTHONPATH": str(BACKEND)}
    done = subprocess.run([sys.executable, "-c", PROGRAM], env=base | nowhere | env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_starts_on_vercel_with_the_plain_url_neon_gives() -> None:
    # Neon 給的是 postgresql://，要換成 psycopg 3；函式隨時會被暫停，所以不留連線（NullPool）
    assert start(VERCEL="1") == "postgresql+psycopg NullPool 200"


def test_keeps_the_connection_pool_on_the_mac() -> None:
    assert start() == "postgresql+psycopg QueuePool 200"
