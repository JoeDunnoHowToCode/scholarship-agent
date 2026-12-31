"""人工修正的欄位在重抽後保留（issue #162）。真的資料庫，交易裡跑完就復原；假的 AI。"""

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.pipeline.report import report_message
from app.features.scholarships import dedup, manual
from app.features.scholarships.api import list_scholarships
from app.features.scholarships.cycles import refresh
from app.features.scholarships.extract import (
    extract_source,
    needs_amounts,
    recheck_rules,
)
from app.features.scholarships.models import (
    Change,
    Cycle,
    Requirement,
    Scholarship,
    ScholarshipCategory,
    ScholarshipStatus,
)
from app.features.scholarships.schemas import ScholarshipDraft, WindowDraft
from app.features.scholarships.summary import needs_summary
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal
from tests.test_extract_build import DRAFT, FakeLLM

DEADLINE = "Scholarship applications close on 15 January 2099."
TUITION = "Self-funded students pay a tuition fee of 9,000 EUR."
GRANT = "Scholars receive 1,400 EUR per month."
PAGE = (
    "<html><body><h1>Test Global Scholarship</h1>"
    "<p>The scholarship is for Master's programmes and covers tuition fees.</p>"
    f"<p>Open to all nationalities.</p><p>{DEADLINE}</p><p>{TUITION}</p><p>{GRANT}</p></body></html>"
)


def window(month: int, day: int, evidence: str) -> dict[str, Any]:
    return {
        "label": None, "intake": None, "opens_year": None, "opens_month": None, "opens_day": None,
        "closes_year": 2099, "closes_month": month, "closes_day": day, "closes_time": None, "timezone": "Europe/Paris",
        "nationality_scope": "all", "nationalities": [], "funding": "scholarship", "evidence": evidence,
    }


def money(value: float, evidence: str) -> dict[str, Any]:
    return {"value": value, "currency": "EUR", "period": "month", "kind": "living_allowance", "applies_to": None,
            "evidence": evidence}


# AI 抽錯的樣子：截止日寫成 6 月、把學費當成補助
WRONG = ScholarshipDraft.model_validate({
    **DRAFT.model_dump(), "windows": [window(6, 15, DEADLINE)], "amounts": [money(9000, TUITION)],
})
MANUAL = {
    "windows": {"value": [window(1, 15, DEADLINE)], "evidence": [DEADLINE], "at": "2026-12-23"},
    "amounts": {"value": [money(1400, GRANT)], "evidence": [GRANT], "at": "2026-12-23"},
    "nationality": {"value": {"nationality_scope": "listed", "nationalities": ["TW"]},
                    "evidence": ["Open to all nationalities."], "at": "2026-12-23"},
}


@pytest.fixture
def session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def add_page(session: Session, tmp_path: Path, source: Source, html: str, digest: str) -> None:
    path = tmp_path / f"{digest}.html"
    path.write_text(html, encoding="utf-8")
    now = datetime.now(UTC)
    session.add(Snapshot(source_id=source.id, url=source.url, fetched_at=now, seen_at=now, content_hash=digest * 64,
                         file_path=str(path), http_status=200, etag=None, last_modified=None))
    session.flush()


def corrected(session: Session, tmp_path: Path, entries: dict[str, Any]) -> tuple[Source, Scholarship]:
    """抽過一次（AI 抽錯）、而且已經記了人工修正的獎學金。"""
    source = Source(name="Test manual", url="https://test-manual.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    add_page(session, tmp_path, source, PAGE, "a")
    extract_source(session, FakeLLM(WRONG), source)
    row = session.scalars(select(Scholarship).where(Scholarship.source_id == source.id)).one()
    row.extracted = {**row.extracted, "manual": entries}
    session.flush()
    return source, row


def closing_dates(session: Session, row: Scholarship) -> list[str]:
    cycles = session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id)).all()
    return [f"{c.closes_at:%Y-%m-%d}" for c in cycles]


def test_a_corrected_field_survives_the_next_extraction(session: Session, tmp_path: Path) -> None:
    source, row = corrected(session, tmp_path, MANUAL)
    assert closing_dates(session, row) == ["2099-06-15"]

    extract_source(session, FakeLLM(WRONG), source, force=True)

    # 抽取結果、資料表欄位、申請期和核對狀態都由人工值產生
    assert closing_dates(session, row) == ["2099-01-15"]
    assert row.extracted["deadline"] == "2099-01-15"
    assert row.amount == "每月 1,400 EUR（生活津貼）"
    assert (row.nationality_scope, row.nationalities) == ("listed", ["TW"])
    assert row.extracted["nationality_evidence"] == "Open to all nationalities."
    verification = row.extracted["verification"]
    assert (verification["deadlines"], verification["amounts"], verification["nationality"]) == (
        ["supported"], ["supported"], "supported")
    assert row.extracted["manual"] == MANUAL


