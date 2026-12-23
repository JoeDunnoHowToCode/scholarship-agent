"""驗證者（ADR-008、045）：核對截止日、國籍資格、學位能不能在原文找到依據。

三關：先跑程式檢查（rules.py，不花錢），再由程式確認引用存在於原文，
最後請 AI 判斷引用是否支持抽出來的值。任一關沒過就是「待確認」；
國籍資格沒過就改成 unclear（原文沒說清楚，絕不推定可以，ADR-043）。
"""

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core import prompts
from app.core.llm.base import StructuredLLM
from app.features.documents.checks import (
    quote_in_source,
    quote_in_table_text,
    surrounding,
)
from app.features.scholarships import amounts, countries, rules
from app.features.scholarships.schemas import ScholarshipDraft, WindowDraft

PROMPT_VERSION = "verify-7"  # 改提示詞就要改版本號；12-23：加問金額與截止日是不是這一筆的（issue #162）

# 每個欄位的結果：
# supported 有依據；empty 沒抽到值（沒有要核對的）；no_evidence 有值但沒附引用；
# quote_not_found 引用不在原文裡；not_supported 引用不支持這個值；conflict 長文件各節說法不同；
# year_not_in_quote 截止日的年份不在引用裡；degree_not_in_quote 學位的關鍵字不在引用裡
Status = Literal[
    "supported",
    "empty",
    "no_evidence",
    "quote_not_found",
    "not_supported",
    "conflict",
    "year_not_in_quote",
    "degree_not_in_quote",
    "incomplete",  # 截止日的年月日不齊全，不能建成申請期
    "closes_before_opens",  # 截止日早於開放日（ADR-103）
]

PROMPT = prompts.load(PROMPT_VERSION)  # 文字在 backend/prompts/（ADR-088）


class Verdict(BaseModel):
    supported: bool = Field(description="引用是否足以支持這個值")
    reason: str = Field(description="一句話說明")


class ClaimVerdict(BaseModel):
    claim: str = Field(description="要判斷的項目代號，照抄，例如 nationality、deadline:0")
    supported: bool = Field(description="引用是否足以支持這個值")
    reason: str = Field(description="一句話說明")


class Verdicts(BaseModel):
    verdicts: list[ClaimVerdict]


def window_value(window: WindowDraft) -> str | None:
    """截止日的年月日都有才組成要核對的值，附上適用對象；不齊全回傳 None。"""
    if not (window.closes_year and window.closes_month and window.closes_day):
        return None
    date = f"{window.closes_year:04d}-{window.closes_month:02d}-{window.closes_day:02d}"
    who = f"{window.nationality_scope} {', '.join([*window.nationalities, *window.nationality_groups])}".strip()
    return f"{date}（適用國籍：{who}；申請類型：{window.funding}）"


def claims(draft: ScholarshipDraft) -> dict[str, tuple[Any, str | None]]:
    """要核對的項目：（值, 引用）。每個申請窗口各一項（ADR-047）。"""
    nationality = (
        None
        if draft.nationality_scope == "unclear"
        # 群組代號也列出來（ADR-109），核對的 AI 才知道「listed」指的是哪些人
        else f"{draft.nationality_scope} {', '.join([*draft.nationalities, *draft.nationality_groups])}".strip()
    )
    found: dict[str, tuple[Any, str | None]] = {
        "nationality": (nationality, draft.nationality_evidence),
        "degrees": (draft.degrees, draft.degrees_evidence),
    }
    for index, window in enumerate(draft.windows):
        found[f"deadline:{index}"] = (window_value(window), window.evidence)
    if draft.offered in ("yes", "no"):
        # ADR-111：今年有沒有開也要核對；沒寫（unclear）就不核對
        found["offered"] = (OFFERED_CLAIMS[draft.offered], draft.offered_evidence)
    if draft.how_to_apply != "unclear":
        # ADR-119：申請方式也要核對；沒寫（unclear）就不核對
        found["how_to_apply"] = (HOW_TO_APPLY_CLAIMS[draft.how_to_apply], draft.how_to_apply_evidence)
    if draft.not_scholarship:
        # A2 C（ADR-107）：判斷不是獎學金會停用來源，所以也要核對；「這一屆沒有」不算（那是 offered=no）
        found["not_scholarship"] = (NOT_SCHOLARSHIP_CLAIM, draft.not_scholarship_evidence)
    if draft.listing_page:
        # ADR-140：判斷是總表也會停用來源，所以也要核對
        found["listing_page"] = (LISTING_PAGE_CLAIM, draft.listing_page_evidence)
    return found


