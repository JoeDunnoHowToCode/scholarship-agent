"""重算已存的學位檢查結果（issue #120）：不呼叫 AI。真的資料庫，交易裡跑完就復原。"""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.features.scholarships.models import Scholarship
from app.shared.db import SessionLocal
from scripts import recheck_degrees

EDISS = "A Bachelor’s or equivalent undergraduate degree (at least 180 ECTS) from an accredited university"

TAUGHT = "The scholarships are available to applicants applying for any of our full-time, 12-month postgraduate taught programmes."
NO_DEGREE = "Please note the below scholarships are for students starting their course in 2027/28 and are subject to change."


def add(session: Session, degrees: list[str], evidence: str, status: str) -> Scholarship:
    row = Scholarship(
        name="Test recheck degrees", source_id=None, countries=["SE"], degrees=degrees,
        nationality_scope="all", nationalities=[],
        extracted={"degrees_evidence": evidence,
                   "verification": {"nationality": "supported", "degrees": status, "issues": []}},
    )
    session.add(row)
    session.flush()
    return row


def add_with_categories(
    session: Session, categories: dict[str, tuple[list[str], str]], flagged: dict[str, list[str]]
) -> Scholarship:
    """categories：類別名稱 → (學位, 學位證據句)；flagged：抽取時存下的每一類問題。"""
    row = add(session, ["master"], "Master programme", "supported")
    row.extracted = {
        **row.extracted,
        "categories": [{"name": n, "degrees": d, "degrees_evidence": e} for n, (d, e) in categories.items()],
        "verification": {**row.extracted["verification"], "categories": flagged},
    }
    session.flush()
    return row


@pytest.fixture
def session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def test_dry_run_is_the_default_and_only_reports(session: Session, capsys: pytest.CaptureFixture[str]) -> None:
    row = add(session, ["master"], EDISS, "degree_not_in_quote")

    code = recheck_degrees.run(session, ["--id", str(row.id)])

    assert code == 0
    report = capsys.readouterr().out
    assert str(row.id) in report and "degree_not_in_quote" in report and "supported" in report and EDISS in report
    session.refresh(row)
    assert row.extracted["verification"]["degrees"] == "degree_not_in_quote"


def test_apply_backs_up_first_and_restore_undoes_it(session: Session, tmp_path: Path) -> None:
    row = add(session, ["master"], EDISS, "degree_not_in_quote")
    backup = tmp_path / "backup.json"

    assert recheck_degrees.run(session, ["--id", str(row.id), "--apply", "--backup", str(backup)]) == 0

    session.refresh(row)
    assert row.extracted["verification"]["degrees"] == "supported"
    assert row.extracted["verification"]["nationality"] == "supported"  # 其他欄位不動
    assert json.loads(backup.read_text(encoding="utf-8")) == {str(row.id): {"degrees": "degree_not_in_quote"}}

    assert recheck_degrees.run(session, ["--restore", str(backup)]) == 0
    session.refresh(row)
    assert row.extracted["verification"]["degrees"] == "degree_not_in_quote"


def test_a_row_that_used_to_pass_must_not_start_failing(session: Session, tmp_path: Path) -> None:
    # 原本通過、用新規則卻不通過：程式結束碼非 0，而且什麼都不寫
    passed = add(session, ["phd"], "Master programme in physics", "supported")
    fixed = add(session, ["master"], EDISS, "degree_not_in_quote")
    backup = tmp_path / "backup.json"

    ids = ["--id", str(passed.id), "--id", str(fixed.id)]
    assert recheck_degrees.run(session, [*ids, "--apply", "--backup", str(backup)]) != 0

    session.refresh(fixed)
    assert fixed.extracted["verification"]["degrees"] == "degree_not_in_quote"
    assert not backup.exists()


