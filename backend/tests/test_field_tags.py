"""領域分類對照表（#134）：AI 抽取的英文領域換成固定的中文分類。例子都是資料裡真的出現過的寫法。"""

import pytest

from app.features.scholarships.field_tags import tags_for


@pytest.mark.parametrize("writing", ["artificial intelligence", "AI", "Machine Learning", "Computer Vision"])
def test_ai_writings_share_one_tag(writing: str) -> None:
    assert tags_for([writing]) == ["人工智慧"]


def test_ai_inside_another_word_is_not_ai() -> None:
    # 「ai」在 sustainable、Dairy 裡面，但不是整個字
    assert "人工智慧" not in tags_for(["sustainable development", "Sustainability"])


def test_one_writing_can_have_several_tags_without_repeats() -> None:
    assert tags_for(["Artificial Intelligence with Business Strategy", "AI"]) == ["人工智慧", "商管"]


def test_no_fields_means_no_tags() -> None:
    assert tags_for([]) == []
