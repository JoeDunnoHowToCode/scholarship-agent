"""重算已存的金額核對結果（issue #150）：不呼叫 AI。真的資料庫，交易裡跑完就復原。"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.features.scholarships import amounts
from app.features.scholarships.api import amount_items
from app.features.scholarships.models import Scholarship
from app.shared.db import SessionLocal
from scripts import recheck_amounts

WAIVED = "For these students, the tuition fee is waived."
HALF = "a 50% tuition fee waiver"


def item(evidence: str, percent: float | None = 100, value: float | None = None) -> dict[str, Any]:
    return {"value": value, "percent": percent, "currency": "EUR", "period": "total", "kind": "tuition_coverage",
            "applies_to": None, "evidence": evidence, "for_this": True}


def add(session: Session, items: list[dict[str, Any]], statuses: list[str]) -> Scholarship:
    row = Scholarship(
        name="Test recheck amounts", source_id=None, countries=["SE"], degrees=["master"],
        nationality_scope="all", nationalities=[], amount="總額 減免 100%（學費補助，待確認）",
        extracted={"amounts": items, "verification": {"nationality": "supported", "amounts": statuses, "issues": []}},
    )
    session.add(row)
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
    row = add(session, [item(WAIVED), item(HALF)], ["number_not_in_quote", "number_not_in_quote"])

    assert recheck_amounts.run(session, ["--id", str(row.id)]) == 0

    report = capsys.readouterr().out
    assert f"{row.id}\t0\tnumber_not_in_quote\tsupported\t{WAIVED}" in report
    assert f"{row.id}\t1\tnumber_not_in_quote\tnumber_not_in_quote\t{HALF}" in report  # 仍警告的也列出來給人讀
    session.refresh(row)
    assert row.extracted["verification"]["amounts"] == ["number_not_in_quote", "number_not_in_quote"]


def test_apply_backs_up_first_updates_statuses_and_text_and_restore_undoes_it(session: Session, tmp_path: Path) -> None:
    old = ["number_not_in_quote", "number_not_in_quote", "supported"]
    living = {**item("EUR 1,400 per month", percent=None, value=1400), "period": "month", "kind": "living_allowance"}
    row = add(session, [item(WAIVED), item(HALF), living], old)
    old_text = "總額 減免 100%（學費補助，待確認）；總額 減免 100%（學費補助，待確認）；每月 1,400 EUR（生活津貼）"
    row.amount = old_text
    row.extracted = {**row.extracted, "amount": old_text}
    session.flush()
    before = row.extracted
    backup = tmp_path / "backup.json"

    assert recheck_amounts.run(session, ["--id", str(row.id), "--apply", "--backup", str(backup)]) == 0

    session.refresh(row)
    assert row.extracted["verification"]["amounts"] == ["supported", "number_not_in_quote", "supported"]
    assert json.loads(backup.read_text(encoding="utf-8")) == {
        str(row.id): {"statuses": old, "extracted_amount": old_text, "amount": old_text}}
    # 兩個文字欄位跟著狀態更新：通過的那筆不再寫「待確認」
    new_text = "總額 減免 100%（學費補助）；總額 減免 100%（學費補助，待確認）；每月 1,400 EUR（生活津貼）"
    assert row.amount == new_text and row.extracted["amount"] == new_text
    # 金額本身、其他核對結果、列表的大概金額都不變
    new = {**row.extracted, "amount": old_text, "verification": {**row.extracted["verification"], "amounts": old}}
    assert new == before
    assert amounts.headline(amount_items(row.extracted)) == "每月 1,400 EUR"

    assert recheck_amounts.run(session, ["--restore", str(backup)]) == 0
    session.refresh(row)
    assert row.extracted == before and row.amount == old_text


def test_an_amount_that_used_to_pass_must_not_start_failing(session: Session, tmp_path: Path) -> None:
    # 原本通過、重算後卻不通過：結束碼非 0，而且整批都不寫
    worse = add(session, [item(HALF)], ["supported"])
    fixed = add(session, [item(WAIVED)], ["number_not_in_quote"])
    backup = tmp_path / "backup.json"

    ids = ["--id", str(worse.id), "--id", str(fixed.id)]
    assert recheck_amounts.run(session, [*ids, "--apply", "--backup", str(backup)]) == 1

    session.refresh(fixed)
    assert fixed.extracted["verification"]["amounts"] == ["number_not_in_quote"]
    assert not backup.exists()
