"""列表只從資料庫讀需要的欄位（issue #178）：雲端資料庫每月流量有限。真的資料庫，交易裡跑完就復原。"""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.features.auth.deps import AuthUser
from app.features.scholarships.api import list_scholarships, read_scholarship
from app.features.scholarships.models import Scholarship
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal, engine

OWNER = AuthUser(id=1, email="owner@example.com", role="admin")
NOISE = "x" * 200_000  # 列表用不到的內容


@pytest.fixture
def session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session
        session.rollback()


def add(session: Session, extracted: dict[str, Any], **fields: Any) -> Scholarship:
    source = Source(name="Test slim", url=f"https://test-slim-{uuid4()}.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    row = Scholarship(**{"name": "Test slim", "source_id": source.id, "nationality_scope": "all",
                         "extracted": extracted, **fields})
    session.add(row)
    session.flush()
    return row


@pytest.fixture
def received() -> Iterator[list[int]]:
    """每次查詢從資料庫收到幾 bytes。"""
    sizes: list[int] = []

    def measure(_conn: Any, cursor: Any, *_: Any) -> None:
        result = cursor.pgresult
        sizes.append(sum(len(result.get_value(i, j) or b"") for i in range(result.ntuples) for j in range(result.nfields)))

    event.listen(engine, "after_cursor_execute", measure)
    yield sizes
    event.remove(engine, "after_cursor_execute", measure)


@pytest.mark.parametrize("user", [None, OWNER])
def test_cards_keep_every_sentence_that_comes_from_the_extraction(session: Session, user: AuthUser | None) -> None:
    window = {"opens_year": 2026, "opens_month": 11, "opens_day": 3, "closes_year": 2027, "closes_month": 2, "closes_day": None}
    money = {"kind": "living_allowance", "value": 1400, "currency": "EUR", "period": "month", "evidence": "EUR 1,400"}
    cases: list[tuple[dict[str, Any], dict[str, Any], str | None, str | None, str | None]] = [
        # 抽取結果、其他欄位 → 沒有日期的說明、金額、類型
        ({}, {}, None, None, None),
        ({"windows": [window]}, {"no_date_reason": "month_only"},
         "官網只寫 2027 年 2 月截止，沒寫哪一天（2026-11-03 開放）", None, None),
        ({"windows": [{**window, "kind": "document"}, {"opens_month": 5, "opens_day": 1}]}, {"no_date_reason": "not_announced"},
         "下一屆的截止日還沒公布（5 月 1 日開放，官網沒寫年份）", None, None),
        ({"how_to_apply": "after_enrolment"}, {"no_date_reason": "no_application"}, "入學後才申請，入學前沒有截止日", None, None),
        ({"windows": [window]}, {"no_date_reason": "rolling"}, "隨時可以申請", None, None),
        # 核對狀態和金額照順序對應；不是這個獎學金的錢不算
        ({"amounts": [{**money, "value": 9}, {**money, "value": 8, "for_this": False}, money],
          "verification": {"amounts": ["quote_not_found", "supported", "supported"], "degrees": "supported"}},
         {}, None, "每月 1,400 EUR", None),
        # 只給歐盟的錢排在最後，百分比先顯示
        ({"amounts": [{**money, "applies_to": "EU students"}, {**money, "kind": "tuition_coverage", "value": None, "percent": 50}],
          "verification": {"amounts": ["supported", "supported"]}}, {}, None, "學費減免 50%", None),
        ({"manual": {"award_type": {"value": "discount", "evidence": ["q"], "at": "2026-12-20"}}}, {}, None, None, "discount"),
        ({"manual": {"award_type": {"value": "something else"}}}, {}, None, None, None),
    ]
    rows = [add(session, extracted, **fields) for extracted, fields, *_ in cases]
    lost = add(session, {}, no_date_reason="unreachable")
    seen = datetime(2026, 12, 1, 4, tzinfo=UTC)
    session.add(Snapshot(source_id=lost.source_id, url="https://test-slim.example/", fetched_at=seen, seen_at=seen,
                         content_hash="x", file_path="x", http_status=200))
    session.flush()

    cards = {card.id: card for card in list_scholarships(session, user=user).rows}

    shown = [(cards[r.id].no_date_text, cards[r.id].amount_headline, cards[r.id].award_type) for r in rows]
    assert shown == [tuple(expected) for _, _, *expected in cases]
    assert cards[lost.id].no_date_text == "官網最近抓不到，資料停在 2026-12-01，請直接看官網"


def test_list_does_not_download_what_the_cards_do_not_show(session: Session, received: list[int]) -> None:
    quote = {"value": True, "evidence": [NOISE]}
    row = add(session, {
        "requirements": NOISE, "summary": [{"text": NOISE}], "manual": {"summary": quote},
        "windows": [{"evidence": NOISE}],  # 有申請期、或原因用不到日期時，不用讀
        "amounts": [{"kind": "other", "value": 1, "currency": "EUR", "period": "once", "applies_to": None,
                     "evidence": NOISE}],
        "verification": {"amounts": ["supported"], "windows": [NOISE]},
    }, embedding=[0.123456789] * 1536)
    row_id = row.id  # expire_all 之後再讀 row.id，會整筆重讀一次，量到的就不是 API 讀的
    session.expire_all()
    list_scholarships(session)
    # 「只看開放中」搜不到時會再查一次全站，也不能整包讀
    list_scholarships(session, q="slim", open_only=True)
    assert max(received) < len(NOISE) / 2
    session.expire_all()
    received.clear()
    read_scholarship(row_id, session)
    # 詳細頁這一筆本來就要整份讀；判斷「訪客看不看得到」的那一次不用
    assert sorted(received)[-2] < len(NOISE) / 2
