"""結構化金額的單元測試（第 9 天，ADR-070）：數字寫法、核對、列表的大概金額、文字說明。"""

import pytest

from app.features.scholarships import amounts, schemas


def test_numbers_in_reads_thousands_decimals_and_chinese_units() -> None:
    # 千分位用逗號或點都可以；最後一段只有 1–2 位數的是小數
    assert amounts.numbers_in("EUR 1,400 per month") == {1400}
    assert amounts.numbers_in("1.400 € pro Monat") == {1400}
    assert amounts.numbers_in("tuition fee 5,613.10 EUR") == {5613.10}
    assert amounts.numbers_in("Studiengebühr 5.613,10 EUR") == {5613.10}
    assert amounts.numbers_in("up to 2.5 times") == {2.5}
    # 全形數字（NFKC）
    assert amounts.numbers_in("每月１，４００歐元") == {1400}
    # 中文單位：教育部簡章的寫法
    assert amounts.numbers_in("一般生每人每年核發 1 萬 6 千美元") == {16000}
    assert amounts.numbers_in("每人每年核發 3 萬美元、特殊教育生 2萬美元") == {30000, 20000}
    assert amounts.numbers_in("1.6 萬美元") == {16000}
    assert amounts.numbers_in("5千元") == {5000}
    # 沒有數字
    assert amounts.numbers_in("全額補助") == set()


def test_amount_status_checks_the_quote_and_the_number() -> None:
    page = "Each scholar receives a monthly allowance of EUR 1,400. Travel costs: up to 3,000 € per year."

    def amount(value: float, evidence: str | None, currency: str = "EUR") -> "schemas.AmountDraft":
        return schemas.AmountDraft(
            value=value, currency=currency, period="month", kind="living_allowance", applies_to=None, evidence=evidence
        )

    # 引用在原文裡，而且引用裡真的有這個數字：通過
    assert amounts.amount_status(amount(1400, "a monthly allowance of EUR 1,400"), page) == "supported"
    # 沒附引用
    assert amounts.amount_status(amount(1400, None), page) == "no_evidence"
    # 幣別不是 ISO 4217 的三碼代碼
    assert amounts.amount_status(amount(1400, "a monthly allowance of EUR 1,400", currency="EURO"), page) == "invalid_currency"
    # 引用不在原文裡（AI 改寫過）
    assert amounts.amount_status(amount(1400, "EUR 1,400 every month"), page) == "quote_not_found"
    # 引用在原文裡，但數字不對（AI 把 1,400 寫成 1,500）
    assert amounts.amount_status(amount(1500, "a monthly allowance of EUR 1,400"), page) == "number_not_in_quote"


def test_headline_prefers_living_allowance_and_shows_a_range() -> None:
    # 列表上的大概金額：抽取結果裡的金額，加上核對狀態（status）
    def amount(value: float, kind: str = "living_allowance", period: str = "month", currency: str = "EUR",
               status: str = "supported", applies_to: str | None = None) -> dict[str, object]:
        return {"value": value, "currency": currency, "period": period, "kind": kind,
                "applies_to": applies_to, "evidence": "（引用）", "status": status}

    # 有生活津貼就先顯示它（ReSound：每月 1,400 EUR），旅費排在後面
    assert amounts.headline([amount(3000, kind="travel", period="once"), amount(1400)]) == "每月 1,400 EUR"
    # 同用途、同期間、同幣別，只是適用對象不同：顯示範圍（教育部）
    moe = [
        amount(16000, period="year", currency="USD", applies_to="一般生"),
        amount(30000, period="year", currency="USD", applies_to="勵學優秀生"),
        amount(20000, period="year", currency="USD", applies_to="特殊教育生"),
    ]
    assert amounts.headline(moe) == "每年 16,000–30,000 USD"
    # 沒有生活津貼：依學費補助、旅費、其他的順序找；期間沒寫就不加「每月」這類字
    assert amounts.headline([amount(5000, kind="tuition_coverage", period="unclear")]) == "5,000 EUR"
    # 有小數就寫到小數第二位
    assert amounts.headline([amount(1350.5)]) == "每月 1,350.50 EUR"
    # 沒有核對通過的金額：不顯示
    assert amounts.headline([amount(1400, status="quote_not_found")]) is None
    assert amounts.headline([]) is None


