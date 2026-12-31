"""抽取指令（第 3 天）：把每個來源最新的快照抽成獎學金、類別與文件清單（ADR-008、031、034、037）。

用法：uv run python -m app.features.scholarships.extract [--source ID ...] [--force] [--limit N] [--shard K/N] [--max-cost NT$] [--cycles-only] [--rules-only] [--amounts-only] [--backfill-amounts] [--backfill-summary]

- 網頁：每頁的可見文字合併後整份抽（ADR-034：一般網頁整頁讀）；學程補抓的 PDF 轉錄後當成一頁（ADR-044）
- PDF 與很長的網頁：切段 → 第一輪列大綱 → 第二輪逐節抽 → 程式合併
- 最後都經過驗證者，再把獎學金、類別、文件清單在同一個交易裡整批重寫
"""

import argparse
import re
import sys
import unicodedata
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session, aliased

from app.core import prompts
from app.core.fetch.text import decode_snapshot, html_to_text, pdf_to_text
from app.core.llm.gemini import GeminiLLM, LLMError, MissingApiKeyError
from app.features.costs.llm import gemini
from app.features.documents.chunking import chunk_html, chunk_transcript, group_sections
from app.features.documents.transcribe import transcribe
from app.features.scholarships import (
    amounts,
    changes,
    countries,
    cycles,
    groups,
    manual,
    merge,
    relevance,
    retry,
    rules,
    scope,
    textdiff,
    verify,
)
from app.features.scholarships.models import (
    MAIN_KEY,
    OPENS_YEAR_INFERRED,
    Change,
    Cycle,
    Requirement,
    Scholarship,
    ScholarshipCategory,
    ScholarshipStatus,
    main_of,
)
from app.features.scholarships.schemas import (
    AmountDraft,
    AmountList,
    CategoryDraft,
    Outline,
    ScholarshipDraft,
    WindowDraft,
    section_schema,
)
from app.features.scholarships.summary import (
    ensure_summary,
    needs_summary,
    reusable_summary,
)
from app.features.scholarships.taiwan import closed_to_taiwan
from app.features.sources.catalogue import CATALOGUE_URL
from app.features.sources.fetch import in_shard, latest_snapshot, snapshot_store
from app.features.sources.models import Discovery, FetchMethod, Snapshot, Source
from app.shared.db import SessionLocal
from app.shared.settings import settings

# 提示詞版本：改了提示詞就要改號碼；和快照雜湊、模型一起決定要不要重抽（ADR-013）
PROMPT_VERSION = "extract-21"  # 12-22：移除獎學金中文名稱（ADR-164）
OUTLINE_VERSION = "outline-14"  # 12-22：移除獎學金中文名稱（ADR-164）
SECTION_VERSION = "section-16"
# 只補金額的提示詞（ADR-074）；改了提示詞就要改號碼
AMOUNTS_VERSION = "amounts-1"
SEEN_WINDOW = timedelta(days=7)  # 抽取只用這麼多天內還抓得到的網址（11-09 使用者選 C）
# 網頁合併後超過這個長度才切段（docs/day-03.md「Claude 自行決定」第 6 點）
LONG_TEXT_CHARS = 100_000


AMOUNTS_PROMPT = prompts.load(AMOUNTS_VERSION)  # 文字在 backend/prompts/（ADR-088）

EXTRACT_PROMPT = prompts.load(PROMPT_VERSION)  # 文字在 backend/prompts/（ADR-088）

OUTLINE_PROMPT = prompts.load(OUTLINE_VERSION)  # 文字在 backend/prompts/（ADR-088）

SECTION_PROMPT = prompts.load(SECTION_VERSION)  # 文字在 backend/prompts/（ADR-088）
# 一頁有好幾個獎學金時（ADR-108），其他的各抽一次：這段放在抽取提示詞前面，只抽指定的那一個
FOCUS_VERSION = "focus-1"
FOCUS_PROMPT = prompts.load(FOCUS_VERSION)
# 核對沒過就把錯誤拋回 AI 重抽一次（ADR-111）：這段放在抽取提示詞最前面
RETRY_VERSION = "retry-1"
RETRY_PROMPT = prompts.load(RETRY_VERSION)
MAX_OTHERS = 5  # 一頁最多另外抽幾個（控制費用；「Claude 自行決定」）
YEAR_IN_TEXT = re.compile(r"\b(19|20)\d{2}\b")  # 引用裡有沒有寫西元年份（例如 2027）


def documents(session: Session, source: Source) -> list[Snapshot]:
    """這個來源每個網址最新的快照；內容一樣的頁面只留一份（例如同一頁的不同分頁標籤）。"""
    urls = session.scalars(
        select(Snapshot.url).where(Snapshot.source_id == source.id).distinct()
    ).all()
    # 首頁排第一，其他照網址排序，讓輸入順序固定
    ordered = sorted(urls, key=lambda url: (url != source.url, url))
    latest = [s for url in ordered if (s := latest_snapshot(session, source.id, url))]
    # 只用最近一輪還抓得到的網址（11-09 使用者選 C）：換網址前的舊網站、消失的子頁不再混進抽取；
    # 容許 7 天，某天子頁剛好逾時也不會被排除
    seen = [s.seen_at or s.fetched_at for s in latest]
    if seen:
        newest = max(seen)
        latest = [s for s in latest if (s.seen_at or s.fetched_at) >= newest - SEEN_WINDOW]
    unique: dict[str, Snapshot] = {}
    for snapshot in latest:
        unique.setdefault(snapshot.content_hash, snapshot)
    return list(unique.values())


def snapshot_text(session: Session, source_id: int, hashes: list[str]) -> str:
    """這些內容雜湊（抽取結果的 meta.snapshots）對應的原文：網頁取可見文字、PDF 用 pdfplumber，
    和抽取時核對用的原文一樣。核對變更時用來找回上一版網頁（ADR-064）。"""
    store = snapshot_store()
    texts: list[str] = []
    for digest in hashes:
        snapshot = session.scalars(
            select(Snapshot).where(Snapshot.source_id == source_id, Snapshot.content_hash == digest).limit(1)
        ).first()
        if snapshot is None:
            continue  # 快照紀錄不見了：少了這一頁的原文，那一頁的引用就當成找不到
        data = store.read_bytes(snapshot.file_path)
        texts.append(pdf_to_text(data) if snapshot.file_path.endswith(".pdf") else html_to_text(decode_snapshot(data)))
    return "\n\n".join(texts)


