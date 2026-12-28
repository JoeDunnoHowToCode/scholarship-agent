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
from app.main import FRONTEND_DIST, app
from app.shared.db import engine
print(engine.url.drivername, type(engine.pool).__name__, TestClient(app).get("/health").status_code, FRONTEND_DIST)
"""
DOCS_PROGRAM = """
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)
print(*(client.get(path).status_code for path in ("/docs", "/redoc", "/openapi.json")))
"""


def start(program: str = PROGRAM, **env: str) -> str:
    # 1 號埠沒有人在聽：啟動時只要碰到資料庫或 Redis 就會失敗
    nowhere = {"DATABASE_URL": "postgresql://someone:secret@127.0.0.1:1/nothing", "REDIS_URL": "redis://127.0.0.1:1/0"}
    base = {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "PYTHONPATH": str(BACKEND)}
    done = subprocess.run([sys.executable, "-c", program], env=base | nowhere | env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def test_starts_on_vercel_with_the_plain_url_neon_gives() -> None:
    # Neon 給的是 postgresql://，要換成 psycopg 3；函式隨時會被暫停，所以不留連線（NullPool）
    # Vercel 的專案根目錄是 backend/，網頁要建置在裡面（vercel.json），CDN 才拿得到
    assert start(VERCEL="1") == f"postgresql+psycopg NullPool 200 {BACKEND / 'dist'}"


def test_keeps_the_connection_pool_and_the_built_pages_on_the_mac() -> None:
    assert start() == f"postgresql+psycopg QueuePool 200 {BACKEND.parent / 'frontend' / 'dist'}"


def test_hides_api_docs_on_vercel() -> None:
    # 公開網站不顯示互動式 API 文件與 OpenAPI 定義；本機開發與 app.export_openapi 仍照常運作
    assert start(DOCS_PROGRAM, VERCEL="1") == "404 404 404"


def test_keeps_api_docs_on_the_mac() -> None:
    assert start(DOCS_PROGRAM) == "200 200 200"
