"""分享連結預覽圖、HTML meta、robots.txt 與 sitemap.xml（issue #203）。"""

import struct
from pathlib import Path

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
