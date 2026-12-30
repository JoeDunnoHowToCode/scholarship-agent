"""分享連結預覽圖、HTML meta、robots.txt 與 sitemap.xml（issue #203）。"""

import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.features.auth.session import SESSION_COOKIE
from app.main import app
from app.shared.settings import settings

ROOT = Path(__file__).resolve().parents[2]
OG_IMAGE_PATH = ROOT / "frontend" / "public" / "og-image.png"


def test_og_image_is_1200x630_png() -> None:
    assert OG_IMAGE_PATH.is_file(), f"找不到全站分享預覽圖：{OG_IMAGE_PATH}"
    data = OG_IMAGE_PATH.read_bytes()
    # PNG 檔頭簽名為 8 bytes，接著是 IHDR chunk（長度 4 bytes + "IHDR" 4 bytes + 寬 4 bytes + 高 4 bytes）
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (1200, 630)


def test_robots_txt_allows_public_pages_and_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "google")
    client = TestClient(app)

    res = client.get("/robots.txt")
    assert res.status_code == 200
    assert res.headers["content-type"] == "text/plain; charset=utf-8"
    assert "User-agent: *" in res.text
    assert "Allow: /" in res.text
    assert "Disallow: /api/" not in res.text
    assert "Sitemap: https://nomoneyfly.vercel.app/sitemap.xml" in res.text
    assert res.headers["cache-control"].startswith("public, max-age=0, s-maxage=")

    head = client.head("/robots.txt")
    assert head.status_code == 200
    assert head.headers["content-type"] == "text/plain; charset=utf-8"
    assert head.text == ""

    # 帶登入 Cookie 或 local_owner 模式不進 CDN 快取
    signed_in = TestClient(app, cookies={SESSION_COOKIE: "anything"}).get("/robots.txt")
    assert signed_in.headers["cache-control"] == "private, no-store"
    monkeypatch.setattr(settings, "auth_mode", "local_owner")
    assert client.get("/robots.txt").headers["cache-control"] == "private, no-store"

    # 不出現在 OpenAPI 定義裡
    openapi = client.get("/openapi.json").json()
    assert "/robots.txt" not in openapi["paths"]
