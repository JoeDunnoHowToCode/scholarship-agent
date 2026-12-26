"""設定：從 backend/.env 與環境變數讀取（pydantic-settings）。"""

from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/.env 的絕對路徑：不管從哪個資料夾執行，都讀同一個檔
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def psycopg_url(url: str) -> str:
    """Neon 給的是 postgresql://…，SQLAlchemy 看到會去找舊的 psycopg2；換成我們裝的 psycopg 3。"""
    scheme, separator, rest = url.partition("://")
    return f"postgresql+psycopg://{rest}" if separator and scheme in ("postgresql", "postgres") else url


class Settings(BaseSettings):
    # hide_input_in_errors：設定出錯時，錯誤訊息不印出輸入的值（.env 裡都是秘密，第 8 天 token 因此外洩過）
    model_config = SettingsConfigDict(env_file=ENV_FILE, hide_input_in_errors=True)

    database_url: Annotated[str, AfterValidator(psycopg_url)] = "postgresql+psycopg://scholar:scholar@localhost:5432/scholar"
    # 可以留空：用到 Gemini 時才檢查，不需要金鑰的步驟照常能跑
    google_api_key: SecretStr | None = None
    # 模型名稱放在設定裡（ADR-015）
    llm_model: str = "gemini-3.5-flash-lite"
    # 每個程序每分鐘最多幾次 Gemini 請求（ADR-042）；平行跑 N 個程序時總量是 N 倍
    llm_requests_per_minute: int = 60
    # 嵌入模型（ADR-050）：維度固定在 scholarships.models.EMBEDDING_DIMENSIONS
    embedding_model: str = "gemini-embedding-2"
    # 同一個網站兩次請求至少間隔幾秒（ADR-028）；robots.txt 的 Crawl-delay 更長就照它
    fetch_min_interval_seconds: float = 5.0
    # 背景工作的佇列（ADR-004、006）：Docker 裡的 Redis，只綁本機
    redis_url: str = "redis://localhost:6379/0"
    # 檢查有沒有網路用的網址（ADR-057）：macOS 自己檢查網路用的；測試時可以換成連不到的網址
    online_check_url: str = "http://captive.apple.com"
    # Telegram 通知（ADR-062、063）：token 由使用者寫進 .env；聊天 ID 由 notify.setup 指令寫入
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None
    # 通知門檻（spec：預設 60 分，適配度）；第 10 天的設定頁再改成網頁可調
    notify_threshold: int = 60
    # 每月 AI 費用上限（新台幣，ADR-049）；第 10 天段 6 的設定頁可以調低，不能超過 7,000
    monthly_cap_ntd: float = 7000
    # Tavily 搜尋（ADR-085）：金鑰由使用者寫進 .env；可以留空，用到搜尋時才檢查
    tavily_api_key: SecretStr | None = None

    # 原文快照放哪裡（ADR-155）：local 是 backend/data/snapshots/；雲端用 gcs，並填 bucket 名稱
    snapshot_backend: Literal["local", "gcs"] = "local"
    gcs_snapshot_bucket: str | None = None
    gcs_snapshot_prefix: str = ""

    # 網站登入驗證（ADR-154）：預設採 fail-closed Google OAuth 白名單；Vercel 禁用 local_owner
    auth_mode: Literal["google", "local_owner"] = "google"
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None
    google_oauth_redirect_uri: str | None = None
    session_secret: SecretStr | None = None
    allowed_admin_emails: str = ""
    session_max_age_seconds: int = 7 * 24 * 3600
    session_cookie_secure: bool = True


settings = Settings()
