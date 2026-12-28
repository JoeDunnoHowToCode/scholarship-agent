"""獎學金的金額（第 9 天，ADR-070）：每個金額一筆，附用途與原文引用；程式核對引用與數字，產生列表與文字用的說明。"""

import math
import re
import unicodedata
from typing import Any, Literal

import pycountry

from app.features.documents.checks import quote_in_source, quote_in_table_text
from app.features.scholarships.schemas import AmountDraft

# 中文單位：「1 萬 6 千」「3 萬」「1.6 萬」「5 千」（教育部簡章的寫法）
_WAN = re.compile(r"(\d+(?:\.\d+)?)\s*[萬万](?:\s*(\d+)\s*千)?")
_QIAN = re.compile(r"(\d+(?:\.\d+)?)\s*千")
# 一串數字，中間可以夾逗號或點，例如 1,400、5.613,10、2.5
_TOKEN = re.compile(r"\d+(?:[.,]\d+)*")
# 空格當千分位（9 000€）：空格後面剛好三位數才算；NFKC 已把不換行空格換成一般空格
_SPACE_THOUSANDS = re.compile(r"(?<=\d) (?=\d{3}(?!\d))")


def _parse(token: str) -> float | None:
    """1,400 → 1400；5,613.10 → 5613.1；2.5 → 2.5。最後一段只有 1–2 位數的是小數點，其他每段要剛好 3 位數（千分位）。"""
    parts = re.split(r"[.,]", token)
    if len(parts) == 1:
        return float(token)
    whole, decimal = (parts[:-1], parts[-1]) if len(parts[-1]) in (1, 2) else (parts, "")
    if any(len(part) != 3 for part in whole[1:]):
        return None  # 不是金額的寫法，例如 1.2.3
    return float("".join(whole) + (f".{decimal}" if decimal else ""))


def numbers_in(text: str) -> set[float]:
    """文字裡寫到的所有數字；用來確認引用裡真的有那個金額。"""
    text = unicodedata.normalize("NFKC", text)  # 全形數字與標點換成半形
    found: set[float] = set()

    def wan(match: re.Match[str]) -> str:
        extra = float(match[2]) * 1000 if match[2] else 0.0
        found.add(round(float(match[1]) * 10000 + extra, 2))  # round：1.6 × 10000 的浮點誤差
        return " "  # 換掉這一段，下面才不會把「1 萬 6 千」裡的 1、6 也當成數字

    def qian(match: re.Match[str]) -> str:
        found.add(round(float(match[1]) * 1000, 2))
        return " "

    text = _SPACE_THOUSANDS.sub("", _QIAN.sub(qian, _WAN.sub(wan, text)))
    for token in _TOKEN.findall(text):
        number = _parse(token)
        if number is not None:
            found.add(number)
    return found


# 官網用文字寫全免、沒寫數字 100（issue #150）。做法：先拿掉和學費無關的生活費金額與「不用付學費」的說法，
# 剩下的字只要有一點像部分減免、有條件或否定，就不放行；寧可多警告，也不把部分減免當成全免。
_FEE = r"(?:tuition|participation|(?:programme |program )?fees?\b)"
_CURRENCY = r"(?:[€£$]|\b(?:EUR|GBP|USD|CHF|DKK|SEK|NOK|euros?|pounds?)\b)"
_MONEY = rf"(?:up to )?{_CURRENCY}? ?~?\d[\d.,]*(?: \d{{3}})* ?{_CURRENCY}?"
_LIVING_MONEY = re.compile(
    rf"{_MONEY} ?(?:per month|/ ?month|a month|monthly|(?:towards|for) living)"
    rf"|monthly (?:allowance|stipend|scholarship) of {_MONEY}|{_MONEY} ?(?=\+ ?fee waiv)", re.IGNORECASE)
# 不用付：do not (have to) pay fees、not be charged tuition fees、pay no tuition fees、No tuition fees
_NOT_PAY = re.compile(
    rf"(?:(?:\bnot|n't) (?:be |have to |need to |required to )?(?:pay|charged)(?: for)?|\bpay no)"
    rf" (?:(?:any|the|their|your|programme|program) )*{_FEE}(?: fees?| costs?)?+"
    r"(?! (?:waiver|reduction|in full|in advance|upfront|until|above|over|more))"
    # 整句就是 No tuition fees；後面還有動詞的不算（No tuition fees are covered）
    rf"|^no {_FEE}(?: fees?| costs?)?+(?= for\b|[^\w ]|$)", re.IGNORECASE)
