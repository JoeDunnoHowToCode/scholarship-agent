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


def test_per_load_codes_are_not_a_change() -> None:
    # 每次載入都換的東西（12-04 實際看到的例子）：防垃圾信的 email 代碼、UUID、ISO 時間戳
    old = OLD + """
Write to eucore4e956e2d-4c0b-4c0f-9968-1d046e77e33f@ec-nantes.fr
Session 6f1c2a9e-1b2c-4d3e-8f90-1234567890ab
Page generated 2026-12-04T08:15:02+01:00 token 9f8e7d6c5b4a39281706f5e4d3c2b1a0"""
    new = OLD + """
Write to eucoref6899738-d152-441f-af81-88e7719dc89e@ec-nantes.fr
Session 0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d
Page generated 2026-12-05T08:16:44+01:00 token 0123456789abcdef0123456789abcdef"""
    assert not changed_lines(old, new)


def test_per_load_removal_keeps_ordinary_dates() -> None:
    # 一般的日期不是每次載入都換的東西：截止日從 12 February 改成 26 February 要算變動
    old = OLD + "\nDeadline: 2027-02-12"
    new = OLD + "\nDeadline: 2027-02-26"
    assert changed_lines(old, new)


def test_reflow_swapped_values_are_a_change() -> None:
    # 兩個類別的截止日互換：每個值都還在頁面上，但對應的類別變了，要算變動（不能當成「搬家」抵銷掉）
    old = "Category A deadline: 12 February 2027.\nCategory B deadline: 26 February 2027."
    new = "Category A deadline: 26 February 2027.\nCategory B deadline: 12 February 2027."
    assert changed_lines(old, new)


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
