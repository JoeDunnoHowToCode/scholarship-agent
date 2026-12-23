"""驗證者裡純程式檢查的單元測試（ADR-045、046）。"""

from typing import Any

from app.features.scholarships import verify
from app.features.scholarships.schemas import (
    CategoryDraft,
    ScholarshipDraft,
    WindowDraft,
)

SOURCE = "一般生一律以攻讀博士學位為限。(1)北歐國家：10 名。新南向國家者，得攻讀碩士或博士學位：15 名。"


def category(name: str, degrees: list[str], degrees_evidence: str | None) -> CategoryDraft:
    return CategoryDraft(
        name=name, quota=None, degrees=degrees, countries=[], amount=None,  # type: ignore[arg-type]
        eligibility=None, quota_evidence=None, degrees_evidence=degrees_evidence,
        degree_conditions=None,
    )


def draft(categories: list[CategoryDraft], degrees_evidence: str | None) -> ScholarshipDraft:
    empty: dict[str, Any] = {
        "provider": None, "countries": [], "degrees": ["master", "phd"], "fields": [],
        "coverage": None, "amounts": [], "nationality_scope": "unclear", "nationalities": [],
        "nationality_evidence": None, "nationality_conditions": None,
        "language_requirements": None, "other_eligibility": None, "requires_admission": None,
    "total_quota": None, "windows": [],
        "requirements": [],
    }
    return ScholarshipDraft(
        name="GSSA", categories=categories, degrees_evidence=degrees_evidence, **empty
    )


def test_each_category_needs_its_own_degree_quote() -> None:
    # 教育部北歐的真實情況：學位填了碩士，但北歐自己的學位引用只寫博士；
    # 整份簡章另一句「得攻讀碩士或博士學位」是講新南向的，不能拿來替北歐背書（ADR-046）
    nordic = category("北歐國家", ["master", "phd"], "一般生一律以攻讀博士學位為限")
    south = category("新南向國家", ["master", "phd"], "新南向國家者，得攻讀碩士或博士學位")
    issues = verify.category_issues(draft([nordic, south], "得攻讀碩士或博士學位"), SOURCE)
    assert issues.get("北歐國家") == ["degree_not_in_quote:master"]
    assert "新南向國家" not in issues


def test_single_category_may_use_the_program_degree_quote() -> None:
    # 只有一個類別時，類別就是整個獎學金，可以用整個獎學金的學位引用
    only = category("GSSA", ["master", "phd"], None)
    assert verify.category_issues(draft([only], "得攻讀碩士或博士學位"), SOURCE + "GSSA") == {}


class NoCallLLM:
    """這個測試不該呼叫 AI：所有窗口都在程式檢查那一關就決定了。"""

    def extract(self, prompt: str, schema: type[Any]) -> Any:
        raise AssertionError("不應該呼叫 AI")


def test_each_window_year_and_quote_are_checked_on_their_own() -> None:
    # ADR-047：每個截止日各自核對。學程 82 的真實例子：原文只寫「1st of March」，
    # 模型卻補了年份 → 年份不在引用裡；引用在原文找不到 → 引用不存在；只有月份 → 日期不完整
    windows = [
        WindowDraft(label=None, intake=None, opens_year=None, opens_month=None, opens_day=None,
                    closes_year=2025, closes_month=3, closes_day=1, closes_time=None, timezone=None,
                    nationality_scope="all", nationalities=[], funding="any",
                    evidence="1st of March: All nationals applying"),
        WindowDraft(label=None, intake=None, opens_year=None, opens_month=None, opens_day=None,
                    closes_year=2027, closes_month=2, closes_day=28, closes_time=None, timezone=None,
                    nationality_scope="all", nationalities=[], funding="any",
                    evidence="Deadline: 28 February 2027"),
        WindowDraft(label=None, intake=None, opens_year=None, opens_month=None, opens_day=None,
                    closes_year=None, closes_month=2, closes_day=None, closes_time=None, timezone=None,
                    nationality_scope="all", nationalities=[], funding="any",
                    evidence="Mid-February: Scholarship application deadline"),
    ]
    source = "1st of March: All nationals applying. Mid-February: Scholarship application deadline"
    scholarship = draft([], None).model_copy(update={"degrees": [], "windows": windows})
    result = verify.verify(NoCallLLM(), scholarship, source, [])
    assert result["deadlines"] == ["year_not_in_quote", "quote_not_found", "incomplete"]