def relevance_fingerprint(session: Session, source_id: int, hashes: list[str]) -> str:
    """這些快照裡和獎學金有關的段落的指紋（ADR-079）：網頁依標題切段，PDF 用 pdfplumber 的原文切段。"""
    store = snapshot_store()
    chunks = []
    for digest in hashes:
        snapshot = session.scalars(
            select(Snapshot).where(Snapshot.source_id == source_id, Snapshot.content_hash == digest).limit(1)
        ).first()
        if snapshot is None:
            continue  # 快照紀錄不見了：少了這一頁，指紋會不同，就會重抽（比較保守）
        data = store.read_bytes(snapshot.file_path)
        chunks += chunk_transcript(pdf_to_text(data)) if snapshot.file_path.endswith(".pdf") else chunk_html(decode_snapshot(data))
    return relevance.fingerprint(chunks)


def stored_quotes(extracted: dict[str, Any]) -> list[tuple[str, str]]:
    """已存的原文引用：截止日、國籍、學位（核對變更用的同一批），加上金額與人工欄位附的。
    每一句附上它屬於哪個欄位，欄位名和人工修正用的一樣（manual.py）。"""
    fields = {"nationality": "nationality_scope", "degrees": "degrees", "windows": "windows"}
    quotes = [(field, q) for field, key in fields.items() for q in changes._quotes(key, extracted)]
    quotes += [("amounts", a["evidence"]) for a in extracted.get("amounts") or [] if a.get("evidence")]
    return quotes + manual.quotes(extracted)


def vanished_quotes(extracted: dict[str, Any], old_text: str, new_text: str) -> list[tuple[str, str]]:
    """網頁改版後不見的（欄位, 引用）。本來就不在舊原文的不算；原本逐字找得到、
    新版只剩寬鬆找法拼得出來的也算不見（例如舊日期被拿去當第二輪的截止日）。"""
    lost = [
        (field, quote) for field, quote in stored_quotes(extracted)
        if changes._found(quote, new_text) < changes._found(quote, old_text)
    ]
    return list(dict.fromkeys(lost))  # 人工欄位的引用在抽取結果裡也有一份，只列一次


def extract_web(
    llm: GeminiLLM, snapshots: list[Snapshot], focus: str | None = None, problems: list[str] | None = None
) -> tuple[ScholarshipDraft, str, dict[str, Any]]:
    """網頁（加上補抓的 PDF）：回傳（初稿, 核對用的原文, 額外紀錄）。
    focus：同一頁的其他獎學金（ADR-108），只抽這一個；只用在整份抽的網頁。"""
    pages: dict[str, str] = {}  # 網址 → 給 AI 讀的文字
    raws: list[str] = []  # 核對用的原文：網頁的可見文字、PDF 的 pdfplumber 原文
    htmls: list[str] = []
    unverified: list[str] = []
    store = snapshot_store()
    for snapshot in snapshots:
        if snapshot.file_path.endswith(".pdf"):
            # ADR-044：學程的 PDF 照 ADR-037 轉錄，pdfplumber 原文當核對基準
            transcript, missing = transcribe(llm, store, snapshot.file_path)
            pages[snapshot.url] = transcript
            raws.append(pdf_to_text(store.read_bytes(snapshot.file_path)))
            unverified += missing
        else:
            html = decode_snapshot(store.read_bytes(snapshot.file_path))
            htmls.append(html)
            pages[snapshot.url] = html_to_text(html)
            raws.append(pages[snapshot.url])
    text = "\n\n".join(f"=== 頁面：{url} ===\n{body}" for url, body in pages.items())
    extra: dict[str, Any] = {"unverified_numbers": unverified} if unverified else {}
    if len(text) <= LONG_TEXT_CHARS:
        prompt = (
            (RETRY_PROMPT.format(problems="\n".join(problems)) if problems else "")  # 重抽時（ADR-111）
            + (FOCUS_PROMPT.format(name=focus) if focus else "")
            + EXTRACT_PROMPT.format(text=text)
        )
        return llm.extract(prompt, ScholarshipDraft), "\n\n".join(raws), {"mode": "whole", **extra}
    chunks = [chunk for html in htmls for chunk in chunk_html(html)]
    chunks += [c for url, body in pages.items() if url.endswith(".pdf") for c in chunk_transcript(body)]
    draft, long_extra = extract_long(llm, text, group_sections(chunks))
    return draft, "\n\n".join(raws), {**long_extra, **extra}


def extract_pdf(llm: GeminiLLM, snapshot: Snapshot) -> tuple[ScholarshipDraft, str, dict[str, Any]]:
    """PDF：Gemini 轉錄（ADR-037）→ 切段 → 兩輪抽取 → 合併；核對用 pdfplumber 原文。"""
    store = snapshot_store()
    transcript, unverified = transcribe(llm, store, snapshot.file_path)
    sections = group_sections(chunk_transcript(transcript))
    draft, extra = extract_long(llm, transcript, sections)
    raw = pdf_to_text(store.read_bytes(snapshot.file_path))
    return draft, raw, {**extra, "unverified_numbers": unverified}


def extract_long(
    llm: GeminiLLM, full_text: str, sections: list[str]
) -> tuple[ScholarshipDraft, dict[str, Any]]:
    """長文件兩輪抽取（docs/day-03.md「Claude 自行決定」第 8 點）。"""
    outline = llm.extract(OUTLINE_PROMPT.format(text=full_text), Outline)
    categories = "、".join(outline.category_names) or "（只有一種）"
    facts = [
        llm.extract(
            SECTION_PROMPT.format(name=outline.name, categories=categories, text=text),
            section_schema(outline.category_names),  # ADR-045：類別名稱變成選單
        )
        for text in sections
    ]
    result = merge.merge_sections(outline, facts)
    return result.draft, {
        "mode": "sections",
        "sections": len(sections),
        "conflicts": result.conflicts,
        "warnings": result.warnings,
    }


