"""抓取指令（第 2 天）：抓所有該抓的來源，內容變了才存快照（ADR-019、027、028、029）。

用法：uv run python -m app.features.sources.fetch [--limit N] [--unchecked] [--source ID] [--repick] [--shard K/N]

不翻頁的網頁來源（學程網站、Chevening）首頁是新的或變了，就請 AI 從首頁連結挑出申請頁一起抓（ADR-031）。
"""

import argparse
import math
import sys
import zlib
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from email.message import Message
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.fetch.base import (
    BlockedError,
    Fetcher,
    FetchResult,
    PageGone,
    TemporaryFetchError,
)
from app.core.fetch.http import HttpFetcher
from app.core.fetch.text import content_hash, html_to_text, pdf_to_text
from app.core.llm.gemini import GeminiLLM, LLMError, MissingApiKeyError
from app.core.storage.base import SnapshotStore
from app.core.storage.local import LocalSnapshotStore
from app.features.costs.llm import gemini
from app.features.costs.usage import TAIPEI
from app.features.scholarships.models import MAIN_KEY, Scholarship
from app.features.sources.links import Link, candidate_links
from app.features.sources.models import FetchMethod, Snapshot, Source, SourceStatus
from app.features.sources.pagination import missing_pages_warning, pagination_urls
from app.shared.db import SessionLocal
from app.shared.settings import settings

# 原始檔放在 backend/data/snapshots/（ADR-019，不進 git）
SNAPSHOT_DIR = Path(__file__).resolve().parents[3] / "data" / "snapshots"
MAX_PAGES = 50  # 翻頁最多 50 頁，避免無限翻下去
RETIRE_AFTER = timedelta(days=30)  # 這麼久都抓不到的網址不再去抓（11-09 使用者選 C）

# 挑連結的函式：(學程名稱, 首頁網址, 候選連結) → 挑中的網址
LinkPicker = Callable[[str, str, list[Link]], list[str]]


RETRY_DAYS = {"429": 7, "403": 30}  # 被擋後幾天再試（ADR-116）；其他原因（robots.txt、captcha）等人工
PAGINATION_INTERVAL_SECONDS = 15  # 翻頁來源每頁間隔（EACEA 11-18 在每 5 秒一頁時回 429）


def snapshot_store() -> SnapshotStore:
    """快照放在哪裡由設定決定（ADR-155）；讀寫快照一律從這裡拿，不直接碰 SNAPSHOT_DIR。"""
    if settings.snapshot_backend == "local":
        return LocalSnapshotStore(SNAPSHOT_DIR)
    if not settings.gcs_snapshot_bucket:
        # 不退回本機：雲端的硬碟每次重開就清空，快照會不見
        raise RuntimeError("SNAPSHOT_BACKEND=gcs 時，要在設定裡填 GCS_SNAPSHOT_BUCKET")
    from app.core.storage import gcs  # 用到才載入：只用本機時不需要 Google 的套件

    return gcs.GcsSnapshotStore(gcs.open_bucket(settings.gcs_snapshot_bucket), settings.gcs_snapshot_prefix)


def fetch_interval(source: Source) -> float:
    """同一個網站兩次請求至少隔幾秒：翻頁來源一次要抓十幾頁，間隔拉長；其他照設定。"""
    if source.follow_pagination:
        return max(settings.fetch_min_interval_seconds, PAGINATION_INTERVAL_SECONDS)
    return settings.fetch_min_interval_seconds


def retry_on(reason: str, retry_after: str | None, today: date) -> date | None:
    """被擋之後哪天自動再試（ADR-116）；None 代表不再試、等你處理。

    429（太頻繁）一週後、403（拒絕存取）一個月後；robots.txt 禁止與 captcha 照舊等人工（ADR-028）。
    429 時伺服器有說多久後再來（Retry-After），就照它，但至少隔一天、最多七天。
    """
    days = RETRY_DAYS.get(reason)
    if days is None:
        return None
    if reason == "429":
        asked = days_to_wait(retry_after, today)
        if asked is not None:
            days = max(1, min(days, asked))
    return today + timedelta(days=days)


REPICK_AFTER = timedelta(days=30)  # 沒找到日期時，多久重挑一次子頁（「Claude 自行決定」第 4 點）
# 這些原因代表日期可能在沒抓到的子頁（ADR-119）；不用申請、還沒公布、只寫月份的，重挑也找不到
REPICK_REASONS = ("not_found", "elsewhere", "admission_date_elsewhere")


def needs_repick(session: Session, source: Source, now: datetime) -> bool:
    """這個來源的主角沒找到日期、而且 30 天內沒挑過子頁（ADR-119）。"""
    if source.picked_at is not None and now - source.picked_at < REPICK_AFTER:
        return False
    reason = session.scalar(
        select(Scholarship.no_date_reason).where(Scholarship.source_id == source.id, Scholarship.key == MAIN_KEY)
    )
    return reason in REPICK_REASONS


def still_blocked(source: Source, today: date) -> bool:
    """這個來源今天還不能抓：被擋了，而且沒有再試日期（等你處理）或還沒到期（ADR-116）。"""
    if source.manual_reason is None:
        return False
    return source.retry_on is None or today < source.retry_on