def test_a_window_that_closes_before_it_opens_is_flagged() -> None:
    # 總檢查的例子：開放 2026 年 10 月、截止卻是 2007 年 1 月；不用問 AI 就知道不對
    window = WindowDraft(label=None, intake=None, opens_year=2026, opens_month=10, opens_day=1,
                         closes_year=2007, closes_month=1, closes_day=15, closes_time=None, timezone=None,
                         nationality_scope="all", nationalities=[], funding="any",
                         evidence="Applications open 1 October 2026 and close 15 January 2007")
    source = "Applications open 1 October 2026 and close 15 January 2007."
    scholarship = draft([], None).model_copy(update={"degrees": [], "windows": [window]})
    assert verify.verify(NoCallLLM(), scholarship, source, [])["deadlines"] == ["closes_before_opens"]


def test_eu_countries_excluded_as_a_group_are_not_flagged_one_by_one() -> None:
    # 原文寫「只限非歐盟／EEA 學生」，AI 照提示詞列出被排除的歐盟各國：原文本來就不會寫出每個國名，不算問題
    scholarship = draft([], None).model_copy(update={
        "nationality_scope": "excluded", "nationalities": ["AT", "FR", "NO", "CH", "JP"],
        "nationality_evidence": "The scholarship is only for non-EU/EEA students.",
    })
    source = "The scholarship is only for non-EU/EEA students."
    assert verify.other_issues(scholarship, source) == ["nationality_not_in_source:JP"]  # 日本不在歐盟，照樣要在原文找得到


def test_the_nationality_claim_names_the_country_groups() -> None:
    # ADR-109：AI 填群組代號時國家清單是空的；核對的 AI 要看到群組，才能判斷引用支不支持
    groups_draft = draft([], None).model_copy(update={
        "nationality_scope": "listed", "nationalities": ["CH"], "nationality_groups": ["EU"],
        "nationality_evidence": "EU and Swiss citizens",
    })
    assert verify.claims(groups_draft)["nationality"] == ("listed CH, EU", "EU and Swiss citizens")


def test_the_deadline_claim_names_the_country_groups_too() -> None:
    # issue #149：id 93 的截止日只給歐盟學生，AI 填的是群組代號；以前送去核對的值只有「listed」，看不出是誰
    window = WindowDraft(label=None, intake=None, opens_year=None, opens_month=None, opens_day=None,
                         closes_year=2027, closes_month=5, closes_day=31, closes_time=None, timezone=None,
                         nationality_scope="listed", nationalities=["CH"], nationality_groups=["EU"], funding="any",
                         evidence="Deadline is May 31, 2027 for al EU students")
    assert verify.window_value(window) == "2027-05-31（適用國籍：listed CH, EU；申請類型：any）"


def test_not_scholarship_is_judged_by_the_ai_check_too() -> None:
    # A2 C（ADR-107）：11-16 重抽時，引用在原文裡卻判錯的有好幾個（只說這一屆沒有、講的是學費）；
    # 「不是獎學金」也交給核對的 AI：引用要撐得起「完全不提供任何獎學金，不是只有這一屆沒有」
    from app.features.scholarships.verify import ClaimVerdict, Verdicts

    quote = "This edition will be self-funded only"

    class Judge:
        def extract(self, prompt: str, schema: type[Any]) -> Any:
            claims = [line[2:].split("：")[0] for line in prompt.splitlines() if line.startswith("- ")]
            return Verdicts(verdicts=[ClaimVerdict(claim=c, supported=c != "not_scholarship", reason="")
                                      for c in claims])

    flagged = draft([], None).model_copy(update={"not_scholarship": True, "not_scholarship_evidence": quote})
    status = verify.verify(Judge(), flagged, f"Intro. {quote}. More.", [])  # type: ignore[arg-type]
    assert status["not_scholarship"] == "not_supported"
    assert "not_scholarship" not in verify.verify(Judge(), draft([], None), quote, [])  # type: ignore[arg-type]