def save_cycles(
    session: Session,
    row: Scholarship,
    windows: list[WindowDraft],
    statuses: list[str],
    offered: str = "unclear",
    how_to_apply: str = "unclear",
) -> None:
    """申請期整批重寫（ADR-047）。預估的申請期是從真的申請期算出來的，也一起刪掉，
    之後由 cycles 指令依新的資料重新產生，才不會留下依舊資料算出來的預估。"""
    now = datetime.now(UTC)
    session.execute(delete(Cycle).where(Cycle.scholarship_id == row.id))
    built: list[Cycle] = []
    by_hand = "windows" in (row.extracted.get("manual") or {})
    for window, status in zip(windows, statuses, strict=True):
        # 原文沒寫年份、AI 卻自己填了（核對發現年份不在引用裡）：丟掉 AI 的年份，一樣由程式推算（總檢查 C1 第 4 種）；
        # 引用裡寫了別的年份就是真的不一致，照舊不建
        ai_year = status == "year_not_in_quote" and not YEAR_IN_TEXT.search(window.evidence or "")
        # 只有月日、沒有年份：程式推算下一次的年份，標 year_inferred（ADR-110）
        inferred = ((status == "incomplete" and not window.closes_year) or ai_year) and bool(
            window.closes_month and window.closes_day
        )
        # 其他年月日不齊全、或年份是模型自己補的，不建申請期（docs/day-04.md「Claude 自行決定」第 4 點）
        if status in ("incomplete", "year_not_in_quote") and not inferred:
            continue
        # ADR-105：補件、繳費、只有入學的日期不是申請期；原文寫明這次不提供就一個都不建
        # ADR-119：獎學金隨入學申請一起審（with_admission）時，入學截止日就是獎學金的截止日
        counts = window.kind == "scholarship" or (window.kind == "admission_only" and how_to_apply == "with_admission")
        if not counts or offered == "no":
            continue
        assert window.closes_month and window.closes_day
        closes_year = (None if ai_year else window.closes_year) or cycles.next_year(
            window.closes_month, window.closes_day, now.date()
        )
        opens_inferred = False
        # 原文寫了 GMT／UTC＋數字就照原文算時區（issue #171）；人工修正的截止日不動（issue #162）
        timezone = window.timezone if by_hand else cycles.quoted_zone(
            window.evidence, window.timezone, closes_year, window.closes_month, window.closes_day
        )
        try:
            closes_at, assumed = cycles.to_utc(
                closes_year, window.closes_month, window.closes_day,
                window.closes_time, timezone,
            )
            opens_on: date | None = None
            if window.opens_month and window.opens_day:
                if window.opens_year and not ai_year:
                    opens_on = date(window.opens_year, window.opens_month, window.opens_day)
                else:
                    # 只有月日（或年份也是 AI 自己填的）：用截止日推算年份（issue #170）
                    opens_on = cycles.opens_before(
                        window.opens_month, window.opens_day, date(closes_year, window.closes_month, window.closes_day)
                    )
                    opens_inferred = opens_on is not None
            opens_at = (
                cycles.to_utc(opens_on.year, opens_on.month, opens_on.day, "00:00", timezone)[0]
                if opens_on
                else None
            )
        except ValueError:
            continue  # 不存在的日期（例如 2 月 30 日），不建申請期
        # Erasmus+ 的固定分群（Programme／Partner countries）用程式的國家清單，不靠模型列
        # 國家群組展開成國碼（ADR-109）；Erasmus+ 的固定分群仍由說明文字判斷
        scope, countries = groups.expand(window.nationality_scope, window.nationalities, window.nationality_groups)
        scope, countries = rules.window_nationality(scope, countries, window.label or window.evidence or "")
        verification = "year_inferred" if inferred else status
        if verification == "supported" and opens_inferred:
            verification = OPENS_YEAR_INFERRED  # 截止日有核對過，只有開放日的年份是推算的
        cycle = Cycle(
            scholarship_id=row.id,
            intake=window.intake,
            label=window.label,
            opens_at=opens_at,
            closes_at=closes_at,
            timezone=timezone,
            timezone_assumed=assumed,
            nationality_scope=scope,
            nationalities=countries,
            funding=window.funding,
            status=cycles.cycle_status(opens_at, closes_at, now, estimated=False),
            estimated=False,
            evidence=window.evidence,
            verification=verification,  # 沒通過驗證的照樣保留，但標出來（ADR-008）
        )
        session.add(cycle)
        built.append(cycle)
    # 喚回（「Claude 自行決定」第 7 點）：新的一屆即將開放或開放中，就改回使用中
    if any(c.status in ("upcoming", "open") for c in built):
        row.status = ScholarshipStatus.ACTIVE


def write_columns(row: Scholarship, draft: ScholarshipDraft, extracted: dict[str, Any]) -> None:
    """抽取結果寫進 scholarships 的欄位；重抽和人工修正（scripts/apply_manual.py）共用。"""
    # 新的一筆還沒有舊資料可看
    was_closed = row.id is not None and closed_to_taiwan(
        row.nationality_scope, row.nationalities, row.extracted.get("manual")
    )
    row.name = draft.name
    row.provider = draft.provider
    row.countries = draft.countries
    row.degrees = list(draft.degrees)
    row.fields = draft.fields
    row.coverage = draft.coverage
    row.amount = extracted["amount"]  # 由金額清單產生的文字（ADR-070）
    # 國家群組展開成國碼（ADR-109）；抽取結果裡照樣留著群組代號
    row.nationality_scope, row.nationalities = groups.expand(
        draft.nationality_scope, draft.nationalities, draft.nationality_groups
    )
    row.nationality_conditions = draft.nationality_conditions
    row.language_requirements = draft.language_requirements
    row.other_eligibility = draft.other_eligibility
    row.requires_admission = draft.requires_admission
    row.how_to_apply = draft.how_to_apply  # ADR-119：取代 requires_admission
    if url := (extracted.get("manual") or {}).get("official_url"):
        row.official_url = url["value"]  # 人工指定的優先（issue #162）
    row.extracted = extracted  # JSONB 整個重新指定
    if was_closed and not closed_to_taiwan(row.nationality_scope, row.nationalities, extracted.get("manual")):
        # 台灣學生變成可以申請（issue #174）：改回使用中，因為每天的 refresh 不喚回沒有申請期的；
        # 其他該封存的原因（已截止、這一屆不提供），由 refresh 再封存
        row.status = ScholarshipStatus.ACTIVE


def write_children(session: Session, row: Scholarship, draft: ScholarshipDraft, extracted: dict[str, Any]) -> None:
    """申請期、類別、文件清單整批重寫；重抽和人工修正共用。"""
    save_cycles(
        session, row, draft.windows, extracted["verification"]["deadlines"], draft.offered, draft.how_to_apply
    )

    session.execute(delete(Requirement).where(Requirement.scholarship_id == row.id))
    session.execute(delete(ScholarshipCategory).where(ScholarshipCategory.scholarship_id == row.id))
    categories = [
        ScholarshipCategory(
            scholarship_id=row.id,
            name=c.name,
            quota=c.quota,
            degrees=list(c.degrees),
            countries=c.countries,
            amount=c.amount,
            eligibility=c.eligibility,
            degree_conditions=c.degree_conditions,
        )
        for c in draft.categories
    ]
    session.add_all(categories)
    session.flush()
    for r in draft.requirements:
        category = next((c for c in categories if r.category and merge.same_name(c.name, r.category)), None)
        session.add(
            Requirement(
                scholarship_id=row.id,
                category_id=category.id if category else None,
                doc_type=r.doc_type,
                details=r.details,
                required=r.required,
                count=r.count,
                evidence=r.evidence,
            )
        )


