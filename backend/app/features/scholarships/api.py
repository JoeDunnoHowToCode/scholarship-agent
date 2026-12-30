"""獎學金列表與詳細頁的 API（第 9 天）：網頁的列表、詳細頁會呼叫這兩個端點。

列表一筆獎學金一列，分數用分數最高的類別（和第 8 天通知的 best_scores 一致）；
沒有搜尋字時，依時間狀態分組、同組依分數排（ADR-059）；
有搜尋字時，關鍵字與語意各排一次名次，用 RRF 合併，依相關程度排（ADR-069）。
"""

import logging
import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal, get_args
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import (
    ColumnElement,
    SQLColumnExpression,
    Text,
    any_,
    case,
    column,
    exists,
    false,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB, aggregate_order_by
from sqlalchemy.orm import Session, load_only, selectinload
from sqlalchemy.sql import Select

from app.core.llm.gemini import GeminiEmbedder, LLMError, MissingApiKeyError
from app.features.auth.deps import OptionalUser, is_local_owner_mode, require_admin
from app.features.auth.session import SESSION_COOKIE
from app.features.matching.models import Match
from app.features.matching.score import describe_cycle
from app.features.notifications.rules import describe_change
from app.features.pipeline import breaker
from app.features.profiles.service import CURRENT_USER_ID, get_profile
from app.features.scholarships import (
    amounts,
    countries,
    field_tags,
    groups,
    rules,
    scope,
    search_words,
)
from app.features.scholarships.amounts import FundingLevel
from app.features.scholarships.cycles import is_stale, no_date_sentence
from app.features.scholarships.listing import card_cycle, list_order
from app.features.scholarships.models import (
    EMBEDDING_DIMENSIONS,
    Change,
    Cycle,
    Requirement,
    Scholarship,
    ScholarshipCategory,
    ScholarshipStatus,
)
from app.features.scholarships.schemas import Degree
from app.features.scholarships.taiwan import closed_to_taiwan
from app.features.search.find import find, next_deadline
from app.features.search.fusion import rrf
from app.features.search_misses.service import record_miss
from app.features.sources.models import Snapshot, Source
from app.shared.db import get_session
from app.shared.settings import settings

# FastAPI 的依賴注入：每個請求自動拿到一個資料庫 Session
DbSession = Annotated[Session, Depends(get_session)]

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/scholarships", tags=["獎學金"])

TAIPEI = ZoneInfo("Asia/Taipei")
# 詳細頁只列會通知的欄位的變更（ADR-064）；其他欄位的紀錄雜訊多（docs/day-08.md 執行時發現第 6 點）
NOTIFIED_FIELDS = ("windows", "nationality_scope", "nationalities", "degrees")
SEMANTIC_LIMIT = 30  # 語意搜尋取前 30 筆，再和關鍵字的結果合併


# 不是申請入學時能爭取的獎學金（issue #164）：after_enrolment 入學後才能申請、discount 學費折扣
AwardType = Literal["after_enrolment", "discount"]


class Country(BaseModel):
    """國碼與中文國名（ADR-054：台灣顯示為「台灣」）。"""

    code: str
    name: str


class ScholarshipRow(BaseModel):
    """列表的一列：一筆獎學金，分數用分數最高的類別。"""

    id: int
    name: str
    provider: str | None
    countries: list[Country]
    degrees: list[str]
    status: str  # active 使用中、archived 已封存
    stale: bool  # 資料過舊（ADR-058）
    next_deadline: datetime | None  # 還能申請的申請期裡最早的截止時間
    deadline_line: str | None  # 卡片的「申請日期」：開放 → 截止（狀態），打開網頁時才算（ADR-077）
    no_date_text: str | None  # 沒有申請期時，原因的一句話（ADR-119）
    score: float | None  # 還沒評分（例如沒有個人資料）時是 None
    category: str | None
    group: Literal["pass", "unclear", "fail"] | None  # 時間狀態：還能申請、時間待確認、已截止或不適用
    time_reason: str | None
    unclear: list[str]  # 待確認的條件（nationality、degree）
    failed: list[str]  # 不符合的條件
    amount_headline: str | None  # 大概的金額，例如「每月 1,400 EUR」；只看核對通過的（ADR-070）
    official_url: str | None
    has_unseen_changes: bool = False
    tie: Literal["portable", "school", "programme", "unclear"] | None = None  # 綁在哪（scope.py）；還沒判斷是 None
    tie_owner: str | None = None  # 綁在誰身上：跟人走＝提供者、綁學校＝學校、綁學程＝學程名
    award_type: AwardType | None = None  # 一般獎學金是 None
    short_name: str | None = None  # 人工寫的英文短名（ADR-171）；沒有就用 name
    funding_level: FundingLevel  # 補助程度（docs/rebrand-plan.md 段 B）
    listed_at: datetime | None = None  # 收錄時間（sources.created_at）；只有列表有


class Understood(BaseModel):
    """搜尋字裡認出來的條件（#112）；前端用它把網址與篩選列改成這些條件，訪客看得到、也能自己取消。"""

    country: str | None  # 國碼，例如 DE
    degree: Degree | None  # 學位代碼，例如 master
    q: str  # 拿掉國家、學位後留在搜尋框的字；空字串表示只套篩選
    tags: list[str] = []  # 認出的領域分類（#134），例如「AI」→ 人工智慧；說法仍留在 q 裡


class Alternative(BaseModel):
    """0 筆時的出路（#112）：其中一個條件單獨有幾筆，前端寫成「可以去德國的有 61 筆」並附連結。"""

    kind: Literal["country", "degree", "q", "open_only"]
    value: str  # 國碼、學位代碼或搜尋字；只看開放中時是 "1"
    count: int


class ScholarshipList(BaseModel):
    rows: list[ScholarshipRow]
    scores_outdated: bool  # 個人資料改過，評分還在背景更新
    semantic: bool  # 有搜尋字時，語意搜尋有沒有用上（沒網路、斷路器打開時只用關鍵字）；沒有搜尋字時是 false
    understood: Understood | None = None  # 有搜尋字時才有
    alternatives: list[Alternative] = []  # 多個條件加起來 0 筆時，單獨有結果的條件


class CycleOut(BaseModel):
    """一個申請期；description 和通知用同一種寫法，日期用原文的時區。"""

    description: str
    intake: str | None
    label: str | None
    opens_at: datetime | None
    closes_at: datetime
    timezone: str | None
    timezone_assumed: bool
    status: str  # estimated、upcoming、open、closed
    estimated: bool
    nationality_scope: str
    nationalities: list[Country]
    funding: str
    evidence: str | None
    verification: str | None


class CategoryOut(BaseModel):
    name: str
    quota: int | None
    degrees: list[str]
    countries: list[Country]
    eligibility: str | None
    degree_conditions: str | None
    quota_evidence: str | None
    degrees_evidence: str | None
    issues: list[str]  # 程式檢查發現的問題（ADR-045），沒有就是空清單


class RequirementOut(BaseModel):
    doc_type: str
    details: str | None
    required: bool | None
    count: int | None
    category: str | None  # 只有某個類別要交時才有
    evidence: str | None


class ScoreOut(BaseModel):
    """一個類別的評分；理由可能提到你的科系，只在本機的網頁顯示（ADR-063 只限制通知）。"""

    category: str
    total: float
    cap: int | None
    checks: dict[str, Any]
    sub_scores: dict[str, Any]
    unclear: list[str]
    failed: list[str]
    computed_at: datetime


class AmountOut(BaseModel):
    """獎學金給你的一筆錢與核對結果（ADR-070）。"""

    value: float | None  # 只寫百分比的補助沒有金額數字（ADR-107）
    percent: float | None = None  # 例如學費減免 50% 是 50；舊資料沒有
    currency: str
    period: str  # month、year、total、once、first_year、unclear
    kind: str  # living_allowance、tuition_coverage、travel、other
    applies_to: str | None
    evidence: str | None
    status: str | None  # supported、no_evidence、invalid_currency、quote_not_found、number_not_in_quote、period_mismatch；舊資料沒有


class SummaryOut(BaseModel):
    """獎學金說明的一句與它的原文引用（docs/summary-plan.md）；只回傳通過核對的。"""

    text: str
    evidence: str


class OtherDateOut(BaseModel):
    """不是申請這個獎學金的日期（ADR-105），例如補件、繳費；分類錯了也看得到。"""

    kind: str  # admission_only、document、payment、other
    label: str | None
    closes: str | None  # YYYY-MM-DD；年月日不齊全時是 None
    evidence: str | None


class ChangeOut(BaseModel):
    changed_at: datetime
    text: str
    unseen: bool = False


class SeenOut(BaseModel):
    seen_at: datetime


class SiblingOut(BaseModel):
    """同學程或同校看得到的其他獎學金（issue #127，取代 4C-1 的純文字清單）：前端連到它的詳細頁。"""

    id: int
    name: str


class ScholarshipDetail(BaseModel):
    id: int
    has_unseen_changes: bool = False
    name: str
    provider: str | None
    countries: list[Country]
    degrees: list[str]
    fields: list[str]
    coverage: str | None
    amount: str | None
    amounts: list[AmountOut]
    # 頁首的重點摘要（ADR-090）：和列表卡片同一行申請日期、同一句補助
    deadline_line: str | None
    amount_headline: str | None
    language_requirements: str | None
    other_eligibility: str | None
    # 申請方式（ADR-119，取代 requires_admission）：separate、after_offer、with_admission、automatic、after_enrolment、unclear
    how_to_apply: str
    how_to_apply_evidence: str | None
    how_to_apply_check: str | None
    no_date_text: str | None  # 沒有申請期時，原因的一句話（ADR-119）
    nationality_groups: list[str]  # 國籍寫成群組時的中文名稱，例如「歐盟」（ADR-109）
    nationality_scope: str
    nationalities: list[Country]
    nationality_conditions: str | None
    nationality_evidence: str | None
    nationality_check: str | None  # 驗證結果，例如 supported、catalogue（ADR-053）、quote_not_found
    degrees_evidence: str | None
    degrees_check: str | None
    official_url: str | None
    status: str
    stale: bool
    last_verified_at: datetime | None
    categories: list[CategoryOut]
    cycles: list[CycleOut]
    summary: list[SummaryOut]
    offered: str  # yes、no、unclear（ADR-105）；舊資料是 unclear
    offered_evidence: str | None
    next_cycle_note: str | None  # 下一屆還沒公布日期時，原文怎麼說（ADR-107 B1 B）
    next_cycle_evidence: str | None
    other_dates: list[OtherDateOut]
    requirements: list[RequirementOut]
    scores: list[ScoreOut]
    changes: list[ChangeOut]
    tie: Literal["portable", "school", "programme", "unclear"] | None = None
    tie_owner: str | None = None
    award_type: AwardType | None = None
    short_name: str | None = None  # 人工寫的英文短名（ADR-171）；沒有就用 name
    funding_level: FundingLevel  # 補助程度（docs/rebrand-plan.md 段 B）
    siblings: list[SiblingOut] = []  # 綁學程＝同來源、綁學校＝同網域組的其他卡；跟人走、不確定是空的


def country_list(codes: list[str]) -> list[Country]:
    return [Country(code=code, name=countries.chinese_name(code)) for code in codes]


def stale_of(row: Scholarship, today: date) -> bool:
    """資料過舊：已封存，而且最近一次真的截止日超過 24 個月（ADR-058，和每天的 refresh 同一個判斷）。"""
    latest = max((c.closes_at for c in row.cycles if not c.estimated), default=None)
    return row.status == ScholarshipStatus.ARCHIVED and latest is not None and is_stale(latest, today)


def amount_items(extracted: dict[str, Any]) -> list[dict[str, Any]]:
    """抽取結果裡的金額，加上核對狀態（兩個清單順序一樣）；第 9 天重抽前的舊資料沒有金額清單。"""
    statuses = extracted.get("verification", {}).get("amounts", [])
    return [
        {**item, "status": statuses[index] if index < len(statuses) else None}
        for index, item in enumerate(extracted.get("amounts", []))
        if item.get("for_this", True)  # ADR-105：同一頁其他補助的錢不顯示
    ]


def other_dates(extracted: dict[str, Any]) -> list[OtherDateOut]:
    """抽取結果裡不是申請這個獎學金的日期（ADR-105）；舊資料沒有 kind，都當成申請獎學金。"""
    found = []
    for w in extracted.get("windows", []):
        if w.get("kind", "scholarship") == "scholarship":
            continue
        full = w.get("closes_year") and w.get("closes_month") and w.get("closes_day")
        closes = f"{w['closes_year']:04d}-{w['closes_month']:02d}-{w['closes_day']:02d}" if full else None
        found.append(OtherDateOut(kind=w["kind"], label=w.get("label"), closes=closes, evidence=w.get("evidence")))
    return found


def start_of(day: date) -> datetime:
    return datetime.combine(day, time(0, 0), tzinfo=UTC)


def best_matches(session: Session) -> dict[int, Match]:
    """每筆獎學金分數最高的評分（一筆獎學金常有好幾個類別）。"""
    best: dict[int, Match] = {}
    for match in session.scalars(select(Match).where(Match.user_id == CURRENT_USER_ID)):
        current = best.get(match.scholarship_id)
        if current is None or match.total > current.total:
            best[match.scholarship_id] = match
    return best


def keyword_ranking(session: Session, ids: list[int], words: search_words.Understood) -> list[int]:
    """領域分類要全部符合（#134），剩下的關鍵字比對原名、短名、提供單位、領域（資料只有幾百筆，不需要全文索引）；
    原名或短名裡有的排前面，其他依 id。"""
    q = words.keywords
    fields_text = func.array_to_string(Scholarship.fields, " ", type_=Text)
    short_name = Scholarship.extracted["manual"]["short_name"]["value"].astext
    # q 是空的（只有領域）時每一筆都符合；短名缺失時為 NULL，coalesce 避免 SQL 三值邏輯影響排序
    in_name = or_(contains(Scholarship.name, q), func.coalesce(contains(short_name, q), False))
    elsewhere = or_(contains(Scholarship.provider, q), contains(fields_text, q))
    rows = session.execute(
        select(
            Scholarship.id,
            Scholarship.name,
            short_name.label("short_name"),
            Scholarship.fields,
            in_name.label("in_name"),
        )
        .where(Scholarship.id.in_(ids), or_(in_name, elsewhere))
        .order_by(Scholarship.id)
    )
    # 名稱排前面的條件：關鍵字在原名或短名裡，而且原名或短名本身也看得出是這個領域
    matched = [
        (not (row.in_name and has_tags([row.name, *([row.short_name] if row.short_name else [])], words.tags)), row.id)
        for row in rows
        if has_tags(row.fields, words.tags)
    ]
    return [scholarship_id for _, scholarship_id in sorted(matched)]


def contains(text: SQLColumnExpression[Any], q: str) -> ColumnElement[bool]:
    """text 裡有沒有 q，不分大小寫；3 個字母以內的英文要整個字相符，縮寫才不會配到單字中間（#134）。"""
    if re.fullmatch(r"[A-Za-z]{1,3}", q):
        return text.regexp_match(rf"\m{q}\M", flags="i")  # PostgreSQL 的 \m 是字的開頭、\M 是字的結尾
    # autoescape：搜尋字裡的 % 和 _ 當成一般字元，不當成萬用字元
    return text.icontains(q, autoescape=True)


def has_tags(fields: list[str], tags: list[str]) -> bool:
    """這些領域有沒有包含全部的分類；沒有要求分類時一律算有。"""
    return set(tags) <= set(field_tags.tags_for(fields)) if tags else True


def semantic_ranking(session: Session, q: str) -> tuple[list[int], bool]:
    """語意搜尋（第 5 天的 find）的名次；斷路器打開、沒有金鑰、沒網路或呼叫失敗時，回傳（空清單, False）。"""
    if breaker.is_open(session):
        return [], False
    try:
        embedder = GeminiEmbedder(
            settings.embedding_model, settings.google_api_key, EMBEDDING_DIMENSIONS,
            settings.llm_requests_per_minute,
        )
        return [row.id for row, _ in find(session, embedder, q, SEMANTIC_LIMIT)], True
    except (MissingApiKeyError, LLMError):
        return [], False


def last_seen_by_source(session: Session, source_ids: list[int]) -> dict[int, datetime]:
    """每個來源最後一次抓到官網的時間（快照的 seen_at）；「官網抓不到」那句話要寫資料停在哪天（段 9）。"""
    if not source_ids:
        return {}
    query = (
        select(Snapshot.source_id, func.max(Snapshot.seen_at))
        .where(Snapshot.source_id.in_(source_ids))
        .group_by(Snapshot.source_id)
    )
    return {source_id: seen for source_id, seen in session.execute(query)}


def unseen_scholarship_ids(session: Session, scholarship_ids: list[int], today: date) -> set[int]:
    """批次找出有未讀實質通知變更的獎學金 ID（階段 4，只看 NOTIFIED_FIELDS 避免雜訊）。"""
    if not scholarship_ids:
        return set()
    rows = session.scalars(
        select(Change)
        .join(Scholarship, Scholarship.id == Change.scholarship_id)
        .where(
            Change.scholarship_id.in_(scholarship_ids),
            Change.field.in_(NOTIFIED_FIELDS),
            or_(Scholarship.changes_seen_at.is_(None), Change.changed_at > Scholarship.changes_seen_at),
        )
    )
    unseen: set[int] = set()
    for change in rows:
        if change.scholarship_id in unseen:
            continue
        if describe_change(change.field, change.old_value, change.new_value, today=today) is not None:
            unseen.add(change.scholarship_id)
    return unseen


def award_type_of(extracted: dict[str, Any]) -> AwardType | None:
    """人工標記的類型（extracted["manual"]["award_type"]）；沒有標記或不認得的值，都當成一般獎學金。"""
    value = extracted.get("manual", {}).get("award_type", {}).get("value")
    return value if value in get_args(AwardType) else None


FUNDING_LEVELS: tuple[FundingLevel, ...] = get_args(FundingLevel)


def short_name_of(extracted: dict[str, Any]) -> str | None:
    """人工寫的英文短名（extracted["manual"]["short_name"]）；沒有或空白回傳 None，前端改用原名。"""
    value = ((extracted.get("manual") or {}).get("short_name") or {}).get("value")
    if isinstance(value, str) and (cleaned := value.strip()):
        return cleaned
    return None


def funding_level_of(extracted: dict[str, Any]) -> FundingLevel:
    """補助程度：人工值優先，沒有或不認得時由金額清單算出（docs/rebrand-plan.md 段 B）。"""
    value = ((extracted.get("manual") or {}).get("funding_level") or {}).get("value")
    if isinstance(value, str):
        for level in FUNDING_LEVELS:
            if value == level:
                return level
    return amounts.funding_level(amount_items(extracted))


def tie_owner(row: Scholarship, programme_name: str | None) -> str | None:
    """卡片小字「綁在誰身上」：綁學程用學程名（來源名稱）；跟人走、綁學校用提供者；不確定不寫（計畫「介面」）。"""
    if row.tie == "programme":
        return programme_name
    return row.provider if row.tie in ("portable", "school") else None


def programme_names(session: Session, rows: list[Scholarship]) -> dict[int, str]:
    """綁學程的卡的來源 id → 來源名稱（學程名），一次查完，避免每張卡各查一次。"""
    ids = {row.source_id for row in rows if row.tie == "programme" and row.source_id}
    return dict(session.execute(select(Source.id, Source.name).where(Source.id.in_(ids))).tuples().all()) if ids else {}


def card_columns() -> list[ColumnElement[Any]]:
    """卡片用到的抽取結果，在資料庫裡就先挑出來（issue #178）：整份 extracted 平均 12 KB，雲端資料庫每月流量有限。"""
    extracted = Scholarship.extracted
    # 每筆金額拿掉原文引用（卡片不顯示）；ordinality 是原本的順序，核對狀態靠順序對應
    item = func.jsonb_array_elements(extracted["amounts"]).table_valued(
        column("value", JSONB), with_ordinality="position", name="item"
    ).render_derived()
    amounts_only = select(func.jsonb_agg(aggregate_order_by(item.c.value.op("-")("evidence"), item.c.position)))
    return [
        amounts_only.scalar_subquery().label("amounts"),
        extracted["verification"]["amounts"].label("amount_statuses"),
        # 只有這兩種原因的句子會寫到日期（no_date_sentence）
        case((Scholarship.no_date_reason.in_(("not_announced", "month_only")), extracted["windows"])).label("windows"),
        extracted["how_to_apply"].label("how_to_apply"),
        extracted["manual"]["award_type"]["value"].label("award_type"),
        extracted["manual"]["short_name"]["value"].label("short_name"),
        extracted["manual"]["funding_level"]["value"].label("funding_level"),
    ]


def card_extracted(columns: Any) -> dict[str, Any]:
    """把 card_columns 查到的欄位放回 extracted 原本的形狀，to_row 就和讀整份時走同一套程式。"""
    return {
        "amounts": columns.amounts or [],
        "verification": {"amounts": columns.amount_statuses or []},
        "windows": columns.windows or [],
        "how_to_apply": columns.how_to_apply,
        "manual": {
            "award_type": {"value": columns.award_type},
            "short_name": {"value": columns.short_name},
            "funding_level": {"value": columns.funding_level},
        },
    }


def to_row(
    row: Scholarship, match: Match | None, today: date, nationality: str | None, now: datetime,
    last_seen: datetime | None = None,
    has_unseen_changes: bool = False,
    workbench: bool = False,
    programme_name: str | None = None,
    extracted: dict[str, Any] | None = None,
    listed_at: datetime | None = None,
) -> ScholarshipRow:
    """extracted：列表只查了需要的部分時傳進來（card_extracted）；沒傳就用整份。"""
    extracted = row.extracted if extracted is None else extracted
    time_check = match.checks["time"] if match else None
    shown = card_cycle(list(row.cycles), nationality)
    return ScholarshipRow(
        id=row.id,
        name=row.name,
        provider=row.provider,
        countries=country_list(row.countries),
        degrees=list(row.degrees),
        status=row.status.value,
        stale=stale_of(row, today),
        next_deadline=next_deadline(list(row.cycles)),
        deadline_line=describe_cycle(shown, now, label=False, inferred_note=workbench) if shown else None,
        no_date_text=no_date_sentence(row.no_date_reason, extracted, last_seen=last_seen),
        score=match.total if match else None,
        category=match.category_name if match else None,
        group=time_check["result"] if time_check else None,
        time_reason=time_check["reason"] if time_check else None,
        unclear=list(match.unclear) if match else [],
        failed=list(match.failed) if match else [],
        amount_headline=amounts.headline(amount_items(extracted)),
        official_url=row.official_url,
        has_unseen_changes=has_unseen_changes,
        tie=row.tie,
        tie_owner=tie_owner(row, programme_name),
        award_type=award_type_of(extracted),
        short_name=short_name_of(extracted),
        funding_level=funding_level_of(extracted),
        listed_at=listed_at,
    )


def is_hidden_from_visitor(nationality_scope: str, nationalities: list[str], marked: Any) -> bool:
    """單筆獎學金對訪客是否隱藏：沿用 closed_to_taiwan 規則（issue #174）。"""
    return closed_to_taiwan(nationality_scope, nationalities, {"not_for_taiwan": {"value": marked}})


def hidden_from_visitors(session: Session) -> list[int]:
    """台灣學生不能申請的獎學金 id（issue #174）：訪客一律看不到。
    直接看資料、不看封存狀態：重抽會把狀態改回使用中，要等每日 refresh 才再封存。"""
    rows = session.execute(select(
        Scholarship.id, Scholarship.nationality_scope, Scholarship.nationalities,
        # 整份抽取結果很大，只拿這一個人工標記的值
        Scholarship.extracted["manual"]["not_for_taiwan"]["value"].label("marked"),
    ))
    return [row.id for row in rows if is_hidden_from_visitor(row.nationality_scope, row.nationalities, row.marked)]


def visitor_visible_ids(session: Session) -> list[int]:
    """訪客看得到的獎學金 id（給 sitemap 用）：與列表相同規則，只讀必要欄位。"""
    rows = session.execute(
        select(
            Scholarship.id,
            Scholarship.nationality_scope,
            Scholarship.nationalities,
            Scholarship.extracted["manual"]["not_for_taiwan"]["value"].label("marked"),
        )
        .where(
            Scholarship.duplicate_of.is_(None),
            Scholarship.source_id.is_not(None),
            Scholarship.status != ScholarshipStatus.ARCHIVED,
            Scholarship.off_site.is_(False),
        )
        .order_by(Scholarship.id)
    )
    return [row.id for row in rows if not is_hidden_from_visitor(row.nationality_scope, row.nationalities, row.marked)]


def listed_countries(session: Session, hidden: list[int]) -> list[str]:
    """列表裡（代表的、沒封存的）出現過的留學國家；和列表頁國家選單的選項一樣。hidden：訪客看不到的，不算。"""
    code = func.unnest(Scholarship.countries)
    query = select(code).where(
        Scholarship.duplicate_of.is_(None), Scholarship.source_id.is_not(None), Scholarship.status != ScholarshipStatus.ARCHIVED,
        Scholarship.off_site.is_(False), Scholarship.id.not_in(hidden),
    )
    return list(session.scalars(query.distinct()))


def cycle_filter(open_only: bool, deadline_after: date | None, deadline_before: date | None, now: datetime) -> Select[Any]:
    """列表篩選用的申請期條件（不含程式預估的）：只看開放中的、截止日範圍。"""
    cycle = select(Cycle.id).where(Cycle.scholarship_id == Scholarship.id, Cycle.estimated.is_(false()))
    if open_only:
        # 只看開放中的（11-07，原本含即將開放）：照日期當下判斷，和卡片上的狀態同一套規則；開放日原文沒寫的算開放中
        # 只給自費生的不算：獎學金截止了，就不是開放中（issue #170）
        cycle = cycle.where(
            Cycle.closes_at > now, or_(Cycle.opens_at.is_(None), Cycle.opens_at <= now), Cycle.funding != "self_funded"
        )
    if deadline_after:
        cycle = cycle.where(Cycle.closes_at >= start_of(deadline_after))
    if deadline_before:
        # 截止日當天也算：上限是隔天 0 點
        cycle = cycle.where(Cycle.closes_at < start_of(deadline_before + timedelta(days=1)))
    return cycle


def count_alone(
    session: Session, kind: str, value: str, words: search_words.Understood | None, hidden: list[int]
) -> int:
    """只套一個條件（不含已封存、不含訪客看不到的 hidden）時有幾筆；搜尋字只走關鍵字，不呼叫付費的語意搜尋。"""
    query = select(Scholarship.id).where(
        Scholarship.duplicate_of.is_(None), Scholarship.source_id.is_not(None), Scholarship.status != ScholarshipStatus.ARCHIVED,
        Scholarship.off_site.is_(False), Scholarship.id.not_in(hidden),
    )
    if kind == "country":
        query = query.where(literal(value) == any_(Scholarship.countries))
    elif kind == "degree":
        query = query.where(literal(value) == any_(Scholarship.degrees))
    elif kind == "open_only":
        query = query.where(cycle_filter(True, None, None, datetime.now(UTC)).exists())
    ids = list(session.scalars(query))
    return len(keyword_ranking(session, ids, words)) if kind == "q" and words else len(ids)


def visible_count(session: Session) -> int:
    """訪客現在看得到幾筆（不含已封存）；同步到雲端時用來發現資料異常變少（issue #178）。"""
    return count_alone(session, "all", "", None, hidden_from_visitors(session))


def anywhere(session: Session, query: Select[Any], words: search_words.Understood | None) -> bool:
    """不看申請期時找不找得到：query 是套申請期條件前的範圍；搜尋字被 #112 全部轉成篩選時（q 是空的），有任何一筆就算。"""
    ids = list(session.scalars(query.with_only_columns(Scholarship.id)))
    if words and words.q:
        return bool(keyword_ranking(session, ids, words))
    return bool(ids)


CACHE_SECONDS = 600  # 資料一天才變一次，10 分鐘足夠新


def visitor_cache_control(now: datetime) -> str:
    """訪客回應的快取時間：瀏覽器每次都問 CDN；CDN 留 10 分鐘，過期後 10 分鐘內先給舊的、背景再更新。
    「開放中」「已截止」是後端照當下算的，所以兩段加起來都不超過台灣的午夜。"""
    taipei = now.astimezone(TAIPEI)
    midnight = datetime.combine(taipei.date() + timedelta(days=1), time(0, 0), tzinfo=TAIPEI)
    left = int((midnight - taipei).total_seconds())
    fresh = min(CACHE_SECONDS, left)
    return f"public, max-age=0, s-maxage={fresh}, stale-while-revalidate={min(CACHE_SECONDS, left - fresh)}"


def set_cache_header(request: Request, response: Response) -> None:
    """登入的人看到的內容不能進快取；搜尋也不快取，搜不到的字才記得到（issue #118）。
    用依賴而不是 middleware：Vercel 偵測到 middleware 會改由函式提供網頁檔案，不走 CDN。"""
    personal = is_local_owner_mode() or SESSION_COOKIE in request.cookies or "q" in request.query_params
    response.headers["Cache-Control"] = "private, no-store" if personal else visitor_cache_control(datetime.now(UTC))


@router.get("", dependencies=[Depends(set_cache_header)])
def list_scholarships(
    session: DbSession,
    q: str | None = None,
    country: str | None = None,
    degree: Degree | None = None,
    open_only: bool = False,
    deadline_after: date | None = None,
    deadline_before: date | None = None,
    archived: bool = False,
    tie: Literal["portable", "school", "programme"] | None = None,
    user: OptionalUser = None,
) -> ScholarshipList:
    """archived：預設不列已封存的，True 才列（ADR-106）。
    篩選：留學國家、學位看獎學金本身；只看開放中的、截止日範圍看真的（不是預估的）申請期。
    q：搜尋字，管理員登入時關鍵字與語意用 RRF 合併（ADR-069）；未登入只走關鍵字、零 AI 呼叫（ADR-154）。"""
    is_admin = user is not None and user.role == "admin"
    hidden = [] if is_admin else hidden_from_visitors(session)
    # 搜不到排行（issue #118）要看訪客「打的字」與「自己選的篩選」，所以在 #112 改寫 q、國家、學位之前先記下
    typed_q = q
    only_query = not (country or degree or deadline_after or deadline_before or archived or tie)
    understood = words = None
    if q and q.strip():
        # 搜尋字裡的國家、學位、領域變成篩選，剩下的字才做關鍵字搜尋（#112、#134）
        words = search_words.understand(q.strip(), listed_countries(session, hidden))
        understood = Understood.model_validate(vars(words))
        country = understood.country or country
        degree = understood.degree or degree
        q = understood.q
    query = (
        select(Scholarship)
        # 只看代表的那筆（ADR-048），而且是從來源抽出來的；線索卡（off_site）等找到官網才出現（決定 4=A）
        .where(Scholarship.duplicate_of.is_(None), Scholarship.source_id.is_not(None), Scholarship.off_site.is_(False))
        .where(Scholarship.id.not_in(hidden))  # 勾「顯示已封存」也不出現
    )
    if not archived:
        query = query.where(Scholarship.status != ScholarshipStatus.ARCHIVED)
    if country:
        query = query.where(literal(country.upper()) == any_(Scholarship.countries))
    if degree:
        query = query.where(literal(degree) == any_(Scholarship.degrees))
    if tie:
        query = query.where(Scholarship.tie == tie)  # 綁在哪：跟人走、綁學校、綁學程（不確定的不給篩）
    # 套申請期條件前的範圍：「只看開放中」下搜不到時，用它確認全站是不是真的沒有（issue #118）
    without_cycle_filter = query
    if open_only or deadline_after or deadline_before:
        query = query.where(cycle_filter(open_only, deadline_after, deadline_before, datetime.now(UTC)).exists())
    # 領域分類不存在資料庫，查出來再用程式篩（#134）；先篩掉，語意搜尋的結果也才會符合
    # 只讀卡片用到的欄位；raiseload：之後用到沒讀的欄位會直接報錯，不會每張卡偷偷各查一次
    needed = load_only(
        Scholarship.name, Scholarship.provider, Scholarship.countries, Scholarship.degrees, Scholarship.fields,
        Scholarship.status, Scholarship.no_date_reason, Scholarship.official_url, Scholarship.source_id, Scholarship.tie,
        raiseload=True,
    )
    results = session.execute(
        query.join(Source, Scholarship.source_id == Source.id)
        .add_columns(*card_columns(), Source.created_at.label("listed_at"))
        .options(needed, selectinload(Scholarship.cycles))
    )
    found: dict[int, Scholarship] = {}
    extracts: dict[int, dict[str, Any]] = {}
    listed_at_by_id: dict[int, datetime] = {}
    for result in results:
        row = result.Scholarship
        if has_tags(row.fields, words.tags if words else []):
            found[row.id] = row
            extracts[row.id] = card_extracted(result)
            listed_at_by_id[row.id] = result.listed_at
    best = best_matches(session) if is_admin else {}
    today = datetime.now(TAIPEI).date()
    now = datetime.now(UTC)
    profile = get_profile(session, CURRENT_USER_ID) if is_admin else None
    nationality = profile.nationality if profile else None  # 只在本機用來挑申請期，不送出去
    semantic = False
    seen = last_seen_by_source(session, [r.source_id for r in found.values() if r.no_date_reason == "unreachable" and r.source_id])
    unseen_ids = unseen_scholarship_ids(session, list(found), today) if is_admin else set()
    programmes = programme_names(session, list(found.values()))
    if words and q and q.strip():
        keyword = keyword_ranking(session, list(found), words)
        if is_admin:
            meaning, semantic = semantic_ranking(session, q.strip())
            # 語意的結果也要符合篩選條件
            ranked = rrf([keyword, [scholarship_id for scholarship_id in meaning if scholarship_id in found]])
        else:
            ranked = keyword
        rows = [
            to_row(found[scholarship_id], best.get(scholarship_id), today, nationality, now,
                   seen.get(found[scholarship_id].source_id or 0),
                   scholarship_id in unseen_ids, workbench=is_admin,
                   programme_name=programmes.get(found[scholarship_id].source_id or 0),
                   extracted=extracts[scholarship_id],
                   listed_at=listed_at_by_id[scholarship_id])
            for scholarship_id in ranked
        ]
    else:
        rows = [
            to_row(row, best.get(row.id), today, nationality, now, seen.get(row.source_id or 0), row.id in unseen_ids,
                   workbench=is_admin, programme_name=programmes.get(row.source_id or 0), extracted=extracts[row.id],
                   listed_at=listed_at_by_id[row.id])
            for row in found.values()
        ]
        if is_admin:
            rows.sort(key=lambda r: list_order(r.group, r.score))
        else:
            far_future = datetime.max.replace(tzinfo=UTC)
            rows.sort(key=lambda r: (0 if r.next_deadline is not None else 1, r.next_deadline or far_future, r.id))
    if not is_admin and typed_q and typed_q.strip() and not rows and only_query and not (
        # 列表頁預設帶「只看開放中」（#114）：拿掉這個條件再查一次（和上面一樣套 #112 的理解），全站都沒有才算搜不到
        open_only and anywhere(session, without_cycle_filter, words)
    ):
        # 訪客只用搜尋字、網站真的沒有這個字的資料：記下訪客打的原字，管理員在紀錄頁看排行（issue #118）；
        # 自己選了其他篩選時 0 筆可能是篩選太嚴，不算搜不到
        try:
            record_miss(session, typed_q)
        except Exception:
            # 記錄只是附帶的統計，失敗也不能讓搜尋本身失敗：寫進日誌、放棄這次記錄，照常回傳結果
            logger.exception("記錄搜不到的字失敗")
            session.rollback()
    outdated = is_admin and profile is not None and bool(
        session.scalar(
            select(exists().where(Match.user_id == CURRENT_USER_ID, Match.profile_version < profile.version))
        )
    )
    alternatives: list[Alternative] = []
    conditions = [
        (kind, value)
        for kind, value in (
            ("country", country.upper() if country else None),
            ("degree", degree),
            ("q", q.strip() if q else None),
            ("open_only", "1" if open_only else None),
        )
        if value
    ]
    if not rows and len(conditions) >= 2:
        # 多個條件加起來才 0 筆：算每個條件單獨有幾筆，有結果的才列（#112）
        for kind, value in conditions:
            count = count_alone(session, kind, value, words, hidden)
            if count:
                alternatives.append(Alternative(kind=kind, value=value, count=count))
    return ScholarshipList(
        rows=rows, scores_outdated=outdated, semantic=semantic, understood=understood, alternatives=alternatives
    )


SIBLING_LIMIT = 20


def siblings_of(session: Session, row: Scholarship, hidden: list[int]) -> list[SiblingOut]:
    """同學程（同一個來源）或同校（同網域組，scope.school_domain）列表看得到的其他卡，依 id 排、最多 20 張。
    跟人走不屬於哪所學校或學程，不列（決定 3：不寫「哪些學校也提到它」）。hidden：訪客看不到的，不列。"""
    if row.tie not in ("programme", "school") or row.source_id is None:
        return []
    query = (
        select(Scholarship.id, Scholarship.name, Source.url)
        .join(Source, Scholarship.source_id == Source.id)
        .where(
            Scholarship.id != row.id, Scholarship.duplicate_of.is_(None), Scholarship.off_site.is_(False),
            Scholarship.status != ScholarshipStatus.ARCHIVED, Scholarship.id.not_in(hidden),
        )
        .order_by(Scholarship.id)
    )
    if row.tie == "programme":
        found = session.execute(query.where(Scholarship.source_id == row.source_id).limit(SIBLING_LIMIT)).all()
    else:
        domain = scope.school_domain(session.get_one(Source, row.source_id).url)
        # 先用網址含網域在資料庫粗篩，再用同一套分組規則精確比對（例如 au.dk 不能把 aau.dk 算進來）
        nearby = session.execute(query.where(Source.url.contains(domain))).all()
        found = [r for r in nearby if scope.school_domain(r.url) == domain][:SIBLING_LIMIT]
    return [SiblingOut(id=r.id, name=r.name) for r in found]


@router.get("/{scholarship_id}", dependencies=[Depends(set_cache_header)])
def read_scholarship(
    scholarship_id: int,
    session: DbSession,
    user: OptionalUser = None,
) -> ScholarshipDetail:
    is_admin = user is not None and user.role == "admin"
    row = session.scalars(
        select(Scholarship).where(Scholarship.id == scholarship_id).options(selectinload(Scholarship.cycles))
    ).first()
    if row is not None and row.off_site:
        # 線索卡（決定 4=A）：有官網那張代表就改給代表的內容（回傳的 id 不同，前端據此換網址）；沒有就當作不存在
        representative = row.duplicate_of
        row = None if representative is None else session.scalars(
            select(Scholarship).where(Scholarship.id == representative, Scholarship.off_site.is_(False))
            .options(selectinload(Scholarship.cycles))
        ).first()
    hidden = [] if is_admin else hidden_from_visitors(session)
    if row is None or row.id in hidden:
        raise HTTPException(status_code=404, detail="找不到這筆獎學金")
    extracted = row.extracted
    verification: dict[str, Any] = extracted.get("verification", {})
    flagged: dict[str, list[str]] = verification.get("categories", {})
    categories = [
        CategoryOut(
            name=c["name"],
            quota=c.get("quota"),
            degrees=c.get("degrees", []),
            countries=country_list(c.get("countries", [])),
            eligibility=c.get("eligibility"),
            degree_conditions=c.get("degree_conditions"),
            quota_evidence=c.get("quota_evidence"),
            degrees_evidence=c.get("degrees_evidence"),
            issues=flagged.get(c["name"], []) if is_admin else [],  # 待確認是工作台核對用的，訪客不看（issue #132）
        )
        for c in extracted.get("categories", [])
    ]
    cycles = [
        CycleOut(
            description=describe_cycle(c, inferred_note=is_admin),
            intake=c.intake,
            label=c.label,
            opens_at=c.opens_at,
            closes_at=c.closes_at,
            timezone=c.timezone,
            timezone_assumed=c.timezone_assumed,
            status=c.status,
            estimated=c.estimated,
            nationality_scope=c.nationality_scope,
            nationalities=country_list(c.nationalities),
            funding=c.funding,
            evidence=c.evidence,
            verification=c.verification,
        )
        for c in sorted(row.cycles, key=lambda c: c.closes_at)
    ]
    # 類別 id → 名稱（文件清單只存類別 id）；查詢結果有 keys()，不能直接交給 dict()
    names = {
        category_id: name
        for category_id, name in session.execute(
            select(ScholarshipCategory.id, ScholarshipCategory.name).where(
                ScholarshipCategory.scholarship_id == row.id
            )
        )
    }
    requirements = [
        RequirementOut(
            doc_type=r.doc_type,
            details=r.details,
            required=r.required,
            count=r.count,
            category=names.get(r.category_id) if r.category_id else None,
            evidence=r.evidence,
        )
        for r in session.scalars(select(Requirement).where(Requirement.scholarship_id == row.id).order_by(Requirement.id))
    ]
    scores = (
        [
            ScoreOut(
                category=m.category_name,
                total=m.total,
                cap=m.cap,
                checks=m.checks,
                sub_scores=m.sub_scores,
                unclear=list(m.unclear),
                failed=list(m.failed),
                computed_at=m.computed_at,
            )
            for m in session.scalars(
                select(Match)
                .where(Match.user_id == CURRENT_USER_ID, Match.scholarship_id == row.id)
                .order_by(Match.total.desc())
            )
        ]
        if is_admin
        else []
    )
    seen_at = row.changes_seen_at
    today = datetime.now(TAIPEI).date()
    changes: list[ChangeOut] = []
    for change in session.scalars(
        select(Change)
        .where(Change.scholarship_id == row.id, Change.field.in_(NOTIFIED_FIELDS))
        .order_by(Change.changed_at.desc())
    ):
        # 和通知用同一套規則決定值不值得列出（ADR-064、065）
        text = describe_change(change.field, change.old_value, change.new_value, today=today)
        if text is not None:
            changes.append(
                ChangeOut(
                    changed_at=change.changed_at,
                    text=text,
                    unseen=is_admin and (seen_at is None or change.changed_at > seen_at),
                )
            )
    degrees, degrees_check = list(row.degrees), verification.get("degrees")
    if not is_admin and degrees_check == "degree_not_in_quote":
        # issue #120：訪客只看證據句支持的學位、不看「可能不能讀」；工作台照舊看全部與警告
        quotes = [extracted.get("degrees_evidence")]
        if rules.degree_evidence_kind(degrees, quotes) == "partial":
            degrees = [d for d in degrees if rules.degree_supported(d, quotes)]
        degrees_check = None  # 證據句完全沒提學位時照樣顯示全部（使用者選 A）
    profile = get_profile(session, CURRENT_USER_ID) if is_admin else None
    shown = card_cycle(list(row.cycles), profile.nationality if profile else None)  # 國籍只在本機用來挑申請期
    return ScholarshipDetail(
        deadline_line=describe_cycle(shown, datetime.now(UTC), label=False, inferred_note=is_admin) if shown else None,
        amount_headline=amounts.headline(amount_items(row.extracted)),
        id=row.id,
        has_unseen_changes=any(c.unseen for c in changes),
        name=row.name,
        provider=row.provider,
        countries=country_list(row.countries),
        degrees=degrees,
        fields=list(row.fields),
        coverage=row.coverage,
        amount=row.amount,
        amounts=[AmountOut(**item) for item in amount_items(extracted)],
        language_requirements=row.language_requirements,
        other_eligibility=row.other_eligibility,
        how_to_apply=row.how_to_apply or "unclear",  # 改版前抽的資料沒有
        how_to_apply_evidence=extracted.get("how_to_apply_evidence"),
        how_to_apply_check=verification.get("how_to_apply"),
        no_date_text=no_date_sentence(
            row.no_date_reason, extracted,
            last_seen=last_seen_by_source(session, [row.source_id]).get(row.source_id) if row.source_id else None,
        ),
        nationality_groups=groups.shown_names(row.nationality_scope, extracted.get("nationality_groups", [])),
        nationality_scope=row.nationality_scope,
        nationalities=country_list(row.nationalities),
        nationality_conditions=row.nationality_conditions,
        nationality_evidence=extracted.get("nationality_evidence"),
        nationality_check=verification.get("nationality"),
        degrees_evidence=extracted.get("degrees_evidence"),
        degrees_check=degrees_check,
        official_url=row.official_url,
        status=row.status.value,
        stale=stale_of(row, today),
        last_verified_at=row.last_verified_at,
        categories=categories,
        cycles=cycles,
        summary=[
            SummaryOut(text=s["text"], evidence=s["evidence"])
            for s in extracted.get("summary", [])
            if s.get("status") == "supported"  # 沒通過核對的不顯示（docs/summary-plan.md「Claude 自行決定」第 1 點）
        ],
        offered=extracted.get("offered", "unclear"),
        offered_evidence=extracted.get("offered_evidence"),
        next_cycle_note=extracted.get("next_cycle_note"),
        next_cycle_evidence=extracted.get("next_cycle_evidence"),
        other_dates=other_dates(extracted),
        requirements=requirements,
        scores=scores,
        changes=changes,
        tie=row.tie,
        tie_owner=tie_owner(row, programme_names(session, [row]).get(row.source_id or 0)),
        award_type=award_type_of(extracted),
        short_name=short_name_of(extracted),
        funding_level=funding_level_of(extracted),
        siblings=siblings_of(session, row, hidden),
    )


@router.post("/{scholarship_id}/seen", response_model=SeenOut, dependencies=[Depends(require_admin)])
def mark_changes_seen(scholarship_id: int, session: DbSession) -> SeenOut:
    """使用者點進詳情頁後標記變更已讀（階段 4），讓列表頁的更新鈴鐺熄滅。"""
    row = session.get(Scholarship, scholarship_id)
    if row is None:
        raise HTTPException(status_code=404, detail="找不到這筆獎學金")
    now = datetime.now(UTC)
    row.changes_seen_at = now
    session.commit()
    return SeenOut(seen_at=now)