def test_describe_lists_every_amount_with_its_use() -> None:
    # scholarships.amount 的文字（搜尋索引、問答、變更紀錄用）：每一筆都寫，沒核對過的標待確認
    items: list[dict[str, object]] = [
        {"value": 1400, "currency": "EUR", "period": "month", "kind": "living_allowance",
         "applies_to": None, "evidence": "（引用）", "status": "supported"},
        {"value": 3000, "currency": "EUR", "period": "once", "kind": "travel",
         "applies_to": "非歐盟學生", "evidence": "（引用）", "status": "quote_not_found"},
    ]
    assert amounts.describe(items) == "每月 1,400 EUR（生活津貼）；一次 3,000 EUR（旅費，非歐盟學生，待確認）"
    # 沒有金額：沒有文字
    assert amounts.describe([]) is None


def test_numbers_in_reads_spaces_as_thousands_separators() -> None:
    # 第 9 天實抽 EDISS 發現：歐洲常用空格當千分位（一般空格、不換行空格、窄的不換行空格）
    assert amounts.numbers_in("Contribution to participation costs 9 000€/year") == {9000}
    assert amounts.numbers_in("1 400 €/month") == {1400}
    assert amounts.numbers_in("2 300 000 EUR") == {2300000}
    # 兩個年份之間的空格不是千分位（後面不是剛好三位數）
    assert amounts.numbers_in("2026 2027") == {2026, 2027}


def test_headline_prefers_the_monthly_amount_of_a_kind() -> None:
    # 第 9 天實抽 M3EP：原文同時寫總額與每月金額（33,600 € = 1400 € × 24 個月），列表要顯示每月的
    def amount(value: float, period: str) -> dict[str, object]:
        return {"value": value, "currency": "EUR", "period": period, "kind": "living_allowance",
                "applies_to": None, "evidence": "（引用）", "status": "supported"}

    # 期間的順序：每月、每年、總額、一次、沒寫
    assert amounts.headline([amount(500, "once"), amount(16800, "year")]) == "每年 16,800 EUR"
    assert amounts.headline([amount(33600, "total"), amount(1400, "month")]) == "每月 1,400 EUR"
    # 只有總額：寫「總額」
    assert amounts.headline([amount(33600, "total")]) == "總額 33,600 EUR"


def test_backfill_keeps_other_fields_and_marks_the_prompts_current() -> None:
    # ADR-074：既有資料只補金額，其他欄位不動
    old: dict[str, object] = {
        "name": "ReSound",
        "nationality_scope": "all",
        "amount": "EUR 1,400 per month",
        "verification": {"nationality": "supported", "deadlines": ["supported"]},
        "meta": {"snapshots": ["abc"], "prompts": ["extract-10", "outline-8", "section-10", "verify-5"], "model": "m"},
    }
    found = [{"value": 1400, "currency": "EUR", "period": "month", "kind": "living_allowance",
              "applies_to": None, "evidence": "1,400 EUR per month"}]
    current = ["extract-12", "outline-8", "section-12", "verify-5"]
    new = amounts.with_amounts(old, found, ["supported"], current, "amounts-1")
    # 補上金額清單、核對狀態、由清單產生的文字，並記下金額來自補抽
    assert new["amounts"] == found
    assert new["verification"] == {"nationality": "supported", "deadlines": ["supported"], "amounts": ["supported"]}
    assert new["amount"] == "每月 1,400 EUR（生活津貼）"
    assert new["amounts_from"] == "amounts-1"
    # 提示詞版本改成最新（之後原文沒變就不會整份重抽）；快照與模型不變
    assert new["meta"] == {"snapshots": ["abc"], "prompts": current, "model": "m"}
    # 其他欄位原樣保留，也沒有改到傳進來的 dict（JSONB 要整個重新指定）
    assert new["name"] == "ReSound" and new["nationality_scope"] == "all"
    assert old["amount"] == "EUR 1,400 per month" and "amounts" not in old


