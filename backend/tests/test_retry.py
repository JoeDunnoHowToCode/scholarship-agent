"""核對沒過的錯誤訊息（ADR-111）：拋回 AI 重抽時，要讓它知道哪個欄位、上次填什麼、為什麼沒過。"""

from app.features.scholarships import retry
from tests.test_extract_build import DRAFT


def test_problems_list_each_failed_field_with_its_value_quote_and_reason() -> None:
    draft = DRAFT.model_copy(update={"offered": "yes", "offered_evidence": "Applications are closed"})
    status = {
        "nationality": "supported", "degrees": "degree_not_in_quote", "deadlines": [],
        "amounts": [], "offered": "not_supported", "categories": {}, "issues": [],
    }
    lines = retry.problems(draft, status)
    assert len(lines) == 2
    degrees, offered = lines
    assert degrees.startswith("- 學位") and "master" in degrees and "引用裡沒有這個學位" in degrees
    assert offered.startswith("- 今年有沒有開") and "Applications are closed" in offered and "標準 5.1" in offered
    assert retry.failures(status) == 2


def test_statuses_the_program_handles_itself_are_not_retried() -> None:
    # 年份交給程式推算（ADR-110）、沒有值、長文件各節說法不同：重抽也不會變好
    status = {"nationality": "empty", "degrees": "supported", "deadlines": ["incomplete", "conflict"],
              "amounts": ["supported"], "categories": {}, "issues": []}
    assert retry.problems(DRAFT, status) == [] and retry.failures(status) == 0


def test_a_missed_deadline_is_sent_back_with_the_sentence_from_the_page() -> None:
    # ADR-119：原文有截止字樣加日期、抽取卻沒有任何日期（status 的 missed_date 是那段原文），也拋回 AI 重抽
    sentence = "Applications close at 11:59 pm (BST) on Thursday 30 April 2026."
    status = {"nationality": "supported", "degrees": "supported", "deadlines": [], "amounts": [],
              "categories": {}, "issues": [], "missed_date": sentence}
    lines = retry.problems(DRAFT, status)
    assert len(lines) == 1 and lines[0].startswith("- 截止日") and sentence in lines[0]
    assert retry.failures(status) == 1 and retry.fields(status) == ["missed_date"]


def test_money_and_dates_of_another_award_do_not_cost_another_extraction() -> None:
    # issue #162：歸屬沒過的只標出來，不為它多花一次重抽的錢；引用真的撐不起的照舊重抽
    status = {"nationality": "supported", "degrees": "supported", "deadlines": ["not_supported"],
              "amounts": ["supported", "not_supported"], "categories": {}, "issues": [],
              "other_award": ["amount:1"]}
    assert retry.fields(status) == ["deadline:0"]