OFFERED_CLAIMS = {
    "yes": "這一屆或下一屆有提供這個獎學金",
    "no": "這一屆或下一屆不提供這個獎學金（不開辦、停止招生、沒有獎學金或只收自費生）",
}
HOW_TO_APPLY_CLAIMS = {
    "separate": "要另外申請這個獎學金，不用先拿到入學許可",
    "after_offer": "先拿到入學許可，再另外申請這個獎學金",
    "with_admission": "和入學申請一起申請這個獎學金（同一份申請，或在入學申請裡勾選）",
    "automatic": "不用申請，符合條件就一定會拿到這個獎學金（不是「自動列入評選、還要競爭」）",
    "after_enrolment": "入學之後才能申請這個獎學金",
}
NOT_SCHOLARSHIP_CLAIM = "這個學校或學程完全不提供任何獎學金或補助（不是只有這一屆、這次招生沒有，也不是只講學費）"
LISTING_PAGE_CLAIM = "這一頁是列出很多種不同獎學金的總表，各獎學金的細節在別的網頁（不是只介紹一個獎學金、或同一個提供者的幾種獎學金）"


def window_rule(window: WindowDraft) -> Status | None:
    """一個截止日的程式檢查：年份要在引用裡（ADR-045）、截止不能早於開放（ADR-103）；沒問題回傳 None。"""
    if window.closes_year and not rules.deadline_year_in_quote(window.closes_year, window.evidence):
        return "year_not_in_quote"
    opens = (window.opens_year, window.opens_month, window.opens_day)
    closes = (window.closes_year, window.closes_month, window.closes_day)
    if all(opens) and all(closes) and closes < opens:
        return "closes_before_opens"
    return None


def rule_status(field: str, draft: ScholarshipDraft) -> Status | None:
    """程式檢查（ADR-045）：截止日年份要在引用裡、學位關鍵字；沒問題回傳 None。"""
    if field.startswith("deadline:") and (problem := window_rule(draft.windows[int(field.split(":")[1])])):
        return problem
    quotes = [draft.degrees_evidence]
    if field == "degrees" and not all(rules.degree_supported(d, quotes) for d in draft.degrees):
        return "degree_not_in_quote"
    return None


def category_degree_issues(
    degrees: Sequence[str], category_evidence: str | None, draft_evidence: str | None, *, multiple: bool
) -> list[str]:
    """一個類別的學位檢查；抽取和 scripts/recheck_degrees.py 重算時共用，兩邊的結果才會一致（issue #132）。"""
    # ADR-046：有多個類別時只看這一類自己的學位引用；只有一個類別時才能用整個獎學金的
    quotes = [category_evidence] + ([] if multiple else [draft_evidence])
    return [f"degree_not_in_quote:{d}" for d in degrees if not rules.degree_supported(d, quotes)]


def category_issues(draft: ScholarshipDraft, source: str) -> dict[str, list[str]]:
    """每個類別的程式檢查：名稱、名額、學位關鍵字（ADR-045 第 2、3、4 條）。"""
    found: dict[str, list[str]] = {}
    for category in draft.categories:
        issues = []
        # 只有一個類別時，名稱照規定用獎學金名稱，名稱檢查只對多個類別有意義
        multiple = len(draft.categories) > 1
        if multiple and (name_issue := rules.category_name_issue(category.name, source)):
            issues.append(name_issue)
        if category.quota is not None and not rules.number_in_source(category.quota, source):
            issues.append("quota_not_in_source")
        issues += category_degree_issues(
            category.degrees, category.degrees_evidence, draft.degrees_evidence, multiple=multiple)
        if issues:
            found[category.name] = issues
    return found


