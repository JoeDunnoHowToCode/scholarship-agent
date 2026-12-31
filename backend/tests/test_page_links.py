"""分享到社群平台的頁面連結（issue #192）：抓取程式送 Accept: */*，也要拿到 index.html 才讀得到 og:title。

main.py 啟動時就依自己的位置找 dist，所以把 app/ 與 prompts/ 複製到暫存資料夾，旁邊放假的 dist，再另開一個 Python 程序；
不管這台電腦有沒有建置過 frontend/dist，結果都一樣。
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
PAGE = "<title>fake index</title>"
PROGRAM = """
import json, sys
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app, follow_redirects=False)
answers = []
for method, path, accept in json.loads(sys.argv[1]):
    request = client.build_request(method, path)
    del request.headers["accept"]  # TestClient 會自己加 */*，拿掉才測得到「沒有 Accept」
    if accept:
        request.headers["accept"] = accept
    answer = client.send(request)
    answers.append([answer.status_code, answer.headers.get("content-type", ""), answer.text])
print(json.dumps(answers))
"""
Ask = tuple[str, str, str | None]  # 方法、路徑、Accept（None 是不送）


def ask(folder: Path, *asks: Ask, built: bool = True, vercel: bool = False) -> list[tuple[int, str, str]]:
    backend = folder / "backend"
    shutil.copytree(BACKEND / "app", backend / "app", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(BACKEND / "prompts", backend / "prompts")  # 啟動時就會讀提示詞
    if built:
        dist = backend / "dist" if vercel else folder / "frontend" / "dist"
        dist.mkdir(parents=True)
        (dist / "index.html").write_text(PAGE)
    env = {
        "PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "PYTHONPATH": str(backend),
        # 1 號埠沒有人在聽：這些請求都不該碰到資料庫
        "DATABASE_URL": "postgresql://someone:secret@127.0.0.1:1/nothing", "REDIS_URL": "redis://127.0.0.1:1/0",
    } | ({"VERCEL": "1"} if vercel else {})
    done = subprocess.run([sys.executable, "-c", PROGRAM, json.dumps(asks)], cwd=backend, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return [(status, kind, body) for status, kind, body in json.loads(done.stdout)]


@pytest.mark.parametrize("vercel", [False, True])
def test_page_links_give_the_page_whatever_the_accept_header(tmp_path: Path, vercel: bool) -> None:
    pages = ("/scholarships", "/scholarships/70", "/about")
    gets: list[Ask] = [("GET", page, accept) for page in pages for accept in ("*/*", None, "text/html")]
    heads: list[Ask] = [("HEAD", page, "*/*") for page in pages]
    answers = ask(tmp_path, *gets, *heads, vercel=vercel)

    html = "text/html; charset=utf-8"
    # issue #203：/scholarships 與 /about 會換成各自標題；/scholarships/70 連不到資料庫時維持原 PAGE
    expected = {
        "/scholarships": "<title>獎學金 · 沒錢也要飛</title>",
        "/scholarships/70": PAGE,
        "/about": "<title>關於 · 沒錢也要飛</title>",
    }
    assert answers == [(200, html, expected[page]) for method, page, _ in gets] + [(200, html, "")] * len(heads)


def test_everything_else_is_still_404(tmp_path: Path) -> None:
    paths = ("/api/nothing", "/assets/missing.js", "/no-such-page", "/scholarships/abc", "/docs", "/openapi.json")
    answers = ask(tmp_path, *[("GET", path, "*/*") for path in paths], vercel=True)

    assert {path: status for path, (status, _, _) in zip(paths, answers, strict=True)} == dict.fromkeys(paths, 404)


def test_page_links_are_not_in_the_api_definition(tmp_path: Path) -> None:
    # 出現在 OpenAPI 定義裡，前端的 schema.d.ts 就會跟著變
    [(status, _, body)] = ask(tmp_path, ("GET", "/openapi.json", "*/*"))

    assert status == 200
    assert [path for path in json.loads(body)["paths"] if not path.startswith("/api/")] == ["/health"]


def test_starts_without_the_built_pages(tmp_path: Path) -> None:
    answers = ask(tmp_path, ("GET", "/health", "*/*"), ("GET", "/scholarships", "*/*"), built=False)

    assert [status for status, _, _ in answers] == [200, 404]