def test_category_degree_warnings_are_recomputed_and_other_warnings_stay(
    session: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # id 3554 利物浦希望大學：Great 的證據句寫 postgraduate taught（碩士），舊規則誤報；Gold 的證據句真的沒提學位
    master = "degree_not_in_quote:master"
    row = add_with_categories(
        session,
        {"Great Scholarship": (["master"], TAUGHT), "Gold Scholarship": (["master"], NO_DEGREE),
         "Sanctuary": (["master"], TAUGHT)},
        {"Great Scholarship": [master], "Gold Scholarship": [master],
         "Sanctuary": ["name_not_in_source", "quota_not_in_source", master]},
    )

    assert recheck_degrees.run(session, ["--id", str(row.id)]) == 0
    report = capsys.readouterr().out
    assert f"{row.id}\tGreat Scholarship\t{master}\t-\t{TAUGHT}" in report
    session.refresh(row)
    assert "Great Scholarship" in row.extracted["verification"]["categories"]  # 只出報告，不寫入

    assert recheck_degrees.run(session, ["--id", str(row.id), "--apply", "--backup", str(tmp_path / "b.json")]) == 0
    session.refresh(row)
    assert row.extracted["verification"] == {
        "nationality": "supported", "degrees": "supported", "issues": [],
        "categories": {"Gold Scholarship": [master], "Sanctuary": ["name_not_in_source", "quota_not_in_source"]},
    }


def test_a_category_that_gains_a_degree_warning_blocks_the_write(session: Session, tmp_path: Path) -> None:
    # 原本沒有學位警告、重算後卻多出來：算倒退，整批都不寫
    worse = add_with_categories(
        session, {"Gold Scholarship": (["master"], NO_DEGREE), "Other": (["master"], TAUGHT)}, {})
    fixed = add_with_categories(
        session, {"Great Scholarship": (["master"], TAUGHT), "Other": (["master"], TAUGHT)},
        {"Great Scholarship": ["degree_not_in_quote:master"]})
    backup = tmp_path / "backup.json"

    ids = ["--id", str(worse.id), "--id", str(fixed.id)]
    assert recheck_degrees.run(session, [*ids, "--apply", "--backup", str(backup)]) != 0

    session.refresh(fixed)
    assert fixed.extracted["verification"]["categories"] == {"Great Scholarship": ["degree_not_in_quote:master"]}
    assert not backup.exists()


def test_restore_brings_back_category_warnings_and_reads_old_backups(session: Session, tmp_path: Path) -> None:
    before = {"Great Scholarship": ["name_not_in_source", "degree_not_in_quote:master"]}
    row = add_with_categories(
        session, {"Great Scholarship": (["master"], TAUGHT), "Other": (["master"], TAUGHT)}, before)
    backup = tmp_path / "backup.json"

    assert recheck_degrees.run(session, ["--id", str(row.id), "--apply", "--backup", str(backup)]) == 0
    assert json.loads(backup.read_text(encoding="utf-8")) == {str(row.id): {"categories": before}}
    assert recheck_degrees.run(session, ["--restore", str(backup)]) == 0
    session.refresh(row)
    assert row.extracted["verification"]["categories"] == before

    # issue #120 那次的備份檔只存學位狀態的字串，也要還原得了
    backup.write_text(json.dumps({str(row.id): "degree_not_in_quote"}), encoding="utf-8")
    assert recheck_degrees.run(session, ["--restore", str(backup)]) == 0
    session.refresh(row)
    assert row.extracted["verification"]["degrees"] == "degree_not_in_quote"
    assert row.extracted["verification"]["categories"] == before


def test_report_shows_the_borrowed_sentence_for_a_single_category(
    session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    # id 4508：只有一個類別、自己沒有證據句，判斷依據是整個獎學金的句子（ADR-046）；報告要印出來才能逐筆核對
    row = add_with_categories(session, {"Solent": (["master"], "")}, {"Solent": ["degree_not_in_quote:master"]})
    row.extracted = {**row.extracted, "degrees_evidence": "Solent Postgraduate Taught International Excellence Scholarship"}
    session.flush()

    assert recheck_degrees.run(session, ["--id", str(row.id)]) == 0

    assert "degree_not_in_quote:master\t-\t（整個獎學金的）Solent Postgraduate Taught" in capsys.readouterr().out
