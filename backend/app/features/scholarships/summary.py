"""獎學金說明（ADR-100 說明那條，docs/summary-plan.md）：2–3 句中文，每句附原文引用並核對三關。

獨立的一步，不改抽取的提示詞；有自己的版本號（extracted["summary_from"]），改版後只有新抽的頁用新提示詞。
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import prompts
from app.core.llm.base import StructuredLLM
from app.features.documents.checks import (
    quote_in_source,
    quote_in_table_text,
    surrounding,
)
from app.features.scholarships.amounts import describe, numbers_in
from app.features.scholarships.models import Scholarship, ScholarshipStatus
from app.features.scholarships.schemas import SummaryDraft, SummarySentence
from app.features.scholarships.verify import Verdicts

SUMMARY_VERSION = "summary-2"  # 改提示詞就要改版本號；12-23：只寫這一筆獎學金（issue #162）
CHECK_VERSION = "summary-check-2"
# 這些版本寫的介紹都算數：改版只用在新抽的頁，現有的不自動重寫，避免約 300 次付費呼叫（issue #162）
ACCEPTED_VERSIONS = ("summary-1", SUMMARY_VERSION)
PROMPT = prompts.load(SUMMARY_VERSION)  # 文字在 backend/prompts/（ADR-088）
CHECK_PROMPT = prompts.load(CHECK_VERSION)
MAX_SENTENCES = 3


DEGREE_NAMES = {"bachelor": "學士", "master": "碩士", "phd": "博士", "other": "其他"}


def about(row: Scholarship) -> str:
    """寫介紹時告訴 AI 是哪一筆：名稱、學位、核對通過的金額（沒通過的可能是別筆的，不給）。"""
    statuses = row.extracted.get("verification", {}).get("amounts", [])
    items = [{**a, "status": s} for a, s in zip(row.extracted.get("amounts", []), statuses, strict=False) if s == "supported"]
    lines = [f"- 名稱：{row.name}"]
    if row.degrees:
        lines.append("- 學位：" + "、".join(DEGREE_NAMES.get(d, d) for d in row.degrees))
    if amount := describe(items):
        lines.append(f"- 金額：{amount}")
    return "\n".join(lines)


def check_sentences(llm: StructuredLLM, sentences: list[SummarySentence], source: str, name: str = "") -> list[str]:
    """每句的核對結果：no_evidence、number_not_in_quote、quote_not_found、not_supported、supported。
    name 是獎學金名稱：講別筆獎學金的句子也算 not_supported（issue #162）。"""
    statuses: list[str] = []
    for sentence in sentences:
        if not sentence.evidence:
            statuses.append("no_evidence")
        elif not numbers_in(sentence.text) <= numbers_in(sentence.evidence):
            statuses.append("number_not_in_quote")  # 第一關：中文裡的每個數字都要在引用裡（1,400 和 1400 相同）
        elif not (quote_in_source(sentence.evidence, source) or quote_in_table_text(sentence.evidence, source)):
            statuses.append("quote_not_found")  # 第二關：引用要在原文裡（和 verify.py 一樣允許表格的字交錯）
        else:
            statuses.append("ask")
    # 第三關：剩下的一次問完；AI 沒回答到的算不支持（和 verify.py 一樣）
    to_ask = {f"s{i}": sentences[i] for i, status in enumerate(statuses) if status == "ask"}
    if to_ask:
        lines = [
            f"- {key}：句子 = {s.text}；引用 = 「{s.evidence}」；前後文 = 「{surrounding(s.evidence or '', source)}」"
            for key, s in to_ask.items()
        ]
        verdicts = llm.extract(CHECK_PROMPT.format(claims="\n".join(lines), name=name), Verdicts)
        answers = {v.claim: v.supported for v in verdicts.verdicts}
        for key in to_ask:
            statuses[int(key[1:])] = "supported" if answers.get(key) else "not_supported"
    return statuses


def make_summary(llm: StructuredLLM, source: str, award: str = "", name: str = "") -> list[dict[str, Any]]:
    """寫說明並核對，回傳最多 3 筆 {text, evidence, status}。award、name 說明是哪一筆（about、獎學金名稱）。"""
    sentences = llm.extract(PROMPT.format(text=source, award=award), SummaryDraft).sentences[:MAX_SENTENCES]
    statuses = check_sentences(llm, sentences, source, name)
    return [{"text": s.text, "evidence": s.evidence, "status": st} for s, st in zip(sentences, statuses, strict=True)]


def needs_summary(row: Scholarship) -> bool:
    """補抽說明時要不要做這筆：已封存、重複的不做（docs/summary-plan.md「Claude 自行決定」第 3 點），
    人工寫的也不做（issue #162）。"""
    return (
        row.status != ScholarshipStatus.ARCHIVED
        and row.duplicate_of is None
        and row.extracted.get("summary_from") not in ACCEPTED_VERSIONS
        and "summary" not in (row.extracted.get("manual") or {})
    )


def ensure_summary(session: Session, llm: StructuredLLM, row: Scholarship) -> bool:
    """還沒有說明就讀這筆抽取用的快照原文、產生並核對，寫進 extracted；回傳有沒有呼叫 AI。"""
    if row.extracted.get("summary_from") in ACCEPTED_VERSIONS or row.source_id is None:
        return False
    # 放在函式裡匯入：extract 的補抽指令也會用到這個模組，放在檔案開頭會互相匯入
    from app.features.scholarships.extract import snapshot_text

    source = snapshot_text(session, row.source_id, row.extracted.get("meta", {}).get("snapshots", []))
    made = make_summary(llm, source, about(row), row.name)
    row.extracted = {**row.extracted, "summary": made, "summary_from": SUMMARY_VERSION}  # JSONB 整個重新指定
    return True


def summarize_source(session: Session, llm: StructuredLLM, source_id: int) -> int:
    """抽完一個來源後，替它的每一筆獎學金補說明（ADR-108：一頁可能有好幾筆）；回傳呼叫了幾次。"""
    rows = session.scalars(select(Scholarship).where(Scholarship.source_id == source_id).order_by(Scholarship.id))
    return sum(ensure_summary(session, llm, row) for row in rows.all() if needs_summary(row))


def reusable_summary(old: dict[str, Any] | None, new_text: str) -> dict[str, Any]:
    """重抽時沿用舊的獎學金說明（docs/slim-down-plan.md）：版本在 ACCEPTED_VERSIONS 裡、有通過核對的句子，
    而且每句通過核對的原文引用在新版網頁都還找得到，就原樣保留 summary 與 summary_from。"""
    if not old or old.get("summary_from") not in ACCEPTED_VERSIONS:
        return {}
    items = old.get("summary") or []
    supported = [s for s in items if s.get("status") == "supported" and s.get("evidence")]
    if not supported:
        return {}
    if all(quote_in_source(s["evidence"], new_text) or quote_in_table_text(s["evidence"], new_text) for s in supported):
        return {"summary": items, "summary_from": old["summary_from"]}
    return {}