def other_issues(draft: ScholarshipDraft, source: str) -> list[str]:
    """名額加總（第 5 條）與國名（第 4 條）。"""
    issues = []
    if rules.quota_sum_mismatch(draft.total_quota, [c.quota for c in draft.categories]):
        issues.append("quota_sum_mismatch")
    # 國碼對應的任一常見名稱出現在原文就算（ADR-054，例如 KR 對應 Korea、South Korea）
    group = rules.excluded_as_group(draft.nationality_scope, draft.nationality_evidence)
    issues += [
        f"nationality_not_in_source:{n}"
        for n in draft.nationalities
        if n not in group and not any(rules.name_in_source(name, source) for name in countries.names_for(n))
    ]
    return issues


def award_claims(
    draft: ScholarshipDraft, amount_statuses: Sequence[str], windows: Sequence[int]
) -> dict[str, tuple[str, str]]:
    """要問「是不是這一筆獎學金的」的項目（issue #162）：程式核對通過、會顯示的金額，和 windows 列出的第幾個截止日。"""
    found: dict[str, tuple[str, str]] = {}
    for index, (amount, status) in enumerate(zip(draft.amounts, amount_statuses, strict=True)):
        if status == "supported" and amount.for_this and amount.evidence:
            value = amounts.describe([{**amount.model_dump(), "status": status}])
            found[f"award_amount:{index}"] = (value or "", amount.evidence)
    how = "" if draft.how_to_apply == "unclear" else f"；{HOW_TO_APPLY_CLAIMS[draft.how_to_apply]}"
    for index in windows:
        window = draft.windows[index]
        if window.kind != "scholarship" and not (
            window.kind == "admission_only" and draft.how_to_apply == "with_admission"
        ):
            continue  # 不會變成申請期的不用問（和 extract.save_cycles 同一條規則，ADR-105、119）
        year = f"{window.closes_year} 年 " if window.closes_year else ""
        label = f"（{window.label}）" if window.label else ""
        value = f"{year}{window.closes_month} 月 {window.closes_day} 日截止{label}{how}"
        found[f"award_deadline:{index}"] = (value, window.evidence or "")
    return found


def judge(
    llm: StructuredLLM, to_ask: Mapping[str, tuple[Any, str]], prompt: str = PROMPT, name: str = "", source: str = ""
) -> dict[str, ClaimVerdict]:
    """把要核對的項目（值, 引用）一次問完 AI，回傳每一項的判斷；scripts/verify_cases.py 用 prompt 比較新舊版。
    name、source 是獎學金名稱與原文：award_ 開頭的項目要知道是哪一筆，並附上引用的前後文。"""
    lines = [f"- {field}：值 = {value}；引用 = 「{evidence}」" + (
        f"；前後文 = 「{surrounding(evidence, source)}」" if field.startswith("award_") else ""
    ) for field, (value, evidence) in to_ask.items()]
    verdicts = llm.extract(prompt.format(claims="\n".join(lines), name=name), Verdicts)
    return {v.claim: v for v in verdicts.verdicts}


def original_answers(draft: ScholarshipDraft, status: Mapping[str, Status]) -> dict[str, Any]:
    """會被 apply_verification 改成 unclear 的欄位，先記下 AI 原本的答案。"""
    answers: dict[str, Any] = {
        "nationality": {
            "scope": draft.nationality_scope,
            "nationalities": draft.nationalities,
            "groups": draft.nationality_groups,
        },
        "offered": draft.offered,
        "how_to_apply": draft.how_to_apply,
    }
    return {field: answer for field, answer in answers.items() if status.get(field, "empty") not in ("supported", "empty")}