def record_changes(
    session: Session, row: Scholarship, old: dict[str, Any], extracted: dict[str, Any], snapshot_id: int | None
) -> list[Change]:
    """寫變更紀錄（ADR-020），回傳新增的那幾筆；重抽和人工修正（scripts/apply_manual.py --refresh）共用。"""
    assert row.source_id is not None
    # 原文真的變了才寫；只因提示詞或模型改版而重抽的不寫（「Claude 自行決定」第 12 點）
    if old.get("meta", {}).get("snapshots") == extracted["meta"]["snapshots"]:
        return []
    # ADR-064：會推播的欄位（截止日、國籍、學位）要核對新舊兩版原文，官網真的改了才寫
    old_text = snapshot_text(session, row.source_id, old.get("meta", {}).get("snapshots") or [])
    new_text = snapshot_text(session, row.source_id, extracted["meta"]["snapshots"])
    records = [
        Change(
            scholarship_id=row.id,
            field=change.field,
            old_value=change.old,
            new_value=change.new,
            changed_at=datetime.now(UTC),
            snapshot_id=snapshot_id,
        )
        for change in changes.diff_important(old, extracted)
        # 引用在新舊兩版一樣找得到：只是這次挑了不同的句子，官網這部分沒改
        if change.field not in changes.QUOTE_KEYS
        or changes.website_changed(change.field, old, extracted, old_text, new_text)
    ]
    session.add_all(records)
    return records


def save(
    session: Session,
    source: Source,
    draft: ScholarshipDraft,
    extracted: dict[str, Any],
    snapshot_id: int | None,
    key: str = MAIN_KEY,
) -> Scholarship:
    """獎學金以 source_id 找同一筆更新；類別、文件清單、申請期整批重寫，變更紀錄一起寫（同一個交易）。"""
    row = session.scalars(main_of(source.id)).first() if key == MAIN_KEY else find_other(session, source.id, key)
    old = dict(row.extracted) if row is not None else None
    if row is None:
        row = Scholarship(source_id=source.id, key=key)
        session.add(row)
    # 目錄來的學程網址是首頁：連到 AI 挑的第一個子頁（ADR-113）；agent 找到的網址本身就是獎學金頁
    row.official_url = source.picked_urls[0] if source.discovery == Discovery.CATALOGUE and source.picked_urls else source.url
    row.last_verified_at = datetime.now(UTC)
    write_columns(row, draft, extracted)
    session.flush()  # 先拿到 id，類別與文件才能指向它

    if old is not None:
        record_changes(session, row, old, extracted, snapshot_id)
    write_children(session, row, draft, extracted)
    scope.fill_one(session, row, source)  # 新卡判斷「綁在哪」（issue #108）；已判過的不動
    return row


# EACEA 目錄頁的原文（ADR-053）：全世界的學生都可以申請學程，另有獎學金給優秀的學生
CATALOGUE_EVIDENCE = (
    "Master's level students from all over the world can apply. "
    "Additionally, scholarships are available for outstanding students."
)


def clean_country_codes(draft: ScholarshipDraft) -> tuple[ScholarshipDraft, list[str]]:
    """AI 填的國碼用套件檢查（ADR-054）：不存在的丟掉，回傳（清理後的初稿, 不存在的代碼）。"""
    invalid: list[str] = []

    def clean(codes: list[str]) -> list[str]:
        valid, wrong = countries.clean_codes(codes)
        invalid.extend(code for code in wrong if code not in invalid)
        return valid

    categories = [c.model_copy(update={"countries": clean(c.countries)}) for c in draft.categories]
    windows = [w.model_copy(update={"nationalities": clean(w.nationalities)}) for w in draft.windows]
    cleaned = draft.model_copy(
        update={
            "countries": clean(draft.countries),
            "nationalities": clean(draft.nationalities),
            "categories": categories,
            "windows": windows,
        }
    )
    return cleaned, invalid


def current_prompts() -> list[str]:
    """抽取結果記下的提示詞版本（快取鍵的一部分，ADR-013）。"""
    return [PROMPT_VERSION, OUTLINE_VERSION, SECTION_VERSION, FOCUS_VERSION, RETRY_VERSION, verify.PROMPT_VERSION]


def from_catalogue(session: Session, source: Source) -> bool:
    """這個來源是不是從 EACEA 目錄解析出來的學程網站。"""
    if source.parent_id is None:
        return False
    parent = session.get(Source, source.parent_id)
    return parent is not None and parent.url == CATALOGUE_URL


def earliest_deadline(windows: list[WindowDraft]) -> str | None:
    """申請獎學金、年月日齊全的窗口裡，最早的截止日（YYYY-MM-DD）；沒有就回傳 None。"""
    dates = [
        f"{w.closes_year:04d}-{w.closes_month:02d}-{w.closes_day:02d}"
        for w in windows
        if w.closes_year and w.closes_month and w.closes_day and w.kind == "scholarship"  # ADR-105
    ]
    return min(dates, default=None)


