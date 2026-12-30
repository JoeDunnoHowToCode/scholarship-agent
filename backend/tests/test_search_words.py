"""看懂搜尋字（#112、#134）：國家、學位、領域分類各自拆出來，剩下的字才做關鍵字搜尋。"""

import pytest

from app.features.scholarships.search_words import understand

CODES = ["DE", "FR", "NL"]


@pytest.mark.parametrize(
    ("typed", "tag"),
    [
        ("AI", "人工智慧"), ("ml", "人工智慧"), ("CS", "資訊工程"), ("資工", "資訊工程"), ("商管", "商管"), ("MBA", "商管"), ("LLM", "法律"),
        ("商業", "商管"), ("商學", "商管"), ("商科", "商管"), ("商學院", "商管"), ("國際商務", "商管"),
        ("商業法", "法律"),  # 不能因為開頭是「商業」就當成商管（issue #199）
    ],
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


@pytest.mark.parametrize("typed", ["sustainable", "MAIA", "html", "Grant-3ee7", "2cs"])
def test_abbreviation_inside_a_word_is_not_a_field(typed: str) -> None:
    understood = understand(typed, CODES)
    assert (understood.tags, understood.keywords) == ([], typed)


def test_every_chinese_field_word_from_112_is_still_understood() -> None:
    # #112 的中文領域說法，併進分類清單後一個都不能少
    words = [
        "工程", "資工", "資訊", "電腦", "人工智慧", "資料科學", "數據", "物理", "化學", "化工", "材料", "土木",
        "機械", "電機", "經濟", "商管", "企管", "管理", "財金", "金融", "行銷", "法律", "歷史", "數學",
        "社會", "心理", "生物", "醫學", "建築", "環境", "永續", "政治", "國際關係", "藝術", "設計", "教育",
        "傳播", "媒體", "語言", "人文", "能源", "光電", "公衛", "都市", "文化",
    ]
    assert [word for word in words if len(understand(word, CODES).tags) != 1] == []