def test_offered_yes_or_no_is_checked_and_becomes_unclear_when_not_supported() -> None:
    # ADR-111：「今年有沒有開」也交給核對的 AI；引用撐不起就改成 unclear（標準 5.1：不確定就是 unclear）
    from app.features.scholarships.verify import ClaimVerdict, Verdicts

    quote = "Applications for the 2026 intake are closed"

    class Judge:
        def extract(self, prompt: str, schema: type[Any]) -> Any:
            claims = [line[2:].split("：")[0] for line in prompt.splitlines() if line.startswith("- ")]
            return Verdicts(verdicts=[ClaimVerdict(claim=c, supported=c != "offered", reason="") for c in claims])

    said_yes = draft([], None).model_copy(update={"offered": "yes", "offered_evidence": quote})
    status = verify.verify(Judge(), said_yes, f"News. {quote}. More.", [])  # type: ignore[arg-type]
    assert status["offered"] == "not_supported"
    assert verify.apply_verification(said_yes, status).offered == "unclear"
    # unclear 本來就不核對
    assert "offered" not in verify.verify(Judge(), draft([], None), quote, [])  # type: ignore[arg-type]


def test_how_to_apply_is_checked_and_becomes_unclear_when_not_supported() -> None:
    # ADR-119：「申請方式」取代意思不清的「要先錄取」；和今年有沒有開一樣，引用撐不起就改成 unclear
    from app.features.scholarships.verify import ClaimVerdict, Verdicts

    quote = "There is no need to apply. You will automatically receive the scholarship if you enrol"

    class Judge:
        def extract(self, prompt: str, schema: type[Any]) -> Any:
            claims = [line[2:].split("：")[0] for line in prompt.splitlines() if line.startswith("- ")]
            return Verdicts(verdicts=[ClaimVerdict(claim=c, supported=c != "how_to_apply", reason="") for c in claims])

    automatic = draft([], None).model_copy(update={"how_to_apply": "automatic", "how_to_apply_evidence": quote})
    status = verify.verify(Judge(), automatic, f"Fees. {quote}. More.", [])  # type: ignore[arg-type]
    assert status.get("how_to_apply") == "not_supported"
    assert verify.apply_verification(automatic, status).how_to_apply == "unclear"


def test_a_listing_page_is_checked_by_the_ai_too() -> None:
    # ADR-140：11-25 的 #10467 是 Imperial 的獎學金總表；判斷是總表會停用來源，所以引用也要核對
    from app.features.scholarships.verify import ClaimVerdict, Verdicts

    quote = "Search our scholarships"

    class Judge:
        def extract(self, prompt: str, schema: type[Any]) -> Any:
            claims = [line[2:].split("：")[0] for line in prompt.splitlines() if line.startswith("- ")]
            return Verdicts(verdicts=[ClaimVerdict(claim=c, supported=True, reason="") for c in claims])

    flagged = draft([], None).model_copy(update={"listing_page": True, "listing_page_evidence": quote})
    assert "listing_page" in verify.claims(flagged)
    status = verify.verify(Judge(), flagged, f"Funding. {quote}. Women in STEM.", [])  # type: ignore[arg-type]
    assert status.get("listing_page") == "supported"
    assert "listing_page" not in verify.claims(draft([], None))


def test_a_master_entry_requirement_quote_passes_the_degree_rule() -> None:
    # EDISS（id 3819）：證據句只寫「要有學士學位」，這是碩士班的入學條件，不能在程式關卡被擋下（issue #120）
    from app.features.scholarships.verify import ClaimVerdict, Verdicts

    quote = "A Bachelor’s or equivalent undergraduate degree (at least 180 ECTS) from an accredited university"

    class Judge:
        def extract(self, prompt: str, schema: type[Any]) -> Any:
            claims = [line[2:].split("：")[0] for line in prompt.splitlines() if line.startswith("- ")]
            return Verdicts(verdicts=[ClaimVerdict(claim=c, supported=True, reason="") for c in claims])

    ediss = draft([], quote).model_copy(update={"degrees": ["master"]})
    status = verify.verify(Judge(), ediss, f"Entry requirements. {quote}. More.", [])
    assert status["degrees"] == "supported"