def check_draft(
    session: Session, llm: GeminiLLM, source: Source, draft: ScholarshipDraft, raw: str, extra: dict[str, Any],
    focus: str | None,
) -> tuple[ScholarshipDraft, ScholarshipDraft, dict[str, Any]]:
    """程式規則與三關核對；回傳（整理過的初稿, 套用核對結果後的初稿, 核對狀態）。重抽時再跑一次（ADR-111）。"""
    if not draft.categories:
        # ADR-040：每個獎學金至少一筆類別；模型漏填時用整個獎學金的資料補一筆
        only = CategoryDraft(
            name=draft.name, quota=None, degrees=draft.degrees, countries=draft.countries,
            amount=None, eligibility=None, quota_evidence=None,
            degrees_evidence=draft.degrees_evidence, degree_conditions=None,
        )
        draft = draft.model_copy(update={"categories": [only]})
    # 整份抽取的網頁也可能把同一個截止日寫兩次（例如表格和內文各一次），同一個截止日只留一筆
    draft = draft.model_copy(update={"windows": merge.dedupe_windows(draft.windows)})
    # ADR-103：同一筆錢列兩次（完全一樣、或總額＝每月×月數）只留一筆
    draft = draft.model_copy(update={"amounts": merge.clean_amounts(draft.amounts)})
    # ADR-120：類別抄了整筆排除的群組（例如 EU、EEA）不算「只給這些地區」，拿掉
    draft = draft.model_copy(update={"categories": [
        c.model_copy(update={"nationality_groups": groups.category_regions(
            draft.nationality_scope, draft.nationality_groups, c.nationality_groups)})
        for c in draft.categories
    ]})
    draft, invalid_codes = clean_country_codes(draft)
    status = verify.verify(llm, draft, raw, extra.get("conflicts", []))
    status["issues"] += [f"invalid_country_code:{code}" for code in invalid_codes]
    verified = verify.apply_verification(draft, status)
    # 目錄依據只適用於學程本身；同一頁的其他獎學金（focus）不借用（ADR-108）
    if verified.nationality_scope == "unclear" and not focus and from_catalogue(session, source):
        # ADR-053：EACEA 學程自己的網站沒寫國籍，用目錄頁的說明當依據，驗證結果記成 catalogue
        verified = verified.model_copy(
            update={"nationality_scope": "all", "nationalities": [], "nationality_evidence": CATALOGUE_EVIDENCE}
        )
        status["nationality"] = "catalogue"
    # 金額的核對只用程式（docs/day-09.md「Claude 自行決定」第 21 點），結果和其他欄位一起存在 verification
    status["amounts"] = [amounts.amount_status(a, raw) for a in verified.amounts]
    # 漏抽偵測（ADR-119）：只看頁面主角；同一頁其他獎學金（focus）的日期常是別人的
    if not focus and (missed := rules.missed_deadline(raw, verified.windows)):
        status["missed_date"] = missed
    return draft, verified, status


def build_extraction(
    session: Session, llm: GeminiLLM, source: Source, snapshots: list[Snapshot], meta: dict[str, Any],
    focus: str | None = None,
    allow_retry: bool = True,
) -> tuple[ScholarshipDraft, dict[str, Any]]:
    """抽取、核對並組出要存的結果，但不寫資料庫（第 11 天段 2：評估要用同一套流程比較模型）。

    回傳（核對後的初稿, extracted）；extract_source 拿去存檔。
    """
    hashes = sorted(s.content_hash for s in snapshots)
    if source.fetch_method == FetchMethod.PDF:
        draft, raw, extra = extract_pdf(llm, snapshots[0])
    else:
        draft, raw, extra = extract_web(llm, snapshots, focus)
    draft, verified, status = check_draft(session, llm, source, draft, raw, extra, focus)
    if allow_retry and extra.get("mode") == "whole" and (lines := retry.problems(draft, status)):
        # 核對沒過：把錯誤拋回 AI 重抽一次（ADR-111）；沒過的欄位比第一次少才用重抽的
        before, failed = retry.failures(status), retry.fields(status)
        try:
            again, raw_again, extra_again = extract_web(llm, snapshots, focus, lines)
            checked = check_draft(session, llm, source, again, raw_again, extra_again, focus)
            after = retry.failures(checked[2])
        except LLMError:
            after = before  # 重抽失敗：留第一次的結果，照常存檔
        if after < before:
            (draft, verified, status), raw, extra = checked, raw_again, extra_again
        extra = {**extra, "retry": {
            "fields": failed, "before": before, "after": after,
            "kept": "retry" if after < before else "first",
        }}
    amount_items = [
        {**a.model_dump(mode="json"), "status": s} for a, s in zip(verified.amounts, status["amounts"], strict=True)
    ]
    deadline = earliest_deadline(verified.windows)
    extracted = {
        **verified.model_dump(mode="json"),
        "deadline": deadline,
        # scholarships.amount 的文字改由金額清單產生（搜尋索引、問答、變更紀錄照舊用它）
        "amount": amounts.describe(amount_items),
        "verification": status,
        "original_nationality_scope": draft.nationality_scope,
        **extra,
        "meta": meta,
        "relevance": relevance_fingerprint(session, source.id, hashes),  # ADR-079
        **({"focus": focus} if focus else {}),  # 同一頁的其他獎學金：抽的是哪一個（ADR-108）
    }
    return verified, extracted


