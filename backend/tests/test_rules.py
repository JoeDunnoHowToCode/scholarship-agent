"""抽取結果程式檢查的單元測試（ADR-045）。"""

from app.features.scholarships import rules
from app.features.scholarships.schemas import AmountDraft


def test_deadline_year_must_be_in_the_quote() -> None:
    # 原文只寫「1st of March」，模型自己補的年份不算（學程 82 的真實例子）
    assert rules.deadline_year_in_quote(2027, "Deadline: 15 January 2027 (CET)")
    assert not rules.deadline_year_in_quote(2025, "1st of March: All nationals applying")
    assert not rules.deadline_year_in_quote(2027, None)
    # 民國年：2026 年是民國 115 年
    assert rules.deadline_year_in_quote(2026, "115 年 2 月 13 日(五)中午 12:00 截止")


def test_degree_keywords_must_appear_in_the_quotes() -> None:
    # 教育部的例子：原文是「得攻讀碩士或博士學位」，模型卻每次都加上 bachelor
    quotes = ["一般生一律以攻讀博士學位為限", "得攻讀碩士或博士學位"]
    assert rules.degree_supported("master", quotes)
    assert rules.degree_supported("phd", quotes)
    assert not rules.degree_supported("bachelor", quotes)
    assert rules.degree_supported("master", [None, "study for a one-year Master's degree"])
    assert rules.degree_supported("phd", ["PhD positions"])
    assert not rules.degree_supported("master", [None])


def test_soft_hyphens_do_not_hide_the_degree() -> None:
    # 官網用隱形連字號（U+00AD）斷字：「Mas\xadter」看起來是 Master，程式要認得（issue #120）
    quote = "The Euro\xadpean Mas\xadter in Sus\xadtain\xadable Sys\xadtems Engi\xadneer\xading (EMSSE)"
    assert rules.degree_supported("master", [quote])


def test_other_ways_of_writing_master_count() -> None:
    # 真實的證據句：碩士學程常用的其他寫法（issue #120）
    assert rules.degree_supported("master", ["LL.M. in Law & Economics"])
    assert rules.degree_supported("master", ["Candidates for the NucPhys EMJMD must hold: a university qualification"])
    assert rules.degree_supported("master", ["MULTICOM graduates obtain an Erasmus Mundus joint degree, co-funded by the European Union"])
    assert rules.degree_supported("master", ["You must commence your studies of a postgraduate taught degree in September 2027."])
    assert rules.degree_supported("master", ["Level\nPostgraduate (taught)"])
    # 講學士班獎學金的句子不能算碩士
    assert not rules.degree_supported("master", ["Bachelor programmes: €2,000 scholarship"])


def test_bachelor_entry_requirement_counts_as_master_only() -> None:
    # 「要先有學士才能申請」是碩士班的入學條件（EDISS 的真實證據句，issue #120）
    ediss = ("A Bachelor’s or equivalent undergraduate degree (at least 180 ECTS) from an accredited university, "
             "in computer science, software engineering or equivalent subject.")
    assert rules.degree_supported("master", [ediss])
    assert rules.degree_supported("master", ["Applicants must hold a Bachelor of Science, preferably in physics."])
    assert rules.degree_supported("master", ["A minimum three- or four-years bachelor’s degree from an accredited university"])
    first_cycle = "The Programme is open to holders of a first cycle higher education degree in the field of biosciences."
    assert rules.degree_supported("master", [first_cycle])
    # 入學條件句不能當成博士或學士的證據
    assert not rules.degree_supported("phd", [ediss])
    assert not rules.degree_supported("bachelor", [first_cycle])