def test_category_degree_issues_can_be_checked_without_the_page_source() -> None:
    # issue #132：重算程式和抽取共用同一個函式，只需要學位與證據句。句子取自真實資料
    taught = "The scholarships are available to applicants applying for any of our full-time, 12-month postgraduate taught programmes."
    entry = "A Bachelor’s or equivalent undergraduate degree (at least 180 ECTS) from an accredited university"
    slogan = "SPOT offers you the unique opportunity to become pioneers of social change"

    assert verify.category_degree_issues(["master"], taught, None, multiple=True) == []  # id 3554 Great Scholarship
    assert verify.category_degree_issues(["master"], entry, None, multiple=True) == []  # 碩士班的入學條件句
    assert verify.category_degree_issues(["master"], slogan, taught, multiple=True) == ["degree_not_in_quote:master"]  # id 7
    assert verify.category_degree_issues(["master"], slogan, taught, multiple=False) == []  # 只有一類才能借用整個獎學金的


def test_failed_checks_keep_the_reason_and_the_original_answer_but_visitors_never_see_them() -> None:
    # issue #149：沒過的理由和被改成 unclear 前的答案以前都丟掉，事後查不出 AI 為什麼判錯
    from app.features.scholarships import api
    from app.features.scholarships.models import Scholarship
    from app.features.scholarships.verify import ClaimVerdict, Verdicts
    from app.shared.db import SessionLocal

    quote = "Be an international fee paying student and complete the application form below"

    class Judge:
        """學位通過；國籍沒過並說明理由；申請方式沒有回答。"""

        def extract(self, prompt: str, schema: type[Any]) -> Any:
            return Verdicts(verdicts=[
                ClaimVerdict(claim="nationality", supported=False, reason="只寫學費身分，沒寫國籍"),
                ClaimVerdict(claim="degrees", supported=True, reason="寫明碩士"),
            ])

    scholarship = draft([], "Master programme").model_copy(update={
        "degrees": ["master"], "nationality_scope": "excluded", "nationality_groups": ["GB"],
        "nationality_evidence": quote, "how_to_apply": "separate", "how_to_apply_evidence": quote,
        "offered": "yes", "offered_evidence": None,
    })
    status = verify.verify(Judge(), scholarship, f"Master programme. {quote}.", [])

    # AI 判斷沒過的才有理由；通過的、程式就能判斷的（狀態本身就是原因）不另外寫
    assert status.get("reasons") == {"nationality": "只寫學費身分，沒寫國籍", "how_to_apply": "核對的 AI 沒有回答這一項"}
    assert status.get("original") == {
        "nationality": {"scope": "excluded", "nationalities": [], "groups": ["GB"]},
        "offered": "yes",
        "how_to_apply": "separate",
    }

    # 訪客的詳細頁 API 不回傳理由與原答案（測試資料庫，交易裡跑完就復原）
    with SessionLocal() as session:
        row = Scholarship(name="Test reasons", countries=["GB"], degrees=["master"], nationality_scope="unclear",
                          nationalities=[], extracted={"verification": status})
        session.add(row)
        session.flush()
        shown = api.read_scholarship(row.id, session).model_dump_json()
        session.rollback()
    assert "只寫學費身分" not in shown and "separate" not in shown


def test_passed_checks_store_no_reasons_or_original_answers() -> None:
    # 全部通過或沒有值時不多存欄位
    status = verify.verify(NoCallLLM(), draft([], None).model_copy(update={"degrees": []}), "text", [])
    assert "reasons" not in status and "original" not in status


# 一頁有好幾筆獎學金（issue #162）：引用本身看不出是哪一筆，標題在引用上面
SHARED_PAGE = """Main Award
Scholars receive 1,400 EUR per month.
Apply by 12 January 2027. Our open day is on 7 February.
Solidarity Grant
Students without the Main Award receive 310 EUR per month.
Apply by 11 March 2027. The reserve round ends on 11 November.
Fees
Self-funded students pay 9,000 EUR per year."""


