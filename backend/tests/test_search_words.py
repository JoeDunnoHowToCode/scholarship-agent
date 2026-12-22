"""看懂搜尋字（#112、#134）：國家、學位、領域分類各自拆出來，剩下的字才做關鍵字搜尋。"""

import pytest

from app.features.scholarships.search_words import understand

CODES = ["DE", "FR", "NL"]


@pytest.mark.parametrize(
    ("typed", "tag"),
    [("AI", "人工智慧"), ("ml", "人工智慧"), ("CS", "資訊工程"), ("資工", "資訊工程"), ("商管", "商管"), ("MBA", "商管"), ("LLM", "法律")],
)
def test_field_words_and_abbreviations_become_a_tag(typed: str, tag: str) -> None:
    understood = understand(typed, CODES)
    assert understood.tags == [tag]
    assert understood.keywords == ""  # 認出來的字不再拿去做關鍵字比對
    assert understood.q == typed  # 但留在搜尋框：畫面上沒有分類的篩選按鈕，拿掉的話搜尋條件就不見了


def test_country_degree_and_field_are_split_together() -> None:
    understood = understand("AI 德國碩士", CODES)
    assert (understood.country, understood.degree, understood.tags) == ("DE", "master", ["人工智慧"])
    assert (understood.q, understood.keywords) == ("AI", "")


def test_two_fields_give_two_tags_and_other_words_stay_keywords() -> None:
    understood = understand("AI 與 法律 Eiffel", CODES)
    assert understood.tags == ["人工智慧", "法律"]
    assert understood.keywords == "Eiffel"


@pytest.mark.parametrize(("typed", "tag"), [("應用數學", "數學"), ("機械工程", "機械與航太"), ("資工系", "資訊工程")])
def test_chinese_stuck_to_a_field_word_is_dropped(typed: str, tag: str) -> None:
    # 「應用」「系」拿去比對英文資料一定是 0 筆，所以和認得的說法連在一起的中文不算關鍵字
    understood = understand(typed, CODES)
    assert (understood.tags, understood.keywords) == ([tag], "")


@pytest.mark.parametrize("typed", ["sustainable", "MAIA", "html"])
def test_abbreviation_inside_a_word_is_not_a_field(typed: str) -> None:
    understood = understand(typed, CODES)
    assert (understood.tags, understood.keywords) == ([], typed)