def test_postgraduate_research_is_phd_and_postgraduate_alone_is_master() -> None:
    # 真實證據句（5670、5683，issue #120 選 B）：Postgraduate research 是博士，單獨的 Postgraduate 算碩士
    colfuturo = "Qualification level\nPostgraduate research and Postgraduate taught"
    assert rules.degree_supported("phd", [colfuturo])
    assert rules.degree_supported("master", ["Study level Undergraduate and Postgraduate"])
    assert rules.degree_supported("phd", ["PGR students can apply"])
    # 反例：只寫 Postgraduate research 不能算碩士
    assert not rules.degree_supported("master", ["Qualification level: Postgraduate research"])


def test_category_name_must_be_short_and_in_the_source() -> None:
    source = "(1)北歐國家(丹麥、瑞典、挪威、芬蘭、冰島)：10 名。\n甲、 印尼、菲律賓、泰國、馬來西亞、汶萊、越南、緬甸、柬埔寨、寮國：15 名。"
    assert rules.category_name_issue("北歐國家", source) is None
    # 把整串國名當成類別名稱：雖然在原文裡，但太長
    assert rules.category_name_issue("印尼、菲律賓、泰國、馬來西亞、汶萊、越南、緬甸、柬埔寨、寮國", source) == "name_too_long"
    assert rules.category_name_issue("新南向國家甲", source) == "name_not_in_source"


def test_quota_and_country_names_must_be_in_source() -> None:
    source = "一般學群名額計 155 名。北歐國家(Denmark, Sweden)：10 名。每月 EUR 1,400"
    assert rules.number_in_source(155, source)
    assert rules.number_in_source(1400, source)
    assert not rules.number_in_source(15, source)  # 155 裡面的 15 不算
    assert rules.name_in_source("Sweden", source)
    assert not rules.name_in_source("Norway", source)


def test_quota_sum_must_match_the_total() -> None:
    # 教育部：一般生 190＋特殊生 35＝225；有類別沒寫名額時不能比，不算錯
    assert not rules.quota_sum_mismatch(225, [155, 10, 15, 10, 10, 10, 10, 5])
    assert rules.quota_sum_mismatch(225, [155, 10, 15, 10, 10, 10, 5])  # 漏了新南向乙的 10 名
    assert not rules.quota_sum_mismatch(225, [155, None, 10])
    assert not rules.quota_sum_mismatch(None, [155, 10])


def test_english_category_names_are_measured_in_words() -> None:
    # 英文一個字就好幾個字母，20 個字元的上限只適用中文；英文改看字數（最多 8 個字）
    source = "Chevening Scholarship. Internal consortium scholarship for partner country students."
    assert rules.category_name_issue("Chevening Scholarship", source) is None
    assert rules.category_name_issue("Internal consortium scholarship", source) is None
    long_name = "Internal consortium scholarship for partner country students"  # 剛好 8 個字
    assert rules.category_name_issue(long_name, source) is None
    assert rules.category_name_issue(long_name + " and others", source + " and others") == "name_too_long"


def test_erasmus_country_groups_are_read_from_the_label() -> None:
    # Erasmus+ 的固定用語：Programme countries＝歐盟 27 國加 6 個關聯國；Partner countries＝這 33 國以外
    # 學程 20 的原文：「Programme Countries: All EU members states + Republic of North Macedonia + Iceland + …」
    assert rules.erasmus_group("Programme Countries") == "programme"
    assert rules.erasmus_group("EU Member States and Third Countries associated to the Erasmus+ Programme") == "programme"
    assert rules.erasmus_group("Partner countries") == "partner"
    assert rules.erasmus_group("Third Countries not associated to the Programme") == "partner"
    # 兩種都寫，就是適用所有人；沒寫就判斷不了
    assert rules.erasmus_group("Partner and programme country students") is None
    assert rules.erasmus_group("Scholarship applicants") is None
    assert len(rules.ERASMUS_PROGRAMME_COUNTRIES) == 33


