"""人工修正的欄位（issue #162，docs/fix-303-plan.md）：重抽時引用還在官網就沿用，不被 AI 蓋掉。

放在 extracted["manual"]，格式和修正檔（scripts/apply_manual.py）一樣：
    {"windows": {"value": [...], "evidence": ["官網逐字原文", ...], "at": "2026-12-23"}}
欄位名用 ScholarshipDraft 的欄位名；國籍的幾個欄位合成一個 nationality；另外有 OTHER_FIELDS 那幾個。
evidence 是空清單代表原文沒有可引用的句子（例如合併重複），一律沿用。
"""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints, TypeAdapter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.documents.checks import quote_in_source, quote_in_table_text
from app.features.scholarships import amounts, verify
from app.features.scholarships.models import Scholarship
from app.features.scholarships.schemas import (
    NationalityScope,
    ScholarshipDraft,
    SummarySentence,
)
from app.features.scholarships.summary import SUMMARY_VERSION


class NationalityValue(BaseModel):
    """nationality 的 value：整組換掉，沒寫的當成沒有，才不會留下 AI 的舊國家清單。"""

    model_config = ConfigDict(extra="forbid")

    nationality_scope: NationalityScope
    nationalities: list[str] = []
    nationality_groups: list[str] = []
    nationality_conditions: str | None = None


# 不在 ScholarshipDraft 裡、但可以人工指定的欄位與型別
OTHER_FIELDS: dict[str, Any] = {
    "summary": list[SummarySentence],
    "award_type": Literal["after_enrolment", "discount"],
    "official_url": str,
    "duplicate_of": int | None,
    "not_for_taiwan": StrictBool,  # 國籍名單看不出來、但台灣學生不能申請（issue #174，taiwan.py）
    "short_name": Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)],  # 英文短名（ADR-171）
    "funding_level": amounts.FundingLevel,  # 補助程度（docs/rebrand-plan.md 段 B）
}
# 有自己引用欄位的，引用跟著換成人工附的第一句，網頁上才會顯示對的原文
QUOTE_FIELDS = {
    "nationality": "nationality_evidence", "degrees": "degrees_evidence", "offered": "offered_evidence",
    "how_to_apply": "how_to_apply_evidence", "missing_date": "missing_date_evidence",
    "next_cycle_note": "next_cycle_evidence", "not_scholarship": "not_scholarship_evidence",
    "listing_page": "listing_page_evidence",
}


def parse(field: str, value: Any) -> Any:
    """把 value 換成那個欄位的型別；欄位名或格式不對就丟 ValueError（pydantic 的錯誤也是 ValueError）。"""
    if field == "nationality":
        return NationalityValue.model_validate(value)
    if field in OTHER_FIELDS:
        return TypeAdapter(OTHER_FIELDS[field]).validate_python(value)
    if field not in ScholarshipDraft.model_fields or field.endswith("evidence") or field.startswith("nationalit"):
        raise ValueError(f"不能人工指定的欄位：{field}")
    annotation: Any = ScholarshipDraft.model_fields[field].annotation
    return TypeAdapter(annotation).validate_python(value)


def nested_quotes(value: Any) -> list[str]:
    """value 裡每一項自己附的引用，例如每個截止日、每筆金額的 evidence。"""
    items = value if isinstance(value, list) else []
    return [q for item in items if isinstance(item, dict) for key, q in item.items() if key.endswith("evidence") and q]


def missing_quotes(entry: dict[str, Any], text: str) -> list[str]:
    """這個人工欄位的引用裡，原文找不到的那幾句。每一項自己的引用可能是 AI 從表格抄的，允許表格的寬鬆找法。"""
    missing = [q for q in entry["evidence"] if not quote_in_source(q, text)]
    return missing + [
        q for q in nested_quotes(entry["value"]) if not (quote_in_source(q, text) or quote_in_table_text(q, text))
    ]


def overlay(
    draft: ScholarshipDraft, extracted: dict[str, Any], entries: dict[str, Any]
) -> tuple[ScholarshipDraft, dict[str, Any]]:
    """把人工值蓋到（初稿, 要存的抽取結果）上，核對狀態與算出來的欄位也由人工值產生；重複套用結果一樣。"""
    if not entries:
        return draft, extracted
    values = {field: parse(field, entry["value"]) for field, entry in entries.items()}
    updates: dict[str, Any] = {}
    for field, value in values.items():
        if isinstance(value, NationalityValue):
            updates |= value.model_dump()
        elif field in ScholarshipDraft.model_fields:
            updates[field] = value
        if field in QUOTE_FIELDS:
            updates[QUOTE_FIELDS[field]] = next(iter(entries[field]["evidence"]), None)
    if "categories" not in values and len(draft.categories) == 1:
        # 只有一種時，類別就是整個獎學金（ADR-040）：名稱、學位、國家跟著換，頁面上下才不會矛盾
        only = draft.categories[0]
        same: dict[str, Any] = {k: updates[k] for k in ("degrees", "degrees_evidence", "countries") if k in updates}
        if "name" in updates and only.name == draft.name:
            same["name"] = updates["name"]
        if same:
            updates["categories"] = [only.model_copy(update=same)]
    draft = draft.model_copy(update=updates)
    dumped = draft.model_dump(mode="json")
    new = {**extracted, **{key: dumped[key] for key in updates}, "manual": entries}
    new["verification"] = checked(draft, extracted["verification"], values)
    if "windows" in values:
        # 放在函式裡匯入：extract 也用到這個模組，放在檔案開頭會互相匯入
        from app.features.scholarships.extract import earliest_deadline

        new["deadline"] = earliest_deadline(draft.windows)
    if "amounts" in values:
        new["amount"] = amounts.describe([{**item, "status": "supported"} for item in dumped["amounts"]])
    if "summary" in values:
        new["summary"] = [{**sentence.model_dump(), "status": "supported"} for sentence in values["summary"]]
        new["summary_from"] = SUMMARY_VERSION
    return draft, new