_DOUBT = re.compile(
    rf"{_CURRENCY}|\bpart(?:s|ly|ial|ially)?\b(?!-time)|\bportion|\bhalf\b|\bthird|\bquarter|\bsome of|\bremaining"
    r"|\breduced|\bdown to|\bdiscount|\bdifference|\bsurcharge|\bdeposit|\bexcept|\bunless|\bup to (?!\w+ (?:years|months|semesters"
    r"|applicants|students|places)\b)|\bmaximum of (?!\w+ (?:years|months|semesters)\b)"
    rf"|\b(?:contribut\w+ to|towards?) (?:(?:the|your|their) )?{_FEE}"
    r"|\b(?:for|in|during|of) (?:the|your) first (?:year|semester)|\bfor (?:one|1|a single) (?:year|semester|term)\b"  # 只免一段時間
    r"|\badditional|\bextra\b|\bworth\b|\bvalued at|\d[.,]\d{3}|\b(?!20\d\d\b)\d{4,}"  # 寫了金額；20xx 是年份
    r"|\bbut pay|\bby (?:the )?(?:student|applicant|candidate)s?\b|\bwithout (?!a scholarship)"
    r"|\bnot\b|n't\b|\bcannot\b|\bno\b|\bnever\b"  # 否定
    r"|\b(?:can|may|might|could) be (?:\w+ )?(?:waived|covered|exempt\w*|paid)|\bmust\b|\b(?:have|has|need|required) to pay|\bshould pay"  # 有條件、要自己付
    r"|\b(?:application|admission|visa|processing) fees?", re.IGNORECASE)
_PERCENT = re.compile(r"(\d+(?:[.,]\d+)?) ?(?:%|per ?cent)", re.IGNORECASE)
_FULL_WAIVER = re.compile(
    rf"\bwaiv\w+ (?:[\w'-]+ ){{0,4}}?{_FEE}|{_FEE}[ -](?:[\w'-]+[ -]){{0,4}}?waiv"  # waives tuition、fee is waived
    rf"|\bexempt\w* (?:[\w'-]+ ){{0,5}}?{_FEE}|\bfree tuition"
    rf"|\bfull {_FEE}(?: fees?)? (?:reduction|coverage|remission|scholarship)|\bfull coverage of (?:the )?{_FEE}"
    # covers all tuition fees、provide full home tuition fees
    rf"|\b(?:cover\w*|provid\w+|pays)[: ]+(?:up )?(?:the )?(?:full|all|total|entire|whole) (?:the |of the |home |postgraduate )*{_FEE}"
    # 寫明由獎學金支付：covers the tuition fees、fees are covered by；to cover 這種不確定的不算
    rf"|\b(?:covers|will cover):? (?:the |your |yearly |student )*{_FEE}"
    rf"|{_FEE} (?:fees? |costs? )?(?:(?:is|are|will be) )?covered"
    rf"|{_FEE} (?:[\w'-]+ ){{0,4}}?fully (?:covered|paid|funded)"
    rf"|\b(?:pays your|covers) (?:[\w'-]+ ){{0,5}}?{_FEE} (?:[\w'-]+ )?in full", re.IGNORECASE)


def says_full_waiver(quote: str) -> bool:
    """引用有沒有寫明學費或參加費全免，例如 the tuition fee is waived；看不準就回傳 False。"""
    text = unicodedata.normalize("NFKC", quote).replace("\u00ad", "").replace("’", "'")  # U+00AD 是隱形連字號
    text = _LIVING_MONEY.sub(" ", " ".join(re.sub(r"[()]", " ", text).split()))
    rest = _NOT_PAY.sub(" ", text)
    if _DOUBT.search(rest) or any(number != "100" for number in _PERCENT.findall(rest)):
        return False
    return rest != text or _FULL_WAIVER.search(rest) is not None


SEMESTER = re.compile(r"semester|semestre|學期", re.IGNORECASE)


