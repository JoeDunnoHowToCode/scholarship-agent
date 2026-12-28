"""列表與詳細頁新欄位（docs/rebrand-plan.md 段 B）：英文短名、補助程度、收錄時間與短名搜尋。

使用真的資料庫，外層包交易與 savepoint，測完自動回滾不留下資料。
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.features.scholarships.api import list_scholarships, read_scholarship
from app.features.scholarships.models import Cycle, Scholarship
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


def add_card(
    session: Session,
    *,
    name: str | None = None,
    provider: str | None = None,
    fields: list[str] | None = None,
    extracted: dict[str, Any] | None = None,
    created_at: datetime | None = None,
) -> tuple[Source, Scholarship]:
    """建立一筆來源與獎學金，回傳（Source, Scholarship）。"""
    token = uuid4().hex
    source = Source(
        name=f"Card {token}",
        url=f"https://card-{token}.example/",
        kind=SourceKind.UNIVERSITY,
        **({"created_at": created_at} if created_at is not None else {}),
    )
    session.add(source)
    session.flush()
    row = Scholarship(
        source_id=source.id,
        name=name or f"Grant {token}",
        provider=provider,
        countries=["FR"],
        degrees=["master"],
        fields=fields or [],
        nationality_scope="all",
        nationalities=[],
        extracted=extracted or {},
    )
    session.add(row)
    session.flush()
    return source, row


def living_and_full_tuition() -> dict[str, Any]:
    return {
        "amounts": [
            {"value": 1400, "percent": None, "currency": "EUR", "period": "month", "kind": "living_allowance",
             "applies_to": None, "evidence": "EUR 1,400"},
            {"value": None, "percent": 100, "currency": "EUR", "period": "total", "kind": "tuition_coverage",
             "applies_to": None, "evidence": "Full waiver"},
        ],
        "verification": {"amounts": ["supported", "supported"]},
    }


def living_only() -> dict[str, Any]:
    return {
        "amounts": [
            {"value": 1400, "percent": None, "currency": "EUR", "period": "month", "kind": "living_allowance",
             "applies_to": None, "evidence": "EUR 1,400"},
        ],
        "verification": {"amounts": ["supported"]},
    }


def test_manual_funding_level_overrides_computed_in_list_and_detail(db: Session) -> None:
    _, overridden = add_card(
        db,
        extracted={
            **living_and_full_tuition(),
            "manual": {"funding_level": {"value": "living", "evidence": [], "at": "2026-12-28"}},
        },
    )
    _, computed = add_card(db, extracted=living_only())
    _, invalid_manual = add_card(
        db,
        extracted={
            **living_only(),
            "manual": {"funding_level": {"value": "not_a_level", "evidence": [], "at": "2026-12-28"}},
        },
    )
    _, empty = add_card(db, extracted={})

    cards = {card.id: card for card in list_scholarships(db).rows}
    for row, expected in (
        (overridden, "living"),
        (computed, "living"),
        (invalid_manual, "living"),
        (empty, "unknown"),
    ):
        assert cards[row.id].funding_level == expected
        assert read_scholarship(row.id, db).funding_level == expected


def test_short_name_is_returned_in_list_and_detail_without_changing_name(db: Session) -> None:
    full_name = "Erasmus Mundus Joint Master Degree in Public Health in Disasters"
    short = "Public Health in Disasters (PHID)"
    _, with_short = add_card(
        db,
        name=full_name,
        extracted={"manual": {"short_name": {"value": short, "evidence": [], "at": "2026-12-28"}}},
    )
    _, without_short = add_card(db, name="Plain Scholarship", extracted={})
    _, blank_short = add_card(
        db,
        name="Blank Short Scholarship",
        extracted={"manual": {"short_name": {"value": "   ", "evidence": [], "at": "2026-12-28"}}},
    )

    cards = {card.id: card for card in list_scholarships(db).rows}
    assert (cards[with_short.id].short_name, cards[with_short.id].name) == (short, full_name)
    detail = read_scholarship(with_short.id, db)
    assert (detail.short_name, detail.name) == (short, full_name)

    for row, expected_name in ((without_short, "Plain Scholarship"), (blank_short, "Blank Short Scholarship")):
        assert (cards[row.id].short_name, cards[row.id].name) == (None, expected_name)
        d = read_scholarship(row.id, db)
        assert (d.short_name, d.name) == (None, expected_name)


def test_list_returns_source_created_at_as_listed_at(db: Session) -> None:
    created = datetime(2026, 12, 1, 8, 30, tzinfo=UTC)
    marker = f"listedtoken{uuid4().hex[:8]}"
    source, row = add_card(db, name=f"Grant {marker}", created_at=created)

    # 無搜尋與有搜尋兩個分支都要帶出 listed_at
    for result in (list_scholarships(db), list_scholarships(db, q=marker)):
        card = next(c for c in result.rows if c.id == row.id)
        assert card.listed_at == source.created_at == created

    detail = read_scholarship(row.id, db)
    assert not hasattr(detail, "listed_at")


def test_list_query_count_does_not_grow_with_rows(db: Session) -> None:
    def add_batch(count: int) -> None:
        now = datetime.now(UTC)
        for index in range(count):
            _, row = add_card(
                db,
                extracted={
                    **living_only(),
                    "manual": {
                        "short_name": {"value": f"Short {index}", "evidence": [], "at": "2026-12-28"},
                        "funding_level": {"value": "living", "evidence": [], "at": "2026-12-28"},
                    },
                },
                created_at=now - timedelta(days=index),
            )
            db.add(Cycle(scholarship_id=row.id, closes_at=now + timedelta(days=30), status="open"))
        db.flush()

    def count_queries() -> int:
        db.expire_all()
        seen = 0

        def bump(*_: Any) -> None:
            nonlocal seen
            seen += 1

        event.listen(engine, "before_cursor_execute", bump)
        try:
            list_scholarships(db)
        finally:
            event.remove(engine, "before_cursor_execute", bump)
        return seen

    add_batch(1)
    with_one = count_queries()
    add_batch(10)
    with_eleven = count_queries()
    assert with_eleven == with_one


def test_keyword_search_matches_short_name_and_ranks_it_with_name(db: Session) -> None:
    _, provider_match = add_card(db, name="Alpha Programme", provider="Institute of QZXPHID")
    _, short_match = add_card(
        db,
        name="Erasmus Mundus Joint Master",
        provider="Consortium",
        extracted={"manual": {"short_name": {"value": "Public Health in Disasters (QZXPHID)", "evidence": [], "at": "2026-12-28"}}},
    )
    order = [card.id for card in list_scholarships(db, q="qzxphid").rows]
    assert order == [short_match.id, provider_match.id]

    # 3 字母以下的英文在短名裡也要整個字相符
    _, whole_short = add_card(
        db,
        name="Grant One",
        extracted={"manual": {"short_name": {"value": "The XQZ Programme", "evidence": [], "at": "2026-12-28"}}},
    )
    _, inside_short = add_card(
        db,
        name="Grant Two",
        extracted={"manual": {"short_name": {"value": "Fooxqzbar Programme", "evidence": [], "at": "2026-12-28"}}},
    )
    short_ids = {card.id for card in list_scholarships(db, q="xqz").rows}
    assert whole_short.id in short_ids
    assert inside_short.id not in short_ids


def test_keyword_search_without_short_name_keeps_existing_behavior(db: Session) -> None:
    _, provider_only = add_card(db, name="Alpha Award", provider="ZQXPLAIN Foundation")
    _, name_match = add_card(db, name="ZQXPLAIN Award", provider="Other Foundation")
    _, field_match = add_card(db, name="Beta Award", provider="Third Foundation", fields=["ZQXPLAIN studies"])

    order = [card.id for card in list_scholarships(db, q="zqxplain").rows]
    assert order == [name_match.id, provider_only.id, field_match.id]