def blocked_since(session: Session, since: datetime) -> list[tuple[str, str, date | None]]:
    """since 以後檢查時被擋的來源（每日報告用）：（名稱, 原因, 哪天自動再試；None 是要你處理）。"""
    rows = session.execute(
        select(Source.name, Source.manual_reason, Source.retry_on)
        .where(Source.manual_reason.is_not(None), Source.last_checked_at >= since)
        .order_by(Source.id)
    ).all()
    return [(name, reason or "", retry) for name, reason, retry in rows]


def days_to_wait(retry_after: str | None, today: date) -> int | None:
    """Retry-After 標頭換成天數（無條件進位）：可能是秒數（"3600"）或日期；看不懂就回傳 None。"""
    if not retry_after:
        return None
    text = retry_after.strip()
    if text.isdigit():
        return math.ceil(int(text) / 86400)  # 一天有 86,400 秒
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    return (when.date() - today).days


def report(label: str, detail: str, target: str) -> None:
    print(f"{datetime.now(UTC):%H:%M:%S}  {label:<9}  {detail:<14}  {target}")


def decode_html(result: FetchResult) -> str:
    # 依 Content-Type 標頭的 charset 解碼，沒寫就當 UTF-8
    header = Message()
    header["content-type"] = result.content_type
    return result.content.decode(header.get_content_charset() or "utf-8", "replace")


def save_raw(source: Source, digest: str, result: FetchResult, is_pdf: bool) -> str:
    """把原始檔存進 data/snapshots/<來源 id>/，回傳相對路徑。"""
    extension = "pdf" if is_pdf else "html"
    relative = Path(str(source.id)) / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}_{digest[:12]}.{extension}"
    path = SNAPSHOT_DIR / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(result.content)
    return str(relative)


def latest_snapshot(session: Session, source_id: int, url: str) -> Snapshot | None:
    return session.scalars(
        select(Snapshot)
        .where(Snapshot.source_id == source_id, Snapshot.url == url)
        .order_by(Snapshot.fetched_at.desc())
        .limit(1)
    ).first()


def fetch_source(
    session: Session,
    fetcher: Fetcher,
    source: Source,
    picker: LinkPicker | None = None,
    *,
    repick: bool = False,
) -> None:
    source.last_checked_at = datetime.now(UTC)
    # 要檢查的網址：來源網址、以前快照過的頁面（翻頁遇到 304 也能繼續）、這次找到的翻頁連結
    # 超過 30 天都抓不到的網址（例如換網址前的舊網站、早就消失的子頁）不再去抓（11-09 使用者選 C）
    known = session.scalars(
        select(Snapshot.url)
        .where(Snapshot.source_id == source.id)
        .group_by(Snapshot.url)
        .having(func.max(func.coalesce(Snapshot.seen_at, Snapshot.fetched_at)) >= datetime.now(UTC) - RETIRE_AFTER)
    ).all()
    queue = [source.url, *(url for url in known if url != source.url)]
    # 上次抽取沒找到日期、而且 30 天內沒挑過：首頁沒變也重挑子頁（ADR-119）
    no_date = needs_repick(session, source, datetime.now(UTC))
    seen: set[str] = set()
    checked = 0  # 這次成功檢查到的頁數（200 或 304），漏抓警示用
    while queue and len(seen) < MAX_PAGES:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        latest = latest_snapshot(session, source.id, url)
        try:
            result = fetcher.get(
                url,
                etag=latest.etag if latest else None,
                last_modified=latest.last_modified if latest else None,
            )
        except BlockedError as error:
            source.manual_reason = error.reason  # 界線三：被擋就停（ADR-028）
            # 429、403 記下哪天自動再試；robots.txt、captcha 是 None，等你處理（ADR-116）
            source.retry_on = retry_on(error.reason, error.retry_after, datetime.now(TAIPEI).date())
            report("blocked", error.reason, url)
            return
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            report("error", str(status), url)
            if status >= 500 and url == source.url:
                raise  # 首頁的伺服器出錯：交給呼叫的人決定，背景工作會稍後重試（ADR-056）
            if url == source.url and status in (404, 410):
                # 首頁不見了：學程可能搬家，這天算失敗（11-09 使用者選 C）；以前會默默沿用舊資料
                raise PageGone(url, status) from error
            continue  # 子頁消失了（404）：繼續檢查下一頁
        except httpx.HTTPError as error:
            report("error", type(error).__name__, url)
            if url == source.url:
                raise  # 首頁網路錯誤或逾時：交給呼叫的人決定，背景工作會稍後重試（ADR-056）
            # 子頁或舊網址連不上：跳過這一頁，不讓整個來源失敗（換網址後舊網站常常已經不在，11-09 發現）
            continue

        checked += 1
        now = datetime.now(UTC)
        if result.status == 304:
            if latest is not None:
                latest.seen_at = now  # 沒變也算這一輪還抓得到
            report("unchanged", "304", url)
            continue
        # 依 Content-Type 判斷：網頁來源也可能有 PDF 快照（學程補抓的申請說明，ADR-044）
        is_pdf = source.fetch_method == FetchMethod.PDF or "pdf" in result.content_type
        html = "" if is_pdf else decode_html(result)
        text = pdf_to_text(result.content) if is_pdf else html_to_text(html)
        digest = content_hash(text)
        changed = not (latest and latest.content_hash == digest)
        if not changed:
            if latest is not None:
                latest.seen_at = now
            report("unchanged", digest[:12], url)
        else:
            session.add(
                Snapshot(
                    source_id=source.id,
                    url=url,
                    fetched_at=now,
                    seen_at=now,
                    content_hash=digest,
                    file_path=save_raw(source, digest, result, is_pdf),
                    http_status=result.status,
                    etag=result.etag,
                    last_modified=result.last_modified,
                )
            )
            report("changed" if latest else "new", digest[:12], url)
        # 首頁是新的或變了（或指定 --repick）：請 AI 挑申請頁，加進這次要抓的佇列
        # 目錄這類翻頁來源不挑；學程網站與 Chevening 這類單頁來源都挑
        if (changed or repick or no_date) and picker and not source.follow_pagination and url == source.url and html:
            picks = picker(source.name, result.url, candidate_links(html, result.url))
            source.picked_urls = list(picks)  # 照挑的順序存下來，第一個當官網連結（ADR-113）
            source.picked_at = now
            for picked in picks:
                report("picked", "AI 挑連結", picked)
                if picked not in seen:
                    queue.append(picked)
        if source.follow_pagination and html:
            links = pagination_urls(
                html, result.url, page_zero_is_first=source.page_zero_is_first
            )
            queue.extend(link for link in links if link not in seen)

    # 走到這裡代表這次完整跑完（中途被擋或出錯會提早 return，不比較也不更新）
    if source.retry_on is not None:
        # 被擋後再試成功（ADR-116）：清掉標記，回到每天檢查
        report("unblocked", source.manual_reason or "", source.url)
        source.manual_reason, source.retry_on = None, None
    if source.follow_pagination:
        warning = missing_pages_warning(source.last_page_count, checked)
        if warning:
            report("warning", "漏抓警示", warning)
        source.last_page_count = checked  # 甲：警示後也照常更新，所以只會警示一次


