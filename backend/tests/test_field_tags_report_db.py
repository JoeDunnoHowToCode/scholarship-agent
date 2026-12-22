"""對照表報告（#134）：給人逐行檢查用。真的資料庫，外包一層交易，結束整筆回滾。"""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.features.scholarships import field_tags
from app.features.scholarships.models import Scholarship
from app.features.sources.models import Source, SourceKind
from app.shared.db import engine


@pytest.fixture
def db() -> Iterator[Session]:
    connection = engine.connect()
    outside = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outside.rollback()
        connection.close()


def test_report_lists_every_writing_with_its_tags_and_the_search_results(db: Session) -> None:
    tag = uuid4().hex
    source = Source(name=f"Report {tag}", url=f"https://report-{tag}.example/", kind=SourceKind.UNIVERSITY)
    db.add(source)
    db.flush()
    db.add(Scholarship(source_id=source.id, name=f"Report Grant {tag}", countries=["DE"], degrees=["master"],
                       fields=["AI", "Zqxology", "Research"], nationality_scope="all", nationalities=[], extracted={}))
    db.flush()

    lines = field_tags.report(db).splitlines()

    assert "| zqxology | 1 | （還沒分類） |" in lines
    assert any(line.startswith("| ai |") and line.endswith("| 人工智慧 |") for line in lines)
    assert any(line.startswith("| research |") and line.endswith("| （不分類） |") for line in lines)
    assert any(line.startswith("### 搜「AI」現在：") for line in lines)