def test_a_per_semester_quote_stored_as_yearly_is_flagged() -> None:
    # 總檢查的例子：原文寫每學期 1,800 €，卻存成每年；不知道一年幾學期，所以只標待確認、不換算
    page = "Coverage of tuition fees of 1.800 € per semester; Insurance package."
    evidence = "Coverage of tuition fees of 1.800 € per semester"

    def amount(period: str) -> schemas.AmountDraft:
        return schemas.AmountDraft(value=1800, currency="EUR", period=period, kind="tuition_coverage",
                                   applies_to=None, evidence=evidence)

    assert amounts.amount_status(amount("year"), page) == "period_mismatch"
    assert amounts.amount_status(amount("unclear"), page) == "supported"
    assert amounts.amount_status(amount("year"), "每學期 1,800 歐元") == "quote_not_found"  # 其他關照舊先檢查


def test_money_from_other_awards_on_the_page_is_left_out() -> None:
    # ADR-105：同一頁介紹的其他補助（for_this=false）照樣存著，但不寫進金額文字、不當列表上的金額
    own = {"value": 1400, "currency": "EUR", "period": "month", "kind": "living_allowance",
           "applies_to": None, "evidence": "（引用）", "status": "supported"}
    other = {**own, "value": 300, "for_this": False}
    assert amounts.describe([other, own]) == "每月 1,400 EUR（生活津貼）"
    assert amounts.headline([other, own]) == "每月 1,400 EUR"
    assert amounts.describe([other]) is None


def test_a_difference_between_two_numbers_in_the_quote_is_supported() -> None:
    # C2 A（ADR-107）：原文同時寫原價與實付時，可以存兩者的差額（減了多少）
    quote = "The tuition fee of 18,000 EUR is reduced to 9,000 EUR"
    source = f"Scholarships. {quote}. Apply now."

    def amount(value: float) -> schemas.AmountDraft:
        return schemas.AmountDraft.model_validate({"value": value, "currency": "EUR", "period": "year",
                                                   "kind": "tuition_coverage", "applies_to": None, "evidence": quote})

    assert amounts.amount_status(amount(9000), source) == "supported"
    assert amounts.amount_status(amount(18000 - 9000 + 1), source) == "number_not_in_quote"
    # 9,001 不是引用裡的數字，也不是兩個數字的差；4,500 原文沒寫，但等於 18,000 − 13,500
    reduced = "The tuition fee of 18,000 EUR is reduced to 13,500 EUR"
    assert amounts.amount_status(amount(4500).model_copy(update={"evidence": reduced}), f"x {reduced} y") == "supported"


def test_a_percent_is_checked_against_the_quote_and_described_as_a_reduction() -> None:
    # C1 B（ADR-107）：學費減 50% 存成 percent=50、value 空白；核對引用裡有這個百分比
    quote = "Selected students receive a tuition fee reduction of 50%"

    def amount(percent: float) -> schemas.AmountDraft:
        return schemas.AmountDraft.model_validate({"value": None, "percent": percent, "currency": "EUR",
                                                   "period": "year", "kind": "tuition_coverage", "applies_to": None,
                                                   "evidence": quote})

    assert amounts.amount_status(amount(50), f"x {quote} y") == "supported"
    assert amounts.amount_status(amount(40), f"x {quote} y") == "number_not_in_quote"
    item = {**amount(50).model_dump(), "status": "supported"}
    assert amounts.describe([item]) == "每年 減免 50%（學費補助）"
    # 只有百分比時寫減免多少（issue #170）；有數字金額時照舊先寫數字
    assert amounts.headline([item]) == "學費減免 50%"
    money_item = {"value": 1400, "percent": None, "currency": "EUR", "period": "month", "kind": "living_allowance",
                  "applies_to": None, "status": "supported"}
    assert amounts.headline([item, money_item]) == "每月 1,400 EUR"


def saved(value: float | None = None, percent: float | None = None, kind: str = "tuition_coverage",
          period: str = "total", applies_to: str | None = None) -> dict[str, object]:
    """一筆存好、核對通過的金額。"""
    return {"value": value, "percent": percent, "currency": "SEK", "period": period, "kind": kind,
            "applies_to": applies_to, "evidence": "（引用）", "status": "supported"}


def test_headline_shows_the_tuition_reduction_when_only_a_percent_is_known() -> None:
    # issue #170 第 1 條：官網只寫百分比時，主要金額不能顯示成「原文沒寫」
    assert amounts.headline([saved(percent=50)]) == "學費減免 50%"
    # 不同對象的百分比不同：寫範圍；只有第一年才有的要寫出來
    assert amounts.headline([saved(percent=100), saved(percent=25)]) == "學費減免 25–100%"
    assert amounts.headline([saved(percent=15, period="first_year")]) == "第一年學費減免 15%"
    # 不是學費的百分比（例如旅費）不能寫成學費減免
    assert amounts.headline([saved(percent=50, kind="travel")]) is None