def extract_source(session: Session, llm: GeminiLLM, source: Source, force: bool = False) -> str:
    """抽一個來源，回傳一行摘要；原文和模型都沒變就跳過。

    ADR-104：提示詞改版不再讓已抽過的來源重抽（每筆照樣記下用的版本）；要用新版重抽就指定 force。
    """
    snapshots = documents(session, source)
    hashes = sorted(s.content_hash for s in snapshots)
    meta = {
        "snapshots": hashes,
        "prompts": current_prompts(),
        "model": settings.llm_model,
    }
    existing = session.scalars(main_of(source.id)).first()
    old_meta = existing.extracted.get("meta", {}) if existing else {}
    same_model = bool(existing) and not force and old_meta.get("model") == meta["model"]
    if existing and same_model and old_meta.get("snapshots") == hashes:
        return "unchanged"
    new_text: str | None = None
    if existing and same_model:
        new_text = snapshot_text(session, source.id, hashes)
        # docs/change-update-plan.md 段 1 ＋ 2C：整頁雜湊變了，但文字一個字都沒改（只是換行、搬段落、
        # 每次載入都換的代碼）：不必請 AI，記下新快照就好（不再設 30 天強制重抽）
        if not textdiff.changed_lines(
            snapshot_text(session, source.id, old_meta.get("snapshots") or []), new_text
        ):
            existing.extracted = {  # JSONB 整個重新指定
                **existing.extracted,
                "meta": {**old_meta, "snapshots": hashes},
                "relevance": relevance_fingerprint(session, source.id, hashes),
            }
            return "unchanged"
        # ADR-079：只有網頁內容變了（模型沒變）：只看和獎學金有關的段落有沒有變
        new_fingerprint = relevance_fingerprint(session, source.id, hashes)
        # 這個功能上線前抽的資料沒存指紋：用上次抽取時的快照算
        old_fingerprint = existing.extracted.get("relevance") or relevance_fingerprint(
            session, source.id, old_meta.get("snapshots") or []
        )
        decision = relevance.decide(
            old_fingerprint,
            new_fingerprint,
            [quote for _, quote in stored_quotes(existing.extracted)],
            new_text,
        )
        if decision == "skip":
            # 不重抽：記下新的快照與指紋，之後核對變更、核對引用都用新版原文（JSONB 整個重新指定）
            existing.extracted = {
                **existing.extracted,
                "meta": {**old_meta, "snapshots": hashes},
                "relevance": new_fingerprint,
            }
            return "noise"

    # 2026-12-14 使用者選 3C（修改 ADR-111）：只有新來源首次抽取時才自動 retry，既有來源重抽不再重試
    verified, extracted = build_extraction(session, llm, source, snapshots, meta, allow_retry=existing is None)
    if existing is not None:
        # 舊說明版本最新且每句引用仍在新版原文找得到時沿用，覆寫時不再多花錢重寫（docs/slim-down-plan.md）
        page_text = new_text if new_text is not None else snapshot_text(session, source.id, hashes)
        kept_summary = reusable_summary(existing.extracted, page_text)
        if kept_summary:
            extracted = {**extracted, **kept_summary}
        # 人工修正的欄位不被這次抽的蓋掉（issue #162）
        verified, extracted = manual.carry_over(existing.extracted, verified, extracted, page_text)
    status = extracted["verification"]
    deadline = extracted["deadline"]
    latest = max(snapshots, key=lambda snap: snap.fetched_at)
    row = save(session, source, verified, extracted, latest.id)
    kept = {row.id}
    if status.get("not_scholarship") == "supported":
        disable_not_scholarship(source, row, verified.not_scholarship_evidence or "")
        archive_gone(session, source.id, kept)
        return "判斷不是獎學金：停用來源"
    if status.get("listing_page") == "supported":
        # ADR-140：很多種獎學金的總表；和「不是獎學金」一樣停用、封存，每天的報告列出來
        disable_not_scholarship(source, row, verified.listing_page_evidence or "", LISTING_NOTE)
        archive_gone(session, source.id, kept)
        return "判斷是獎學金總表：停用來源"
    if (source.review_note or "").startswith(NOT_SCHOLARSHIP_NOTE):
        # 之前是程式判斷不是獎學金而停用的，這次判斷改了：自己打開（使用者在設定頁停用的不動）
        source.enabled, source.disabled_at, source.review_note = True, None, None
        row.status = ScholarshipStatus.ACTIVE  # 之後每天的 refresh 會依申請期再決定要不要封存
    # 2026-12-14 使用者選 4C-1（修改 ADR-108）：不再花錢用 focus 另抽同頁其他獎學金，
    # 也不自動封存既有的同頁獎學金；other_scholarships 已存在主角的 extracted 中供詳細頁直接列出
    checks = " ".join(f"{f}={status[f]}" for f in ("nationality", "degrees"))
    flagged = len(status["categories"]) + len(status["issues"])
    return (
        f"類別 {len(verified.categories)}、文件 {len(verified.requirements)}、"
        f"窗口 {len(verified.windows)}、最早截止 {deadline}、國籍 {verified.nationality_scope}"
        f"｜{checks}｜其他待確認 {flagged}"
    )


def award_key(name: str) -> str:
    """同一頁其他獎學金的 key（ADR-108）：名稱去掉標點與空白、不分大小寫，例如 Regional Grant → regionalgrant。"""
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", name).casefold())


def has_own_details(draft: ScholarshipDraft) -> bool:
    """同一頁的另一個獎學金要有頁面自己寫的金額或申請期（ADR-108）；兩個都沒有就只是被提到。"""
    return any(a.for_this for a in draft.amounts) or any(w.kind == "scholarship" for w in draft.windows)


SAME_AWARD = 0.9  # 同一來源內 key 的相似度到這裡就當成同一筆（「Claude 自行決定」第 5 點）


# 名稱裡的通用字（總檢查 A2）：AI 有時寫「Asia top up scholarships」、有時寫「Asia scholarships」，比對前去掉
GENERIC_WORDS = ("scholarships", "scholarship", "topup", "grants", "grant", "awards", "award")


def award_core(key: str) -> str:
    """key 去掉通用字之後剩下的部分；全部都是通用字時保留原本的 key。"""
    core = key
    for word in GENERIC_WORDS:
        core = core.replace(word, "")
    return core or key


def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, award_core(a), award_core(b)).ratio()


def same_award(a: str, b: str) -> bool:
    """兩個 key 是不是同一個獎學金：去掉通用字後相似度到門檻。"""
    return similarity(a, b) >= SAME_AWARD


def find_other(session: Session, source_id: int, key: str) -> Scholarship | None:
    """同一來源裡 key 一樣、或很像（AI 每次寫法不同，例如多一個 s、多寫 top up）的那一筆；主角不算。"""
    rows = session.scalars(
        select(Scholarship).where(Scholarship.source_id == source_id, Scholarship.key != MAIN_KEY)
    ).all()
    best = max(rows, key=lambda row: similarity(key, row.key), default=None)
    return best if best is not None and same_award(key, best.key) else None


def archive_gone(session: Session, source_id: int, kept: set[int]) -> None:
    """頁面上不再出現的其他獎學金（ADR-108）：封存、拿掉申請期，不刪；抽取結果標 gone，
    之後套用規則時不會重建它的申請期。再出現時重新存檔會蓋掉這個標記。"""
    rows = session.scalars(
        select(Scholarship).where(
            Scholarship.source_id == source_id, Scholarship.key != MAIN_KEY, Scholarship.id.not_in(kept)
        )
    ).all()
    for row in rows:
        row.status = ScholarshipStatus.ARCHIVED
        row.extracted = {**row.extracted, "gone": True}  # JSONB 整個重新指定
        session.execute(delete(Cycle).where(Cycle.scholarship_id == row.id))


NOT_SCHOLARSHIP_NOTE = "判斷不是獎學金"
LISTING_NOTE = "判斷是獎學金總表"  # ADR-140


def disable_not_scholarship(source: Source, row: Scholarship, quote: str, note: str = NOT_SCHOLARSHIP_NOTE) -> None:
    """頁面沒有提供任何獎學金（A2 C，ADR-107）或是很多種獎學金的總表（ADR-140）：停用來源、封存獎學金，
    原因與引用寫進 review_note，每天的報告列出來；判斷錯的話，在設定頁重新打開。"""
    source.enabled, source.disabled_at = False, datetime.now(UTC)
    source.review_note = f"{note}：「{quote}」"
    row.status = ScholarshipStatus.ARCHIVED


def disabled_as_not_scholarship(session: Session, since: datetime) -> list[str]:
    """since 以後因為判斷不是獎學金而停用的來源名稱（每日報告用）。"""
    return list(session.scalars(
        select(Source.name)
        .where(Source.disabled_at >= since, Source.review_note.startswith(NOT_SCHOLARSHIP_NOTE))
        .order_by(Source.id)
    ))