def test_a_corrected_field_is_dropped_and_reported_when_its_quote_leaves_the_page(
    session: Session, tmp_path: Path
) -> None:
    started = datetime.now(UTC)
    merged = {"duplicate_of": {"value": None, "evidence": [], "at": "2026-12-23"}}  # 沒有引用可核對：一律沿用
    source, row = corrected(session, tmp_path, {**MANUAL, **merged})
    # 官網改了截止日那一句；金額與國籍的句子還在
    changed = "Scholarship applications close on 20 February 2099."
    add_page(session, tmp_path, source, PAGE.replace(DEADLINE, changed), "b")
    new = WRONG.model_copy(update={"windows": [WindowDraft.model_validate(window(2, 20, changed))]})

    extract_source(session, FakeLLM(new), source)

    assert closing_dates(session, row) == ["2099-02-20"]  # 截止日改用新抽的
    assert row.amount == "每月 1,400 EUR（生活津貼）"  # 金額照舊用人工的
    assert sorted(row.extracted["manual"]) == ["amounts", "duplicate_of", "nationality"]
    # 每日報告列出名稱與欄位；這一輪之前就移除的不再列
    dropped = manual.dropped_since(session, started)
    assert dropped == [("Test Global Scholarship", ["截止日"])]
    _, lines = report_message(started.date(), started, started, {}, 0, [], manual_dropped=dropped)
    assert "・Test Global Scholarship：截止日" in lines
    assert manual.dropped_since(session, datetime.now(UTC)) == []


def test_a_vanished_quote_triggers_a_new_extraction_even_when_nothing_else_changed(
    session: Session, tmp_path: Path
) -> None:
    # 只有和獎學金無關的段落變了，平常會略過不重抽（ADR-079）；人工值的引用在那一段裡就要重抽
    news = "Our office moved to Building 7."
    entry = {"provider": {"value": "Corrected University", "evidence": [news], "at": "2026-12-23"}}
    source, row = corrected(session, tmp_path, entry)
    html = PAGE.replace("</body>", f"<h1>News</h1><p>{news}</p></body>")
    add_page(session, tmp_path, source, html, "c")
    extract_source(session, FakeLLM(WRONG), source, force=True)
    assert row.provider == "Corrected University"

    add_page(session, tmp_path, source, html.replace(news, "We moved."), "d")
    extract_source(session, FakeLLM(WRONG), source)

    assert row.provider == "Test University"
    assert "manual" not in row.extracted



def test_reapplying_the_program_rules_keeps_corrected_fields(session: Session, tmp_path: Path) -> None:
    # 原文只寫月日，人查過屆別後補上年份：程式規則會說「年份不在引用裡」，但不能蓋掉人工值
    quote = "Applications close on 15 January."
    entries = {**MANUAL, "windows": {"value": [window(1, 15, quote)], "evidence": [quote], "at": "2026-12-23"}}
    source, row = corrected(session, tmp_path, entries)
    add_page(session, tmp_path, source, PAGE.replace("</body>", f"<p>{quote}</p></body>"), "e")
    extract_source(session, FakeLLM(WRONG), source, force=True)
    before = row.extracted

    recheck_rules(session, [source.id])

    assert row.extracted == before
    assert before["verification"]["deadlines"] == ["supported"]
    assert closing_dates(session, row) == ["2099-01-15"]



def test_the_amount_backfill_leaves_corrected_amounts_alone(session: Session, tmp_path: Path) -> None:
    _, row = corrected(session, tmp_path, MANUAL)
    row.extracted = {**row.extracted, "meta": {**row.extracted["meta"], "prompts": ["extract-1"]}}
    assert not needs_amounts(row)
    row.extracted = {**row.extracted, "manual": {}}
    assert needs_amounts(row)