def test_window_nationality_uses_the_fixed_erasmus_lists() -> None:
    # 學程 65：原文「Partner countries: All other countries」，AI 自己列了 159 國卻漏掉台灣；
    # 標明 Partner／Programme countries 的申請期一律用程式的 33 國清單，不用 AI 列的
    programme = list(rules.ERASMUS_PROGRAMME_COUNTRIES)
    assert rules.window_nationality("listed", ["US", "JP", "KR"], "partner countries") == ("excluded", programme)
    assert rules.window_nationality("listed", ["FR", "DE"], "programme countries") == ("listed", programme)
    assert rules.window_nationality("all", [], "Partner Countries") == ("excluded", programme)
    # 沒提到這兩群：照 AI 抽的
    assert rules.window_nationality("listed", ["TW"], "Scholarship applicants") == ("listed", ["TW"])


def amount(value: float, period: str, kind: str = "living_allowance", applies_to: str | None = None) -> AmountDraft:
    return AmountDraft.model_validate({
        "value": value, "currency": "EUR", "period": period, "kind": kind, "applies_to": applies_to,
        "evidence": "x",
    })


def test_a_total_that_repeats_the_monthly_amount_is_dropped() -> None:
    # 總檢查的例子：每月 1,400、總額 33,600（1,400×24）是同一筆錢
    monthly, total = amount(1400, "month"), amount(33600, "total")
    assert rules.redundant_totals([monthly, total]) == [monthly]
    # 每年 6,750、總額 13,500（兩年）也是
    yearly = amount(6750, "year", "tuition_coverage")
    assert rules.redundant_totals([yearly, amount(13500, "total", "tuition_coverage")]) == [yearly]
    # 用途不同、或除不盡，就不是同一筆錢
    travel_total = amount(33600, "total", "travel")
    assert rules.redundant_totals([monthly, travel_total]) == [monthly, travel_total]
    odd_total = amount(30000, "total")
    assert rules.redundant_totals([monthly, odd_total]) == [monthly, odd_total]
    # 適用對象不同（兩群人各拿各的）也不拿掉
    other_group = amount(33600, "total", applies_to="Partner country students")
    assert rules.redundant_totals([amount(1400, "month", applies_to="Programme country students"), other_group])[1:] == [
        other_group
    ]


def test_degree_other_is_left_to_the_ai_check() -> None:
    # F1 B（ADR-107）：學位 other（進階研究所文憑、短期課程）沒有固定的關鍵字，程式不擋，交給核對的 AI；
    # 評估時 #3、#5902、#5906 因為這裡沒有 other 而 KeyError
    assert rules.degree_supported("other", ["Advanced Postgraduate Diploma in Music Performance"]) is True


def test_a_deadline_sentence_with_a_date_is_found_when_no_date_was_extracted() -> None:
    # 總檢查 C1 第 6 種：Edge Hill 原文寫「Applications close at 11:59 pm (BST) on Thursday 30 April 2026」，
    # AI 一個日期都沒抽；meta4.0「Application Period: November 15 – February 15」也是。程式找出這種漏抽（ADR-119）
    from app.features.scholarships.schemas import WindowDraft

    page = "Eligibility. Applications close at 11:59 pm (BST) on Thursday 30 April 2026. Funding is limited."
    found = rules.missed_deadline(page, [])
    assert found is not None and "30 April 2026" in found
    assert rules.missed_deadline("How to apply Apply on time Application Period: November 15 – February 15", []) is not None
    # 沒有截止字樣的日期不算（例如「last update = 10/30/2025」）
    assert rules.missed_deadline("Scholarships. [last update = 10/30/2025] Participation costs", []) is None
    # 已經抽到獎學金或入學的日期就不檢查
    dated = WindowDraft.model_validate({
        "label": None, "intake": None, "opens_year": None, "opens_month": None, "opens_day": None,
        "closes_year": 2026, "closes_month": 4, "closes_day": 30, "closes_time": None, "timezone": None,
        "nationality_scope": "all", "nationalities": [], "funding": "any", "evidence": None, "kind": "admission_only",
    })
    assert rules.missed_deadline(page, [dated]) is None