def test_headline_prefers_money_that_people_outside_the_eu_can_get() -> None:
    # issue #170 第 2 條（#6225）：每月 13,000 只給歐盟學生，非歐盟學生拿到的是免學費
    eu_cash = saved(13000, kind="living_allowance", period="month",
                    applies_to="只給歐盟、歐洲經濟區、瑞士的學生，瑞典籍除外")
    waiver = saved(percent=100, applies_to="歐盟、歐洲經濟區、瑞士以外的學生（含台灣）")
    assert amounts.headline([waiver, eu_cash]) == "學費減免 100%"
    # 同一種用途：範圍裡不混進只給歐盟的錢
    assert amounts.headline([saved(9000, applies_to="EU/EEA citizens"), saved(4000, applies_to="non-EU students")]) == "總額 4,000 SEK"
    # 只有給歐盟的錢：照樣顯示
    assert amounts.headline([eu_cash]) == "每月 13,000 SEK"


@pytest.mark.parametrize("applies_to", [
    None,
    "Gold：持台灣、日本、南韓、歐盟、美國等國護照",
    "EU scholarship holders",  # 可能是「拿歐盟獎學金的人」
    "Students who follow a first Master year in an EU university",
    "European and Non-European nationals",
    "EU 以外的學生",
])
def test_headline_order_stays_when_it_is_unclear_who_the_money_is_for(applies_to: str | None) -> None:
    # 看不出來是不是只給歐盟的，維持原本的順序：生活津貼排在學費前面
    living = saved(1400, kind="living_allowance", period="month", applies_to=applies_to)
    assert amounts.headline([living, saved(percent=100)]) == "每月 1,400 SEK"


def full_waiver_status(quote: str, percent: float = 100, value: float | None = None) -> str:
    """學費補助的一筆金額，引用就在原文裡；回傳核對結果。"""
    item = schemas.AmountDraft(value=value, percent=percent, currency="EUR", period="total",
                               kind="tuition_coverage", applies_to=None, evidence=quote)
    return amounts.amount_status(item, f"Scholarships. {quote} Apply now.")


@pytest.mark.parametrize("quote", [
    "Erasmus Mundus scholarship holders are fully exempt from tuition fees.",
    "For these students, the tuition fee is waived.",
    "Scholarship holders will not be charged tuition fees",
    "Students with scholarship do not pay fees.",
    "It pays your tuition and participation costs in full",
    "Full tuition fee reduction and £12,000 towards living costs",
    # 寫明由獎學金支付（id 25、51、1117、3554）
    "In the case of students awarded with an Erasmus Mundus scholarship, particiation fees are covered by the scholarship.",
    "The EMJM Scholarship (average 17 per year) for the entire course covers the tuition fees, plus:",
    "The scholarship covers: stu\u00addent par\u00adtic\u00adi\u00adpa\u00adtion costs (tuition fees, full health insurance),",
    "Covers full postgraduate tuition fees, return flights and a monthly living allowance.",
    # 不確定的是能不能拿到獎學金，不是免多少（id 138）；33,600 是另外給的錢（id 135）
    "you may be offered a scholarship equivalent to a fee waiver.",
    "Full scholarship 33 600 € + Fee waiving",
    # 「up to」說的是每月生活費，不是學費（id 166）
    "an EMJM Scholarship has a value of up to €1,400 per month and the tuition fee is waived.",
])
def test_a_full_waiver_in_words_supports_100_percent(quote: str) -> None:
    # issue #150：官網寫免學費，沒有寫數字 100
    assert full_waiver_status(quote) == "supported"