class OwnerJudge:
    """只把 others 列出的項目判成不是這一筆的；記下問了哪些項目與整段提示詞。"""

    def __init__(self, *others: str) -> None:
        self.others, self.asked, self.prompt = others, {}, ""  # type: ignore[var-annotated]

    def extract(self, prompt: str, schema: type[Any]) -> Any:
        from app.features.scholarships.verify import ClaimVerdict, Verdicts

        self.prompt = prompt
        self.asked = dict(line[2:].split("：值 = ", 1) for line in prompt.splitlines() if line.startswith("- ") and "：值 = " in line)
        return Verdicts(verdicts=[ClaimVerdict(claim=c, supported=c not in self.others, reason="別筆的") for c in self.asked])


def test_money_of_another_award_or_paid_by_the_student_does_not_pass() -> None:
    from app.features.scholarships import amounts
    from app.features.scholarships.schemas import AmountDraft

    def money(value: float, evidence: str, for_this: bool = True) -> AmountDraft:
        return AmountDraft(value=value, currency="EUR", period="month", kind="living_allowance", applies_to=None,
                           evidence=evidence, for_this=for_this)

    items = [
        money(1400, "Scholars receive 1,400 EUR per month."),
        money(310, "Students without the Main Award receive 310 EUR per month."),
        money(9000, "Self-funded students pay 9,000 EUR per year."),
        money(5000, "Scholars receive 1,400 EUR per month."),  # 數字不在引用裡：程式就擋下，不用問
        money(310, "Students without the Main Award receive 310 EUR per month.", for_this=False),  # 本來就不顯示
    ]
    judge = OwnerJudge("award_amount:1", "award_amount:2")
    shared = draft([], None).model_copy(update={"name": "Main Award", "degrees": [], "amounts": items})

    status = verify.verify(judge, shared, SHARED_PAGE, [])

    assert status["amounts"] == ["supported", "not_supported", "not_supported", "number_not_in_quote", "supported"]
    assert status["reasons"] == {"amount:1": "別筆的", "amount:2": "別筆的"}
    assert list(judge.asked) == ["award_amount:0", "award_amount:1", "award_amount:2"]
    # AI 看得到是哪一筆獎學金，以及引用上面的標題
    assert "「Main Award」" in judge.prompt and "Solidarity Grant" in judge.asked["award_amount:1"]
    # 主要金額只剩這一筆發給學生的
    stored = [{**a.model_dump(), "status": s} for a, s in zip(items, status["amounts"], strict=True)]
    assert amounts.headline(stored) == "每月 1,400 EUR"


def test_a_deadline_of_another_award_does_not_pass() -> None:
    def closes(year: int | None, month: int, day: int, evidence: str, kind: str = "scholarship") -> WindowDraft:
        return WindowDraft.model_validate({
            "label": None, "intake": None, "opens_year": None, "opens_month": None, "opens_day": None,
            "closes_year": year, "closes_month": month, "closes_day": day, "closes_time": None, "timezone": None,
            "nationality_scope": "all", "nationalities": [], "funding": "any", "evidence": evidence, "kind": kind,
        })

    windows = [
        closes(2027, 1, 12, "Apply by 12 January 2027."),
        closes(2027, 3, 11, "Apply by 11 March 2027."),
        # 沒寫年份的程式會推算後顯示（ADR-110），所以也要問；是這一筆的照舊標 incomplete
        closes(None, 11, 11, "The reserve round ends on 11 November."),
        closes(None, 2, 7, "Our open day is on 7 February."),
        closes(2027, 1, 12, "Apply by 12 January 2027.", kind="document"),  # 不會變成申請期，不用問歸屬
    ]
    judge = OwnerJudge("award_deadline:1", "award_deadline:2")
    shared = draft([], None).model_copy(update={
        "name": "Main Award", "degrees": [], "windows": windows,
        "how_to_apply": "with_admission", "how_to_apply_evidence": "Apply by 12 January 2027.",
    })

    status = verify.verify(judge, shared, SHARED_PAGE, [])

    assert status["deadlines"] == ["supported", "not_supported", "not_supported", "incomplete", "supported"]
    assert [c for c in judge.asked if c.startswith("award_")] == [f"award_deadline:{i}" for i in range(4)]
    assert "Solidarity Grant" in judge.asked["award_deadline:1"]
    assert "和入學申請一起申請" in judge.asked["award_deadline:0"]  # 入學截止日算不算，要看申請方式