def amount_status(amount: AmountDraft, source: str) -> str:
    """金額的核對結果，只用程式、不另外問 AI（docs/day-09.md「Claude 自行決定」第 21 點）：
    supported、no_evidence、invalid_currency、quote_not_found、number_not_in_quote、period_mismatch。
    數字可以是引用裡寫的，或引用裡兩個數字的差。"""
    if not amount.evidence:
        return "no_evidence"
    if pycountry.currencies.get(alpha_3=amount.currency.upper()) is None:
        return "invalid_currency"
    # 和驗證者一樣：表格的字被交錯排列時，允許引用切成幾截就近出現
    if not (quote_in_source(amount.evidence, source) or quote_in_table_text(amount.evidence, source)):
        return "quote_not_found"
    numbers = numbers_in(amount.evidence)
    # 免學費就是 100%（issue #150）：引用用文字寫明全免時，不用再找數字 100
    if (amount.percent == 100 and amount.value is None and amount.kind == "tuition_coverage"
            and says_full_waiver(amount.evidence)):
        return period_check(amount)
    # 百分比（C1 B，ADR-107）：引用裡要有這個百分比；同時有金額時金額也要在引用裡
    if amount.percent is not None and not any(math.isclose(number, amount.percent) for number in numbers):
        return "number_not_in_quote"
    if amount.value is None and amount.percent is not None:
        return period_check(amount)
    # 差額也算（C2 A，ADR-107）：原文寫原價與實付時，存的是減了多少
    differences = {a - b for a in numbers for b in numbers if a > b}
    if amount.value is None or not any(math.isclose(number, amount.value) for number in numbers | differences):
        return "number_not_in_quote"
    return period_check(amount)


def period_check(amount: AmountDraft) -> str:
    """引用寫每學期卻存成每年（ADR-103）；不知道一年幾學期，不換算，只標待確認。"""
    if amount.period == "year" and amount.evidence and SEMESTER.search(amount.evidence):
        return "period_mismatch"
    return "supported"


# 列表上的大概金額先找哪一種用途（docs/day-09.md「Claude 自行決定」第 23 點）
KIND_ORDER = ("living_allowance", "tuition_coverage", "travel", "other")
PERIOD_NAMES = {"month": "每月", "year": "每年", "total": "總額", "once": "一次", "first_year": "第一年", "unclear": ""}
# 同一種用途有好幾種期間時，列表先挑哪一種（字典的順序）：每月最能比較，總額與一次比較難比
PERIOD_ORDER = list(PERIOD_NAMES)


def money(value: float) -> str:
    """1400 → 1,400；1350.5 → 1,350.50。"""
    return f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"