def disabled_as_listing(session: Session, since: datetime) -> list[str]:
    """since 以後因為判斷是獎學金總表而停用的來源名稱（每日報告用，ADR-140）。"""
    return list(session.scalars(
        select(Source.name)
        .where(Source.disabled_at >= since, Source.review_note.startswith(LISTING_NOTE))
        .order_by(Source.id)
    ))


def rebuild_cycles() -> None:
    """改了申請期的規則後，用已存的抽取結果重建所有申請期（不呼叫 AI、不花錢）。"""
    with SessionLocal() as session, session.begin():
        rows = session.scalars(select(Scholarship).where(Scholarship.source_id.is_not(None))).all()
        for row in rows:
            windows = [WindowDraft.model_validate(w) for w in row.extracted.get("windows", [])]
            save_cycles(
                session, row, windows, row.extracted["verification"]["deadlines"], row.extracted.get("offered", "unclear"),
                row.extracted.get("how_to_apply", "unclear"),
            )
    print(f"已重建 {len(rows)} 筆獎學金的申請期；接著執行 cycles 指令更新狀態與預估")


def needs_amounts(row: Scholarship) -> bool:
    """要不要只補金額（ADR-074）：提示詞版本不是最新、但模型一樣的才補；模型換了要整份重抽。
    金額是人工修正的不補（issue #162）。"""
    if "amounts" in (row.extracted.get("manual") or {}):
        return False
    meta = row.extracted.get("meta", {})
    return bool(meta.get("prompts") != current_prompts() and meta.get("model") == settings.llm_model)


def backfill_amounts(session: Session, llm: GeminiLLM, row: Scholarship) -> str:
    """只補金額（ADR-074）：讀這筆抽取用的快照原文（和核對用的一樣，不另外轉錄 PDF），只抽金額清單；
    其他欄位不動，提示詞版本記成最新，之後原文沒變就不會整份重抽。呼叫的人負責 commit。"""
    assert row.source_id is not None
    raw = snapshot_text(session, row.source_id, row.extracted["meta"]["snapshots"])
    found = llm.extract(AMOUNTS_PROMPT.format(text=raw), AmountList).amounts
    statuses = [amounts.amount_status(amount, raw) for amount in found]
    row.extracted = amounts.with_amounts(
        row.extracted, [a.model_dump(mode="json") for a in found], statuses, current_prompts(), AMOUNTS_VERSION
    )
    row.amount = row.extracted["amount"]
    return f"金額 {len(found)} 筆（核對通過 {statuses.count('supported')}）"


def run_backfill(
    llm: GeminiLLM,
    source_id: int | None,
    limit: int | None,
    max_cost: float | None,
    needs: Callable[[Scholarship], bool] = needs_amounts,
    apply: Callable[[Session, GeminiLLM, Scholarship], str] = backfill_amounts,
    label: str = "補金額",
) -> None:
    """--backfill-amounts、--backfill-summary：每筆各自一個交易；鎖住那一列，避免和 worker 同時寫同一筆。
    needs 決定要不要補這筆，apply 負責補並回傳一行摘要（docs/summary-plan.md「Claude 自行決定」第 5 點）。"""
    with SessionLocal() as session:
        query = select(Scholarship.id).where(Scholarship.source_id.is_not(None)).order_by(Scholarship.id)
        if source_id:
            query = query.where(Scholarship.source_id == source_id)
        ids = list(session.scalars(query))
    counts = {"ok": 0, "current": 0, "failed": 0}
    for scholarship_id in ids:
        if limit is not None and counts["ok"] >= limit:
            break
        if max_cost and llm.cost_usd() * 32 > max_cost:
            print(f"已超過這次的費用上限 NT${max_cost}，停下")
            break
        with SessionLocal() as session, session.begin():
            row = session.scalars(select(Scholarship).where(Scholarship.id == scholarship_id).with_for_update()).one()
            if not needs(row):
                counts["current"] += 1
                continue
            try:
                summary = apply(session, llm, row)
            except LLMError as error:
                counts["failed"] += 1
                print(f"failed     {row.id} {row.name[:50]}：{error}")
                continue
            counts["ok"] += 1
            print(f"{row.id:>4} {row.name[:50]}｜{summary}")
    print(f"{label} {counts['ok']}、不用補 {counts['current']}、失敗 {counts['failed']}")
    print(llm.usage_line())


def recheck_amounts() -> None:
    """改了金額的核對規則後，用已存的金額與快照原文重新核對（不呼叫 AI、不花錢；ADR-070 只用程式核對）。"""
    with SessionLocal() as session, session.begin():
        rows = session.scalars(select(Scholarship).where(Scholarship.source_id.is_not(None))).all()
        checked = changed = 0
        for row in rows:
            items = row.extracted.get("amounts")
            if not items or row.source_id is None or "amounts" in (row.extracted.get("manual") or {}):
                continue  # 第 9 天改版前抽的，還沒有金額清單；人工修正的金額不重新核對（issue #162）
            raw = snapshot_text(session, row.source_id, row.extracted["meta"]["snapshots"])
            statuses = [amounts.amount_status(AmountDraft.model_validate(item), raw) for item in items]
            checked += 1
            if statuses == row.extracted["verification"].get("amounts"):
                continue
            changed += 1
            text = amounts.describe([{**item, "status": status} for item, status in zip(items, statuses, strict=True)])
            verification = {**row.extracted["verification"], "amounts": statuses}
            row.extracted = {**row.extracted, "verification": verification, "amount": text}  # JSONB 整個重新指定
            row.amount = text
    print(f"重新核對 {checked} 筆獎學金的金額，{changed} 筆的結果有變")