def checked(draft: ScholarshipDraft, verification: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """人工欄位的核對狀態：人看過原文，所以算有依據；AI 那次留下的理由、原答案與問題一起拿掉。"""
    status = dict(verification)
    claimed = verify.claims(draft)
    if "nationality" in values:
        status["nationality"] = "empty" if draft.nationality_scope == "unclear" else "supported"
    if "degrees" in values:
        status["degrees"] = "supported" if draft.degrees else "empty"
    if "windows" in values:
        # 年月日不齊全的照舊標 incomplete：只有月日的由程式推算年份（ADR-110）
        status["deadlines"] = ["supported" if verify.window_value(w) else "incomplete" for w in draft.windows]
        status.pop("missed_date", None)
    if "amounts" in values:
        status["amounts"] = ["supported"] * len(draft.amounts)
    if "categories" in values:
        status["categories"] = {}
    for field in ("offered", "how_to_apply", "not_scholarship", "listing_page"):
        if field in values:
            status.pop(field, None)
            if field in claimed:
                status[field] = "supported"
    stale = {"nationality": "nationality_not_in_source", "categories": "quota_sum_mismatch", "total_quota": "quota_sum_mismatch"}
    gone = tuple(prefix for field, prefix in stale.items() if field in values)
    if gone and "issues" in status:
        status["issues"] = [issue for issue in status["issues"] if not issue.startswith(gone)]
    for key in ("reasons", "original"):
        kept = {k: v for k, v in status.pop(key, {}).items() if field_of(k) not in values}
        if kept:
            status[key] = kept
    return status


def field_of(claim: str) -> str:
    """核對項目代號對應的人工欄位：deadline:0 → windows、amount:1 → amounts，其他同名。"""
    name = claim.split(":")[0]
    return {"deadline": "windows", "amount": "amounts"}.get(name, name)


def carry_over(
    old: dict[str, Any], draft: ScholarshipDraft, extracted: dict[str, Any], text: str
) -> tuple[ScholarshipDraft, dict[str, Any]]:
    """重抽後把上一版的人工欄位帶過來。text 是新版原文；有一句引用不見了，那個欄位就改用新抽的，並記下來給每日報告。"""
    entries: dict[str, Any] = old.get("manual") or {}
    kept = {field: e for field, e in entries.items() if not e["evidence"] or not missing_quotes(e, text)}
    draft, extracted = overlay(draft, extracted, kept)
    if dropped := [field for field in entries if field not in kept]:
        if "summary" in dropped:  # 舊的人工介紹不沿用，拿掉後由 AI 重寫（summary.reusable_summary 可能已經帶過來）
            extracted = {k: v for k, v in extracted.items() if k not in ("summary", "summary_from")}
        extracted = {**extracted, "manual_dropped": {"fields": dropped, "at": datetime.now(UTC).isoformat()}}
    return draft, extracted


def quotes(extracted: dict[str, Any]) -> list[tuple[str, str]]:
    """人工欄位要在官網找得到的（欄位, 引用）；有一句不見了就要重抽（relevance.decide）。"""
    entries = [(field, e) for field, e in (extracted.get("manual") or {}).items() if e["evidence"]]
    return [(field, q) for field, e in entries for q in [*e["evidence"], *nested_quotes(e["value"])]]


# 每日報告用的欄位名稱
LABELS = {
    "windows": "截止日", "amounts": "金額", "coverage": "補助內容", "degrees": "學位", "countries": "國家",
    "how_to_apply": "申請方式", "other_eligibility": "其他條件", "requirements": "申請文件", "categories": "名額類別",
    "name": "名稱", "provider": "提供單位", "offered": "這一屆有沒有開", "nationality": "國籍", "summary": "介紹",
    "award_type": "獎學金類型", "official_url": "官網連結", "duplicate_of": "重複標記", "not_for_taiwan": "台灣學生不能申請", "fields": "領域",
    "language_requirements": "語言要求", "missing_date": "沒有截止日的原因", "next_cycle_note": "下一屆的說明",
    "short_name": "英文短名", "funding_level": "補助程度",
}


def dropped_since(session: Session, since: datetime) -> list[tuple[str, list[str]]]:
    """since 以後因為官網改了而移除人工值的獎學金：（名稱, 欄位）。每日報告用。"""
    rows = session.scalars(
        select(Scholarship).where(Scholarship.extracted.has_key("manual_dropped")).order_by(Scholarship.id)
    )
    return [
        (row.name, [LABELS.get(field, field) for field in dropped["fields"]])
        for row in rows
        if datetime.fromisoformat((dropped := row.extracted["manual_dropped"])["at"]) >= since
    ]