def verify(
    llm: StructuredLLM, draft: ScholarshipDraft, source: str, conflicts: list[str]
) -> dict[str, Any]:
    status: dict[str, Status] = {}
    to_ask: dict[str, tuple[Any, str]] = {}
    for field, (value, evidence) in claims(draft).items():
        if field in conflicts:
            status[field] = "conflict"
        elif field.startswith("deadline:") and value is None:
            status[field] = "incomplete"  # 只有月份或沒有年份，不能建成申請期
        elif value in (None, []):
            status[field] = "empty"
        elif not evidence:
            status[field] = "no_evidence"
        elif problem := rule_status(field, draft):
            status[field] = problem  # 第一關：程式檢查
        elif not (quote_in_source(evidence, source) or quote_in_table_text(evidence, source)):
            # 第二關：引用必須存在於原文（表格的字被交錯排列時，允許切成幾截就近出現）
            status[field] = "quote_not_found"
        else:
            to_ask[field] = (value, evidence)
    # 金額先用程式核對引用與數字（docs/day-09.md「Claude 自行決定」第 21 點），通過的再問是不是這一筆的
    amount_statuses = [amounts.amount_status(a, source) for a in draft.amounts]
    # 只有月日的截止日程式會推算年份後顯示（ADR-110），引用在原文裡的也要問
    dated = [
        i for i, w in enumerate(draft.windows)
        if f"deadline:{i}" in to_ask or (
            status[f"deadline:{i}"] == "incomplete" and w.closes_month and w.closes_day and w.evidence
            and (quote_in_source(w.evidence, source) or quote_in_table_text(w.evidence, source))
        )
    ]
    to_ask |= award_claims(draft, amount_statuses, dated)
    reasons: dict[str, str] = {}
    other_award: list[str] = []  # 值本身有依據、但不是這一筆獎學金的（issue #162）
    if to_ask:
        # 第三關：只把需要判斷的項目一次問完；AI 沒回答到的項目算不支持
        answers = judge(llm, to_ask, name=draft.name, source=source)
        for claim in to_ask:
            answer = answers.get(claim)
            field = claim.removeprefix("award_")
            if answer and answer.supported:
                status.setdefault(field, "supported")
            else:
                if claim != field and status.get(field) != "not_supported":
                    other_award.append(field)
                status[field] = "not_supported"
                reasons[field] = answer.reason if answer else "核對的 AI 沒有回答這一項"
    original = original_answers(draft, status)
    return {
        "nationality": status["nationality"],
        "degrees": status["degrees"],
        # 每個申請窗口的核對結果，順序和 draft.windows 一樣
        "deadlines": [status[f"deadline:{i}"] for i in range(len(draft.windows))],
        "amounts": [status.get(f"amount:{i}", program) for i, program in enumerate(amount_statuses)],
        "categories": category_issues(draft, source),
        "issues": other_issues(draft, source),
        # 只有 AI 填了 yes／no、或判斷不是獎學金、是總表時才有這幾項
        **{field: status[field] for field in ("offered", "not_scholarship", "how_to_apply", "listing_page")
           if field in status},
        **({"other_award": other_award} if other_award else {}),
        # 只供事後查原因（issue #149），訪客 API 不回傳；沒有就不存
        **({"reasons": reasons} if reasons else {}),
        **({"original": original} if original else {}),
    }


def apply_verification(draft: ScholarshipDraft, verification: dict[str, Any]) -> ScholarshipDraft:
    """國籍資格、今年有沒有開（ADR-111）沒有通過驗證就改成 unclear；其他欄位保留值，由 verification 標示待確認。"""
    if verification["nationality"] not in ("supported", "empty"):
        draft = draft.model_copy(update={"nationality_scope": "unclear", "nationalities": []})
    if verification.get("offered", "supported") != "supported":
        draft = draft.model_copy(update={"offered": "unclear"})
    if verification.get("how_to_apply", "supported") != "supported":
        draft = draft.model_copy(update={"how_to_apply": "unclear"})  # ADR-119
    return draft