def test_a_corrected_summary_is_never_rewritten_by_the_ai(session: Session, tmp_path: Path) -> None:
    text = {"text": "每月 1,400 歐元。", "evidence": GRANT}
    source, row = corrected(session, tmp_path, {"summary": {"value": [text], "evidence": [GRANT], "at": "2026-12-23"}})
    extract_source(session, FakeLLM(WRONG), source, force=True)
    assert row.extracted["summary"] == [{**text, "status": "supported"}]
    row.extracted = {**row.extracted, "summary_from": "summary-0"}  # 之後介紹的提示詞改版
    assert not needs_summary(row)



def test_a_corrected_duplicate_mark_wins_over_the_rules(session: Session) -> None:
    def add(name: str, url: str, entries: dict[str, Any]) -> Scholarship:
        source = Source(name=name, url=url, kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        row = Scholarship(name=name, provider="Test Manual University", source_id=source.id, tie="school",
                          extracted={"manual": entries})
        session.add(row)
        session.flush()
        return row

    def says(value: int | None) -> dict[str, Any]:
        return {"duplicate_of": {"value": value, "evidence": [], "at": "2026-12-23"}}

    # 規則認不出、人說是重複；規則說 same_b 和 same_a 重複、人說不是
    kept = add("Test Kept Award", "https://test-manual-kept.example/", {})
    merged = add("Test Merged Award", "https://test-manual-merged.example/", says(kept.id))
    same_a = add("Test Same Award", "https://a.test-manual-same.ac.uk/", {})
    same_b = add("Test Same Award", "https://b.test-manual-same.ac.uk/", says(None))
    # 規則把 follower 併到 merged；merged 自己是重複，要一路指到真正的代表
    follower = add("Test Merged Award", "https://www.test-manual-merged.example/more", {})

    found = dedup.mark(session)

    assert (merged.duplicate_of, same_a.duplicate_of, same_b.duplicate_of) == (kept.id, None, None)
    assert follower.duplicate_of == kept.id
    assert (found[merged.id], found[follower.id]) == (kept.id, kept.id)



def test_a_corrected_official_url_survives_the_next_extraction(session: Session, tmp_path: Path) -> None:
    url = "https://test-manual.example/award"
    source, row = corrected(session, tmp_path, {"official_url": {"value": url, "evidence": [], "at": "2026-12-23"}})
    extract_source(session, FakeLLM(WRONG), source, force=True)
    assert row.official_url == url


def fixes_file(tmp_path: Path, *fixes: tuple[Scholarship, dict[str, Any]]) -> str:
    path = tmp_path / "fixes.json"
    path.write_text(json.dumps([{"id": row.id, "manual": entries} for row, entries in fixes]), encoding="utf-8")
    return str(path)


def test_apply_manual_reports_first_then_writes_and_is_repeatable(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import apply_manual

    _, row = corrected(session, tmp_path, {})
    award = {"award_type": {"value": "discount", "evidence": [], "at": "2026-12-23"}}
    file, backup = fixes_file(tmp_path, (row, {**MANUAL, **award})), tmp_path / "backup.json"

    # 預設只試跑：印出改前改後，什麼都不寫
    assert apply_manual.run(session, [file]) == 0
    report = capsys.readouterr().out
    assert "9000" in report and "1400" in report
    assert closing_dates(session, row) == ["2099-06-15"] and not backup.exists()

    assert apply_manual.run(session, [file, "--apply", "--backup", str(backup)]) == 0
    assert closing_dates(session, row) == ["2099-01-15"]
    assert (row.amount, row.nationalities) == ("每月 1,400 EUR（生活津貼）", ["TW"])
    assert row.extracted["manual"] == {**MANUAL, **award}
    assert session.scalars(select(Change).where(Change.scholarship_id == row.id)).all() == []  # 官網沒變
    assert backup.exists()

    # 重跑：沒有要改的，也不會用改過的內容蓋掉備份；分批套用時，之前的人工欄位留著
    after, saved = row.extracted, backup.read_text(encoding="utf-8")
    assert apply_manual.run(session, [file, "--apply", "--backup", str(backup)]) == 0
    assert (row.extracted, backup.read_text(encoding="utf-8")) == (after, saved)
    later = {"provider": {"value": "Corrected University", "evidence": [], "at": "2026-12-24"}}
    apply_manual.run(session, [fixes_file(tmp_path, (row, later)), "--apply", "--backup", str(tmp_path / "2.json")])
    assert row.provider == "Corrected University"
    assert sorted(row.extracted["manual"]) == ["amounts", "award_type", "nationality", "provider", "windows"]


def test_one_wrong_quote_stops_the_whole_batch(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import apply_manual

    _, good = corrected(session, tmp_path, {})
    other = Scholarship(name="Test other", source_id=good.source_id, key="other", extracted=good.extracted)
    session.add(other)
    session.flush()
    # 第二筆的引用在原文裡，但其中一個截止日自己附的句子是編的
    invented = {"windows": {"value": [window(1, 15, "Apply by 15 January, no exceptions.")],
                            "evidence": [DEADLINE], "at": "2026-12-23"}}
    unknown = {"deadline": {"value": "2099-01-15", "evidence": [], "at": "2026-12-23"}}
    backup = tmp_path / "backup.json"
    for wrong, message in ((invented, "no exceptions"), (unknown, "不能人工指定的欄位")):
        file = fixes_file(tmp_path, (good, MANUAL), (other, wrong))
        assert apply_manual.run(session, [file, "--apply", "--backup", str(backup)]) == 1
        assert message in capsys.readouterr().out
        assert closing_dates(session, good) == ["2099-06-15"]
        assert not backup.exists()


def test_restore_puts_everything_back(session: Session, tmp_path: Path) -> None:
    from scripts import apply_manual

    _, row = corrected(session, tmp_path, {})
    models = (Cycle, Requirement, ScholarshipCategory)

    def everything() -> list[Any]:
        session.expire_all()  # 重新從資料庫讀，不看記憶體裡的
        children = [session.scalars(select(m).where(m.scholarship_id == row.id)).all() for m in models]
        return [apply_manual.dump(row), *[[apply_manual.dump(c) for c in rows] for rows in children]]

    before, backup = everything(), str(tmp_path / "backup.json")
    paper = {"requirements": {"value": [{"doc_type": "cv", "details": None, "required": True, "count": None,
                                         "category": "Test Global Scholarship", "evidence": None}],
                              "evidence": [], "at": "2026-12-23"},
             "duplicate_of": {"value": None, "evidence": [], "at": "2026-12-23"}}
    apply_manual.run(session, [fixes_file(tmp_path, (row, {**MANUAL, **paper})), "--apply", "--backup", backup])
    assert everything() != before

    assert apply_manual.run(session, ["--restore", backup]) == 0
    assert everything() == before


def test_documents_point_to_the_rewritten_category(session: Session, tmp_path: Path) -> None:
    # 類別和文件每次都整批重寫：文件要連到這次新增的類別，不能連到剛刪掉的舊類別
    from scripts import apply_manual

    source, row = corrected(session, tmp_path, {})
    paper = {"doc_type": "cv", "details": None, "required": True, "count": None,
             "category": "Test Global Scholarship", "evidence": None}
    file = fixes_file(tmp_path, (row, {"requirements": {"value": [paper], "evidence": [], "at": "2026-12-24"}}))

    def linked() -> int:
        """類別與文件各只有一筆，而且互相連著；回傳那個類別的 id。"""
        session.expire_all()  # 重新從資料庫讀，不看記憶體裡的
        category = session.scalars(select(ScholarshipCategory).where(ScholarshipCategory.scholarship_id == row.id)).one()
        document = session.scalars(select(Requirement).where(Requirement.scholarship_id == row.id)).one()
        assert (category.name, document.category_id) == ("Test Global Scholarship", category.id)
        return category.id

    assert apply_manual.run(session, [file, "--apply", "--backup", str(tmp_path / "backup.json")]) == 0
    first = linked()
    extract_source(session, FakeLLM(WRONG), source, force=True)
    assert linked() != first


NOT_FOR_TAIWAN = {"not_for_taiwan": {"value": True, "evidence": [GRANT], "at": "2026-12-25"}}


def test_a_not_for_taiwan_mark_hides_it_and_survives_the_next_extraction(session: Session, tmp_path: Path) -> None:
    # 國籍不限、但只給英國本地學費身分這類：國籍名單看不出來，由人工標記（issue #174）
    from scripts import apply_manual

    source, row = corrected(session, tmp_path, {})

    def seen() -> tuple[bool, ScholarshipStatus]:
        """（訪客的列表有沒有, 每日更新後的狀態）；先看列表，才會測到還沒跑每日更新的空窗。"""
        listed = row.id in {card.id for card in list_scholarships(session).rows}
        refresh(session, datetime.now(UTC))
        return listed, row.status

    assert seen() == (True, ScholarshipStatus.ACTIVE)
    file = fixes_file(tmp_path, (row, NOT_FOR_TAIWAN))
    assert apply_manual.run(session, [file, "--apply", "--backup", str(tmp_path / "1.json")]) == 0
    assert seen() == (False, ScholarshipStatus.ARCHIVED)

    extract_source(session, FakeLLM(WRONG), source, force=True)
    assert row.extracted["manual"] == NOT_FOR_TAIWAN
    assert seen() == (False, ScholarshipStatus.ARCHIVED)

    # 標錯了改成 false：下一次每日更新就回到列表
    undo = {"not_for_taiwan": {"value": False, "evidence": [], "at": "2026-12-26"}}
    file = fixes_file(tmp_path, (row, undo))
    assert apply_manual.run(session, [file, "--apply", "--backup", str(tmp_path / "2.json")]) == 0
    assert seen() == (True, ScholarshipStatus.ACTIVE)


def test_a_not_for_taiwan_mark_must_be_true_or_false(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import apply_manual

    _, row = corrected(session, tmp_path, {})
    wrong = {"not_for_taiwan": {"value": "yes", "evidence": [], "at": "2026-12-25"}}
    assert apply_manual.run(session, [fixes_file(tmp_path, (row, wrong)), "--apply"]) == 1
    assert "not_for_taiwan：格式不對" in capsys.readouterr().out


def test_short_name_and_manual_funding_level_survive_extraction(session: Session, tmp_path: Path) -> None:
    started = datetime.now(UTC)
    entries = {
        "short_name": {"value": "Public Health in Disasters (PHID)", "evidence": [], "at": "2026-12-28"},
        "funding_level": {"value": "full_living", "evidence": [GRANT], "at": "2026-12-28"},
    }
    source, row = corrected(session, tmp_path, entries)

    extract_source(session, FakeLLM(WRONG), source, force=True)
    assert row.extracted["manual"] == entries

    # 官網刪掉引用句時，有引用的 funding_level 會被移除並寫進每日報告；空引用的 short_name 仍保留
    add_page(session, tmp_path, source, PAGE.replace(GRANT, "Scholars receive a monthly stipend."), "f")
    extract_source(session, FakeLLM(WRONG), source)

    assert sorted(row.extracted["manual"]) == ["short_name"]
    assert manual.dropped_since(session, started) == [("Test Global Scholarship", ["補助程度"])]


def test_invalid_short_name_or_funding_level_stops_the_whole_batch(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import apply_manual

    _, good = corrected(session, tmp_path, {})
    other = Scholarship(name="Test other", source_id=good.source_id, key="other", extracted=good.extracted)
    session.add(other)
    session.flush()
    valid = {"short_name": {"value": "PHID", "evidence": [], "at": "2026-12-28"}}
    backup = tmp_path / "backup.json"
    bad_cases = (
        ({"short_name": {"value": "", "evidence": [], "at": "2026-12-28"}}, "short_name：格式不對"),
        ({"short_name": {"value": "   ", "evidence": [], "at": "2026-12-28"}}, "short_name：格式不對"),
        ({"funding_level": {"value": "super_full", "evidence": [], "at": "2026-12-28"}}, "funding_level：格式不對"),
    )
    for bad, message in bad_cases:
        file = fixes_file(tmp_path, (good, valid), (other, bad))
        assert apply_manual.run(session, [file, "--apply", "--backup", str(backup)]) == 1
        assert message in capsys.readouterr().out
        assert "manual" not in good.extracted or "short_name" not in good.extracted["manual"]
        assert not backup.exists()


def test_apply_manual_reports_before_after_and_restores_short_name_and_funding_level(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from scripts import apply_manual

    _, row = corrected(session, tmp_path, {})
    first = {
        "short_name": {"value": "PHID", "evidence": [], "at": "2026-12-28"},
        "funding_level": {"value": "living", "evidence": [], "at": "2026-12-28"},
    }
    assert apply_manual.run(session, [fixes_file(tmp_path, (row, first)), "--apply", "--backup", str(tmp_path / "1.json")]) == 0
    capsys.readouterr()

    second = {
        "short_name": {"value": "Public Health in Disasters (PHID)", "evidence": [], "at": "2026-12-28"},
        "funding_level": {"value": "full_living", "evidence": [], "at": "2026-12-28"},
    }
    backup = tmp_path / "2.json"
    assert apply_manual.run(session, [fixes_file(tmp_path, (row, second)), "--apply", "--backup", str(backup)]) == 0
    report = capsys.readouterr().out
    assert '改前："PHID"' in report
    assert '改後："Public Health in Disasters (PHID)"' in report
    assert '改前："living"' in report
    assert '改後："full_living"' in report

    assert apply_manual.run(session, ["--restore", str(backup)]) == 0
    session.expire_all()
    assert row.extracted["manual"] == first


# ---- --refresh：官網改版後，用最新一版原文寫入（issue #212） ----
NEW_DEADLINE = "Scholarship applications close on 20 February 2099."
NEW_WINDOWS = {"windows": {"value": [window(2, 20, NEW_DEADLINE)], "evidence": [NEW_DEADLINE], "at": "2026-12-31"}}


def updated_page(session: Session, tmp_path: Path) -> tuple[Source, Scholarship]:
    """抽過一次之後，官網把截止日那一句改成 2 月 20 日；新網頁已下載、還沒讀。"""
    source, row = corrected(session, tmp_path, {})
    add_page(session, tmp_path, source, PAGE.replace(DEADLINE, NEW_DEADLINE), "b")
    return source, row


def refresh_with(session: Session, tmp_path: Path, *fixes: tuple[Scholarship, dict[str, Any]]) -> int:
    from scripts import apply_manual

    backup = str(tmp_path / "refresh-backup.json")
    return apply_manual.run(session, [fixes_file(tmp_path, *fixes), "--refresh", "--apply", "--backup", backup])


def test_refresh_checks_quotes_against_the_newest_page(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, row = updated_page(session, tmp_path)

    # 只在舊網頁的句子：擋下，什麼都不寫
    assert refresh_with(session, tmp_path, (row, {"windows": MANUAL["windows"]})) == 1
    assert f"windows：引用不在原文：{DEADLINE}" in capsys.readouterr().out
    assert closing_dates(session, row) == ["2099-06-15"]

    # 只在新網頁的句子：寫入，而且這一版算讀過了，之後不用再請 AI 讀
    assert refresh_with(session, tmp_path, (row, NEW_WINDOWS)) == 0
    assert closing_dates(session, row) == ["2099-02-20"]
    assert row.extracted["meta"]["snapshots"] == ["b" * 64]
    llm = FakeLLM(WRONG)
    assert (extract_source(session, llm, source), llm.calls) == ("unchanged", 0)


def test_refresh_records_a_deadline_change_once(session: Session, tmp_path: Path) -> None:
    _, row = updated_page(session, tmp_path)
    # 學費那筆金額本來就抽錯，但官網的句子沒變；國籍的句子也沒變：國籍不算官網改了
    fix = {**NEW_WINDOWS, "nationality": MANUAL["nationality"]}
    assert refresh_with(session, tmp_path, (row, fix)) == 0
    # 重跑同一個檔：沒有要改的，不會多一筆
    assert refresh_with(session, tmp_path, (row, fix)) == 0

    records = session.scalars(select(Change).where(Change.scholarship_id == row.id)).all()
    assert [record.field for record in records] == ["windows"]
    assert (records[0].old_value[0]["closes_month"], records[0].new_value[0]["closes_month"]) == (6, 2)
    newest = session.scalars(select(Snapshot).where(Snapshot.content_hash == "b" * 64)).one()
    assert records[0].snapshot_id == newest.id


def test_refresh_stops_when_a_vanished_quote_is_not_handled(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, row = corrected(session, tmp_path, {
        "funding_level": {"value": "living", "evidence": [GRANT], "at": "2026-12-28"},
    })
    # 本來就不在原文的引用（例如 EACEA 目錄那句）：不是這次改版弄丟的，不用處理
    row.extracted = {**row.extracted, "degrees_evidence": "Not on this page at all."}
    page = PAGE.replace(DEADLINE, NEW_DEADLINE).replace(GRANT, "Scholars receive a stipend.")
    add_page(session, tmp_path, source, page, "b")

    # 截止日有重新給值；補助程度（人工欄位）的引用也不見了，卻沒處理
    assert refresh_with(session, tmp_path, (row, NEW_WINDOWS)) == 1
    report = capsys.readouterr().out
    assert f"funding_level：引用在新網頁找不到了，要重新給值：{GRANT}" in report
    assert "windows：" not in report and "degrees：" not in report
    assert closing_dates(session, row) == ["2099-06-15"]

    handled = {"funding_level": {"value": "living", "evidence": [], "at": "2026-12-31"}}
    assert refresh_with(session, tmp_path, (row, {**NEW_WINDOWS, **handled})) == 0


def test_refresh_is_not_fooled_by_the_old_date_reused_for_another_round(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 第一輪改期，舊日期變成第二輪：表格用的寬鬆找法會把「Round 1 … 15 January」拼起來當成還在
    quote = "Round 1 closes 15 January 2099"
    source, row = corrected(session, tmp_path, {})
    before = PAGE.replace(DEADLINE, quote)
    add_page(session, tmp_path, source, before, "b")
    row.extracted = {**row.extracted, "windows": [window(1, 15, quote)],
                     "meta": {**row.extracted["meta"], "snapshots": ["b" * 64]}}
    after = before.replace(quote, "Round 1 closes 31 March 2099, Round 2 closes 15 January 2099")
    add_page(session, tmp_path, source, after, "c")

    assert refresh_with(session, tmp_path, (row, {})) == 1
    assert f"windows：引用在新網頁找不到了，要重新給值：{quote}" in capsys.readouterr().out


def test_refresh_needs_every_live_scholarship_of_the_source(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, row = updated_page(session, tmp_path)

    def sibling(key: str, **changes: Any) -> Scholarship:
        extracted = {**row.extracted, "windows": [], **changes.pop("extracted", {})}
        other = Scholarship(name=f"Test {key}", source_id=row.source_id, key=key, extracted=extracted, **changes)
        session.add(other)
        session.flush()
        return other

    live = sibling("live")
    gone = sibling("gone", extracted={"gone": True})
    archived = sibling("archived", status=ScholarshipStatus.ARCHIVED)

    # 只給主要那一筆：之後整個來源會被當成讀過，漏掉的那筆就永遠不會更新
    assert refresh_with(session, tmp_path, (row, NEW_WINDOWS)) == 1
    report = capsys.readouterr().out
    assert f"同一個來源還有其他獎學金沒放進修正檔：{live.id}\n" in report
    assert str(gone.id) not in report and str(archived.id) not in report
    assert closing_dates(session, row) == ["2099-06-15"]

    assert refresh_with(session, tmp_path, (row, NEW_WINDOWS), (live, {})) == 0
    assert live.extracted["meta"]["snapshots"] == ["b" * 64]


def test_refresh_can_only_mark_a_page_as_read(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, row = corrected(session, tmp_path, {})
    # 官網改了和獎學金有關、但不影響任何欄位的一句
    add_page(session, tmp_path, source, PAGE.replace("</body>", "<p>Apply online.</p></body>"), "b")
    before = {key: value for key, value in row.extracted.items() if key not in ("meta", "relevance")}
    children = [c.id for c in session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id))]

    assert refresh_with(session, tmp_path, (row, {})) == 0

    assert "只標記已讀，欄位不變" in capsys.readouterr().out
    assert {key: value for key, value in row.extracted.items() if key not in ("meta", "relevance")} == before
    # 申請期連重寫都沒有：推估的下一屆才不會不見
    assert [c.id for c in session.scalars(select(Cycle).where(Cycle.scholarship_id == row.id))] == children
    assert session.scalars(select(Change).where(Change.scholarship_id == row.id)).all() == []
    llm = FakeLLM(WRONG)
    assert (extract_source(session, llm, source), llm.calls) == ("unchanged", 0)


def test_restore_undoes_a_refresh_and_only_its_own_change_records(session: Session, tmp_path: Path) -> None:
    from scripts import apply_manual

    _, row = updated_page(session, tmp_path)
    earlier = Change(scholarship_id=row.id, field="amount", old_value="1", new_value="2",
                     changed_at=datetime.now(UTC), snapshot_id=None)
    session.add(earlier)
    session.flush()

    def everything() -> list[Any]:
        session.expire_all()  # 重新從資料庫讀，不看記憶體裡的
        children = [session.scalars(select(m).where(m.scholarship_id == row.id)).all() for m in (Cycle, Change)]
        return [apply_manual.dump(row), *[[apply_manual.dump(c) for c in rows] for rows in children]]

    before = everything()
    assert refresh_with(session, tmp_path, (row, NEW_WINDOWS)) == 0
    assert len(everything()[2]) == 2

    assert apply_manual.run(session, ["--restore", str(tmp_path / "refresh-backup.json")]) == 0
    assert everything() == before