def recheck_rules(session: Session, source_ids: list[int] | None = None) -> tuple[int, int]:
    """改了程式規則後（ADR-103），對已存的抽取結果重新套用：金額去重與核對、截止日的程式檢查，
    有變的重建申請期。不呼叫 AI、不花錢。source_ids 不給就是全部。回傳（看了幾筆, 改了幾筆）。"""
    query = select(Scholarship).where(Scholarship.source_id.is_not(None))
    if source_ids is not None:
        query = query.where(Scholarship.source_id.in_(source_ids))
    checked = changed = 0
    for row in session.scalars(query).all():
        old = row.extracted
        if row.source_id is None or "verification" not in old or "meta" not in old:
            continue  # 很早期的資料，沒有核對結果
        if old.get("gone"):
            continue  # 頁面上不再出現的其他獎學金（ADR-108）：已封存，不重建申請期
        checked += 1
        windows = [WindowDraft.model_validate(w) for w in old.get("windows", [])]
        # 金額：去重後用快照原文重新核對（和抽取時一樣只用程式）
        saved = [AmountDraft.model_validate({k: v for k, v in a.items() if k != "status"}) for a in old.get("amounts", [])]
        cleaned = merge.clean_amounts(saved)
        raw = snapshot_text(session, row.source_id, old["meta"]["snapshots"]) if cleaned else ""
        statuses = [amounts.amount_status(a, raw) for a in cleaned]
        items = [{**a.model_dump(mode="json"), "status": s} for a, s in zip(cleaned, statuses, strict=True)]
        # 截止日：程式檢查排在「沒值、沒引用、各節說法不同」之後（和 verify.verify 的順序一樣）
        deadlines = [
            status if status in ("conflict", "incomplete", "empty", "no_evidence")
            else verify.window_rule(windows[i]) or status
            for i, status in enumerate(old["verification"]["deadlines"])
        ]
        new = {
            **old,
            # 留下的金額沿用原本存的那筆（不重新產生，格式和當初抽取存的一樣）；核對結果放在 verification
            "amounts": [stored(kept, old.get("amounts", []), saved) for kept in cleaned],
            "amount": amounts.describe(items),
            "verification": {**old["verification"], "amounts": statuses, "deadlines": deadlines},
        }
        # 人工修正的欄位不套程式規則（issue #162）：例如人查過屆別才補上的年份
        if entries := old.get("manual"):
            _, new = manual.overlay(ScholarshipDraft.model_validate(new), new, entries)
            windows = [WindowDraft.model_validate(w) for w in new["windows"]]
            deadlines = new["verification"]["deadlines"]
        if new != old:
            changed += 1
            row.extracted = new  # JSONB 整個重新指定
            row.amount = new["amount"]
        # 申請期一律重建：建申請期的規則也可能改了（例如 ADR-110 的推算年份），抽取結果沒變也要套用
        save_cycles(session, row, windows, deadlines, old.get("offered", "unclear"), old.get("how_to_apply", "unclear"))
    return checked, changed


def stored(kept: AmountDraft, items: list[dict[str, Any]], saved: list[AmountDraft]) -> dict[str, Any]:
    """去重後留下的金額，用當初存的那筆 dict（格式不變、不帶 status）；兩群人合併的（ADR-107）是新物件，
    用合併前第一筆的 dict 換上合併後的適用對象。"""
    for item, draft in zip(items, saved, strict=True):
        if draft is kept:
            return {k: v for k, v in item.items() if k != "status"}
    first = next(item for item, draft in zip(items, saved, strict=True)
                 if draft.model_copy(update={"applies_to": kept.applies_to}) == kept)
    return {**{k: v for k, v in first.items() if k != "status"}, "applies_to": kept.applies_to}


def main() -> None:
    parser = argparse.ArgumentParser(description="把來源快照抽成獎學金資料")
    parser.add_argument("--source", type=int, action="append", help="只抽這個來源 id；可以寫好幾次")
    parser.add_argument(
        "--force", action="store_true", help="原文和模型沒變也用最新的提示詞重抽（ADR-104）；通常搭配 --source"
    )
    parser.add_argument("--limit", type=int, help="最多抽幾個來源")
    parser.add_argument("--shard", help="K/N：只抽第 K 份（共 N 份），讓 N 個程序平行抽")
    parser.add_argument(
        "--max-cost", type=float, help="這次執行的 AI 費用上限（新台幣），超過就停下"
    )
    parser.add_argument(
        "--cycles-only", action="store_true", help="只用已存的抽取結果重建申請期，不呼叫 AI"
    )
    parser.add_argument(
        "--rules-only", action="store_true", help="只用已存的抽取結果重新套用程式規則（ADR-103），不呼叫 AI"
    )
    parser.add_argument(
        "--amounts-only", action="store_true", help="只用已存的金額與快照重新核對金額，不呼叫 AI"
    )
    parser.add_argument(
        "--backfill-summary", action="store_true", help="補上獎學金說明（docs/summary-plan.md）；跳過已封存和重複的"
    )
    parser.add_argument(
        "--backfill-amounts", action="store_true", help="只補金額（ADR-074）：其他欄位不動，提示詞版本記成最新"
    )
    args = parser.parse_args()
    if args.cycles_only:
        rebuild_cycles()
        return
    if args.rules_only:
        with SessionLocal() as session, session.begin():
            checked, changed = recheck_rules(session)
        print(f"重新套用規則：看了 {checked} 筆，{changed} 筆有變；接著執行 cycles 指令更新狀態與預估")
        return
    if args.amounts_only:
        recheck_amounts()
        return
    try:
        llm = gemini()
    except MissingApiKeyError as error:
        sys.exit(str(error))
    if args.backfill_summary:
        def apply_summary(session: Session, llm: GeminiLLM, row: Scholarship) -> str:
            ensure_summary(session, llm, row)
            made = row.extracted.get("summary", [])
            return f"說明 {len(made)} 句（核對通過 {sum(s['status'] == 'supported' for s in made)}）"

        run_backfill(llm, args.source[0] if args.source else None, args.limit, args.max_cost,
                     needs_summary, apply_summary, "補說明")
        return
    if args.backfill_amounts:
        run_backfill(llm, args.source[0] if args.source else None, args.limit, args.max_cost)
        return

    child = aliased(Source)
    query = (
        select(Source)
        # 有快照才抽；目錄頁（有子來源的）本身不是獎學金
        .where(exists().where(Snapshot.source_id == Source.id))
        .where(~exists().where(child.parent_id == Source.id))
        .order_by(Source.id)
        .limit(args.limit)
    )
    if args.source:
        query = query.where(Source.id.in_(args.source))

    counts = {"ok": 0, "unchanged": 0, "failed": 0}
    with SessionLocal() as session:
        for source in session.scalars(query).all():
            if args.shard and not in_shard(source.url, args.shard):
                continue
            if args.max_cost and llm.cost_usd() * 32 > args.max_cost:
                print(f"已超過這次的費用上限 NT${args.max_cost}，停下")
                break
            try:
                summary = extract_source(session, llm, source, force=args.force)
                session.commit()  # 每個來源各自一個交易
            except LLMError as error:
                session.rollback()
                counts["failed"] += 1
                print(f"failed     {source.id} {source.name}：{error}")
                continue
            counts["unchanged" if summary in ("unchanged", "noise") else "ok"] += 1
            print(f"{source.id:>4} {source.name[:50]}｜{summary}")
    print(f"完成 {counts['ok']}、沒變 {counts['unchanged']}、失敗 {counts['failed']}")
    print(llm.usage_line())


if __name__ == "__main__":
    main()
