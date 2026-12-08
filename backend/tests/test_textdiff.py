"""新舊兩版網頁的文字比對（docs/change-update-plan.md 段 1，issue #11、#12）。"""

from app.features.scholarships.textdiff import changed_lines

OLD = """Erasmus Mundus Scholarship
Application period: 1 November 2026 – 12 February 2027.
The scholarship covers tuition fees and a monthly allowance of 1,400 EUR.
Contact the programme office for questions."""


def test_reflow_same_text_on_different_lines_is_not_a_change() -> None:
    # 網站換了版型：同一句話被拆成兩行、空白變多，文字本身沒改
    new = """Erasmus Mundus   Scholarship
Application period: 1 November 2026 –
12 February 2027.
The scholarship covers tuition fees and a monthly allowance of 1,400 EUR.
Contact the programme office for questions."""
    assert not changed_lines(OLD, new)


def test_reflow_block_moved_to_another_place_is_not_a_change() -> None:
    # 同一段搬到頁面的另一個位置（例如側欄改到最下面）：順序不同不算變動
    new = """Erasmus Mundus Scholarship
Contact the programme office for questions.
Application period: 1 November 2026 – 12 February 2027.
The scholarship covers tuition fees and a monthly allowance of 1,400 EUR."""
    assert not changed_lines(OLD, new)


def test_reflow_does_not_hide_a_real_change() -> None:
    # 換行的同時截止日也改了：要找得到改掉的那幾個字
    new = """Erasmus Mundus Scholarship
Application period: 1 November 2026 –
26 February 2027.
The scholarship covers tuition fees and a monthly allowance of 1,400 EUR.
Contact the programme office for questions."""
    lines = changed_lines(OLD, new)
    assert lines
    assert any("26" in text for text in lines.added)
    assert any("12" in text for text in lines.removed)