def in_shard(url: str, shard: str) -> bool:
    """依網站分份：同一個網站一定在同一份，所以限速規則（ADR-028）在每個程序裡照樣成立。"""
    index, total = (int(part) for part in shard.split("/"))
    return zlib.crc32((urlsplit(url).hostname or "").encode()) % total == index


def make_picker() -> tuple[LinkPicker | None, GeminiLLM | None]:
    from app.features.sources.pick import pick_links  # 只有挑連結時才需要

    try:
        llm = gemini()
    except MissingApiKeyError as error:
        print(f"{error}；這次不挑連結，只抓首頁", file=sys.stderr)
        return None, None

    def picker(name: str, url: str, links: list[Link]) -> list[str]:
        return pick_links(llm, name, url, links)

    return picker, llm


def main() -> None:
    parser = argparse.ArgumentParser(description="抓取來源、存快照")
    parser.add_argument("--limit", type=int, help="最多抓幾個來源")
    parser.add_argument("--unchecked", action="store_true", help="只抓從來沒檢查過的來源")
    parser.add_argument("--source", type=int, help="只抓這個來源 id")
    parser.add_argument("--repick", action="store_true", help="首頁沒變也重新請 AI 挑連結")
    parser.add_argument(
        "--shard", help="K/N：只抓第 K 份（共 N 份），讓 N 個程序平行抓不同網站，例如 0/4"
    )
    args = parser.parse_args()

    query = (
        select(Source)
        .where(
            Source.enabled.is_(True),
            Source.status == SourceStatus.APPROVED,
            Source.manual_reason.is_(None),
        )
        .order_by(Source.id)
        .limit(args.limit)
    )
    if args.unchecked:
        query = query.where(Source.last_checked_at.is_(None))
    if args.source:
        query = query.where(Source.id == args.source)

    picker, llm = make_picker()
    fetcher = HttpFetcher(settings.fetch_min_interval_seconds)
    try:
        with SessionLocal() as session:
            for source in session.scalars(query).all():
                if args.shard and not in_shard(source.url, args.shard):
                    continue
                print(f"== {source.id} {source.name}")
                try:
                    fetch_source(session, fetcher, source, picker, repick=args.repick)
                except LLMError as error:
                    # 挑連結失敗：整個來源退回（首頁也不存），保持「沒檢查過」，下次重抓時會再挑
                    session.rollback()
                    report("error", "挑連結失敗", f"{source.url} {error}")
                    continue
                except (httpx.HTTPError, TemporaryFetchError) as error:
                    # 伺服器出錯、網路錯誤或 robots.txt 暫時讀不到：這次跳過，已抓到的頁面照樣存，下次再試
                    report("skip", type(error).__name__, source.url)
                session.commit()  # 每個來源各自一個交易：一個出錯不影響其他已存的快照
    finally:
        fetcher.close()
        if llm:
            print(llm.usage_line())


if __name__ == "__main__":
    main()