@pytest.mark.parametrize("quote", [
    "Tuition fee can be waived down to 1500 €",
    "a 50% tuition fee waiver",
    "covers part of the tuition fee",
    "partial tuition waiver",
    "Tuition fee reduction of £2,000",
    "Full or half tuition fee waivers are available",
    "The scholarship does not cover full tuition fees",
    "There is no tuition fee waiver",
    "Students must pay the full tuition fee",
    "The application fee is waived",
    "Students do not pay tuition fees in full",
    "No tuition fees are covered by this scholarship",
    "Tuition fee waiver for one semester",
    "The grant helps to cover tuition fees",
    "The scholarship covers the tuition fees of the first year",
    "Tuition fees are covered by the student",
    # 只寫費用名稱、沒寫由誰付（id 1117，字中間有隱形連字號）
    "stu\u00addent par\u00adtic\u00adi\u00adpa\u00adtion costs (tuition fees, full health insur\u00adance)",
])
def test_a_partial_or_unclear_waiver_does_not_support_100_percent(quote: str) -> None:
    assert full_waiver_status(quote) == "number_not_in_quote"


def test_a_full_waiver_in_words_only_counts_for_100_percent_without_an_amount() -> None:
    quote = "Full tuition fee waiver"
    assert full_waiver_status(quote, percent=50) == "number_not_in_quote"
    assert full_waiver_status(quote, value=9000) == "number_not_in_quote"


def test_funding_level_classifies_normal_cases() -> None:
    # docs/rebrand-plan.md 段 B：補助程度六種正常分類
    living = saved(1400, kind="living_allowance", period="month")
    full_tuition = saved(percent=100, kind="tuition_coverage", period="total")
    half_tuition = saved(percent=50, kind="tuition_coverage", period="total")

    assert amounts.funding_level([living, full_tuition]) == "full_living"
    assert amounts.funding_level([living]) == "living"
    assert amounts.funding_level([full_tuition]) == "tuition_full"
    assert amounts.funding_level([saved(500, kind="tuition_coverage", period="first_year")]) == "amount"
    assert amounts.funding_level([half_tuition]) == "partial"
    assert amounts.funding_level([
        saved(2000, kind="tuition_coverage", period="year"),
        saved(5000, kind="tuition_coverage", period="year"),
    ]) == "partial"
    assert amounts.funding_level([]) == "unknown"
    assert amounts.funding_level([saved(percent=50, kind="travel")]) == "unknown"


def test_funding_level_tuition_full_boundaries() -> None:
    # 邊界一：學費 100% 但只有第一年、是範圍、或另有學費金額，都不算明確全免
    living = saved(1400, kind="living_allowance", period="month")
    full_tuition = saved(percent=100, kind="tuition_coverage", period="total")
    first_year_full = saved(percent=100, kind="tuition_coverage", period="first_year")
    half_tuition = saved(percent=50, kind="tuition_coverage", period="total")
    first_year_half = saved(percent=50, kind="tuition_coverage", period="first_year")
    tuition_cash = saved(5000, kind="tuition_coverage", period="year")

    # 只有第一年 100%
    assert amounts.funding_level([first_year_full]) == "partial"
    assert amounts.funding_level([living, first_year_full]) == "living"
    # 有範圍（50% 與 100%）
    assert amounts.funding_level([half_tuition, full_tuition]) == "partial"
    assert amounts.funding_level([living, half_tuition, full_tuition]) == "living"
    # 另有學費金額
    assert amounts.funding_level([full_tuition, tuition_cash]) == "amount"
    assert amounts.funding_level([living, full_tuition, tuition_cash]) == "living"
    # #13586 案例：100% total＋50% first_year
    assert amounts.funding_level([full_tuition, first_year_half]) == "partial"


def test_funding_level_ignores_eu_only_unsupported_and_foreign_amounts() -> None:
    # 邊界二：只給歐盟、沒核對通過、不屬於這一筆的金額都不算
    living = saved(1400, kind="living_allowance", period="month")
    eu_living = saved(1400, kind="living_allowance", period="month", applies_to="EU/EEA citizens")
    eu_tuition = saved(percent=100, kind="tuition_coverage", period="total", applies_to="只給歐盟學生")
    unverified_living = {**living, "status": "quote_not_found"}
    no_status_tuition = {**saved(percent=100, kind="tuition_coverage", period="total"), "status": None}
    foreign_living = {**living, "for_this": False}
    foreign_tuition = {**saved(percent=100, kind="tuition_coverage", period="total"), "for_this": False}

    assert amounts.funding_level([eu_living, eu_tuition]) == "unknown"
    assert amounts.funding_level([living, eu_tuition]) == "living"
    assert amounts.funding_level([unverified_living, no_status_tuition]) == "unknown"
    assert amounts.funding_level([foreign_living, foreign_tuition]) == "unknown"