def own(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """只留這個獎學金的錢（ADR-105）；同一頁其他補助的照樣存著，但不算。舊資料沒有 for_this，當成是。"""
    return [item for item in items if item.get("for_this", True)]


# 只給歐盟／歐洲經濟區的寫法（issue #170）：拿掉國名和「學生、公民」這類字後什麼都不剩，才算只給他們
_EU = re.compile(r"歐盟|歐洲經濟區|\bEU\b|\bEEA\b|European Union|European Economic Area", re.IGNORECASE)
_EU_NEIGHBOURS = r"瑞士|冰島|挪威|列支敦斯登|Switzerland|Iceland|Norway|Liechtenstein"
_WHO = (
    r"只給|僅限|只限|的|學生|公民|國民|國家|國籍|申請人|與|和|及"
    r"|\b(?:only|for|from|of|the|with|and|or|all|plus|students?|citizens?|citizenship|nationals?|nationality|nationalities"
    r"|applicants?|residents?|passport|holders?|member|states|countries)\b"
)
_EU_FILLER = re.compile(rf"{_EU.pattern}|{_EU_NEIGHBOURS}|{_WHO}|[\s、,/()（）—–-]", re.IGNORECASE)
_NARROWER = re.compile(r"\S+籍除外|\S年合計")  # 逗號後面只能是更窄的範圍或期間，例如「瑞典籍除外」


def eu_only(applies_to: str | None) -> bool:
    """適用對象是不是明確只有歐盟／歐洲經濟區的人；有任何看不懂的字就回傳 False，維持原本的順序。"""
    who, *rest = (applies_to or "").split("，")
    return bool(_EU.search(who)) and not _EU_FILLER.sub("", who) and all(_NARROWER.fullmatch(part) for part in rest)


def headline(items: list[dict[str, Any]]) -> str | None:
    """列表上的大概金額：只看核對通過的；先找生活津貼，再依學費補助、旅費、其他的順序；
    同一種用途裡先挑每月的，再來是每年、總額、一次。同用途、同期間、同幣別、只是適用對象不同的，顯示範圍。
    一筆數字金額都沒有時，寫學費減免的百分比（issue #170）。
    只給歐盟的錢排在最後：別人也拿得到的（包括百分比）先顯示，都沒有才顯示歐盟的。
    items 是抽取結果裡的金額加上核對狀態（status）。"""
    supported = [item for item in own(items) if item.get("status") == "supported"]
    open_to_others = [item for item in supported if not eu_only(item.get("applies_to"))]
    return best_amount(open_to_others) or best_amount(supported)


def best_amount(supported: list[dict[str, Any]]) -> str | None:
    """這些核對通過的金額裡最有代表性的一個，寫成一句話；沒有就回傳 None。"""
    for kind in KIND_ORDER:
        same_kind = [item for item in supported if item["kind"] == kind and item.get("value") is not None]
        if not same_kind:
            continue
        first = min(same_kind, key=lambda item: PERIOD_ORDER.index(item["period"]))
        values = [
            item["value"] for item in same_kind
            if item["period"] == first["period"] and item["currency"] == first["currency"]
        ]
        low, high = min(values), max(values)
        number = money(low) if low == high else f"{money(low)}–{money(high)}"
        return f"{PERIOD_NAMES[first['period']]} {number} {first['currency']}".strip()
    return tuition_reduction(supported)


def tuition_reduction(items: list[dict[str, Any]]) -> str | None:
    """只有百分比的學費補助：「學費減免 50%」；不同對象的百分比不同時寫範圍。"""
    cuts = [item for item in items if item["kind"] == "tuition_coverage" and item.get("percent") is not None]
    if not cuts:
        return None
    # 整個學程都有的先寫；只有第一年才有的，前面加「第一年」，不讓人以為每年都減
    lasting = [item for item in cuts if item["period"] != "first_year"]
    percents = [item["percent"] for item in lasting or cuts]
    low, high = min(percents), max(percents)
    number = f"{low:g}" if low == high else f"{low:g}–{high:g}"
    return f"{'' if lasting else '第一年'}學費減免 {number}%"


KIND_NAMES = {"living_allowance": "生活津貼", "tuition_coverage": "學費補助", "travel": "旅費", "other": "其他"}


def describe(items: list[dict[str, Any]]) -> str | None:
    """scholarships.amount 的文字：每一筆都寫用途與適用對象，沒核對通過的標待確認；沒有金額回傳 None。"""
    parts = []
    for item in own(items):
        notes = [KIND_NAMES[item["kind"]]]
        if item.get("applies_to"):
            notes.append(item["applies_to"])
        if item.get("status") != "supported":
            notes.append("待確認")
        amount = f"{PERIOD_NAMES[item['period']]} {amount_text(item)}".strip()
        parts.append(f"{amount}（{'，'.join(notes)}）")
    return "；".join(parts) or None


def amount_text(item: dict[str, Any]) -> str:
    """一筆錢的數字部分：「1,400 EUR」「減免 50%」，兩個都有時「4,500 EUR（減免 50%）」。"""
    percent = f"減免 {item['percent']:g}%" if item.get("percent") is not None else None
    if item.get("value") is None:
        return percent or ""
    number = f"{money(item['value'])} {item['currency']}"
    return f"{number}（{percent}）" if percent else number


def with_amounts(
    extracted: dict[str, Any], found: list[dict[str, Any]], statuses: list[str], prompts: list[str], label: str
) -> dict[str, Any]:
    """只補金額後的抽取結果（ADR-074）：放進金額清單、核對狀態與由清單產生的文字，記下金額的來源（label），
    提示詞版本改成最新（這次改版只動了金額的規則）；其他欄位原樣保留。回傳新的 dict（JSONB 要整個重新指定）。"""
    items = [{**item, "status": status} for item, status in zip(found, statuses, strict=True)]
    return {
        **extracted,
        "amounts": found,
        "amount": describe(items),
        "amounts_from": label,
        "verification": {**extracted["verification"], "amounts": statuses},
        "meta": {**extracted["meta"], "prompts": prompts},
    }


# 補助程度六種分類（docs/rebrand-plan.md 段 B）
FundingLevel = Literal["full_living", "living", "tuition_full", "amount", "partial", "unknown"]


def funding_level(items: list[dict[str, Any]]) -> FundingLevel:
    """由金額清單判斷補助程度；由上往下回傳第一個符合的分類。
    只看核對通過、屬於這一筆、不是只給歐盟的金額；全都是歐盟限定時回傳 unknown。"""
    eligible = [
        item for item in own(items)
        if item.get("status") == "supported" and not eu_only(item.get("applies_to"))
    ]
    has_living = any(item["kind"] == "living_allowance" and item.get("value") is not None for item in eligible)
    tuition = [item for item in eligible if item["kind"] == "tuition_coverage"]
    # 明確全免：學費的每一筆都是 100%，不能有範圍、不能只有第一年、也不能另有其他學費金額
    clear_full_tuition = bool(tuition) and all(
        item.get("percent") == 100 and item.get("period") != "first_year" for item in tuition
    )
    if has_living:
        return "full_living" if clear_full_tuition else "living"
    if clear_full_tuition:
        return "tuition_full"
    shown = best_amount(eligible)
    if shown is None:
        return "unknown"
    if "%" in shown or "–" in shown:
        return "partial"
    return "amount"

