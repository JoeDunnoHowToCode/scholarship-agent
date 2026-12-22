"""重算已存的金額核對結果（issue #150）：不呼叫 AI。真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy.orm import Session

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
