"""段 9（ADR-119）：詳細頁與列表卡片拿到「申請方式」與「沒有申請期的原因」那一句話。真的資料庫，交易裡跑完就復原。"""

from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.features.scholarships.api import list_scholarships, read_scholarship, to_row
from app.features.scholarships.extract import write_children, write_columns
from app.features.scholarships.models import Scholarship
from app.features.scholarships.schemas import ScholarshipDraft
from app.features.sources.models import Source, SourceKind
from app.shared.db import SessionLocal
from tests.test_extract_build import DRAFT


def test_detail_and_card_say_how_to_apply_and_why_there_is_no_date() -> None:
    session = SessionLocal()
    try:
        row = Scholarship(
            name="Test labels", countries=["FI"], degrees=["master"], nationality_scope="excluded",
            nationalities=["FR"], how_to_apply="with_admission", no_date_reason="admission_date_elsewhere",
            extracted={"how_to_apply": "with_admission", "how_to_apply_evidence": "All applicants are considered.",
                       "verification": {"how_to_apply": "supported"}, "nationality_groups": ["EU", "EEA"]},
        )
        session.add(row)
        session.flush()
        sentence = "跟著入學申請一起審，截止日就是入學申請的截止日；官網這幾頁沒寫，請看學校的入學申請頁"
        detail = read_scholarship(row.id, session)
        assert (detail.how_to_apply, detail.how_to_apply_evidence) == ("with_admission", "All applicants are considered.")
        assert detail.no_date_text == sentence
        assert detail.nationality_groups == ["歐盟", "歐洲經濟區"]  # 「除了歐盟、歐洲經濟區」，不用自己數 30 國
        card = to_row(row, None, date(2026, 11, 21), None, datetime(2026, 11, 21, tzinfo=UTC))
        assert card.no_date_text == sentence
    finally:
        session.rollback()
        session.close()


def test_partner_countries_only_is_shown_as_everyone_except_programme_countries() -> None:
    # issue #171 第 2 條（#4803）：官網寫「只給夥伴國」，存成「排除計畫國」；群組名稱沒跟著換，
    # 頁面就變成「除了 Erasmus+ 夥伴國，其他國籍都可以」，意思相反。申請窗口的國籍走同樣的換算
    window = {
        "label": None, "intake": None, "opens_year": None, "opens_month": None, "opens_day": None,
        "closes_year": 2099, "closes_month": 1, "closes_day": 15, "closes_time": None, "timezone": None,
        "nationality_scope": "listed", "nationalities": [], "nationality_groups": ["ERASMUS_PARTNER"],
        "funding": "scholarship", "evidence": "15 January 2099",
    }
    draft = ScholarshipDraft.model_validate({
        **DRAFT.model_dump(), "windows": [window], "nationality_scope": "listed", "nationalities": [],
        "nationality_groups": ["ERASMUS_PARTNER"],
    })
    extracted = {**draft.model_dump(mode="json"), "amount": None, "verification": {"deadlines": ["supported"]}}
    session = SessionLocal()
    try:
        row = Scholarship()
        write_columns(row, draft, extracted)
        session.add(row)
        session.flush()
        write_children(session, row, draft, extracted)
        session.flush()
        detail = read_scholarship(row.id, session)
        assert (detail.nationality_scope, detail.nationality_groups) == ("excluded", ["Erasmus+ 計畫國"])
        [cycle] = detail.cycles
        for scope, countries in [(detail.nationality_scope, detail.nationalities),
                                 (cycle.nationality_scope, cycle.nationalities)]:
            codes = {country.code for country in countries}
            assert scope == "excluded" and len(codes) == 33 and "FR" in codes and "TW" not in codes
    finally:
        session.rollback()
        session.close()


def test_an_unreachable_site_says_the_day_it_was_last_reached() -> None:
    # 段 9：「資料停在哪天」是最後一次抓到官網的日子（快照），不是重抽的日子（last_verified_at）
    from app.features.sources.models import Snapshot, Source, SourceKind

    session = SessionLocal()
    try:
        source = Source(name="Test unreachable", url="https://test-unreachable.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        seen = datetime(2026, 10, 11, 3, 0, tzinfo=UTC)
        session.add(Snapshot(source_id=source.id, url=source.url, fetched_at=seen, seen_at=seen, content_hash="c" * 64,
                             file_path="/nonexistent", http_status=200, etag=None, last_modified=None))
        row = Scholarship(name="Test unreachable", countries=["FI"], degrees=["master"], nationality_scope="all",
                          nationalities=[], source_id=source.id, no_date_reason="unreachable", extracted={},
                          last_verified_at=datetime(2026, 11, 20, tzinfo=UTC))
        session.add(row)
        session.flush()
        assert read_scholarship(row.id, session).no_date_text == "官網最近抓不到，資料停在 2026-10-11，請直接看官網"
    finally:
        session.rollback()
        session.close()


def tied_card(session: Session, url: str, name: str, tie: str, off_site: bool = False, provider: str | None = None) -> Scholarship:
    """建一個來源和它的主角卡（綁在哪測試用）。"""
    source = Source(name=f"{name} programme", url=url, kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    row = Scholarship(name=name, provider=provider, countries=["FR"], degrees=["master"], nationality_scope="all",
                      nationalities=[], source_id=source.id, extracted={}, tie=tie, off_site=off_site)
    session.add(row)
    session.flush()
    return row


def test_list_hides_off_site_tie_cards_even_with_archived() -> None:
    # 決定 4=A：只在別人網頁看到、還沒找到官網的線索卡，列表一律不顯示
    session = SessionLocal()
    try:
        official = tied_card(session, "https://test-tie-official.example/", "Test tie official", "portable")
        lead = tied_card(session, "https://test-tie-lead.example/", "Test tie lead", "portable", off_site=True)
        for archived in (False, True):
            ids = {r.id for r in list_scholarships(session, archived=archived).rows}
            assert official.id in ids
            assert lead.id not in ids
    finally:
        session.rollback()
        session.close()


def test_list_filters_by_tie() -> None:
    session = SessionLocal()
    try:
        school = tied_card(session, "https://test-tie-school.example/", "Test tie school", "school")
        programme = tied_card(session, "https://test-tie-programme.example/", "Test tie programme", "programme")
        ids = {r.id for r in list_scholarships(session, tie="school").rows}
        assert school.id in ids
        assert programme.id not in ids
    finally:
        session.rollback()
        session.close()


def test_card_and_detail_say_tie_and_who_it_is_tied_to() -> None:
    # 跟人走＝提供者；綁學校＝學校（提供者）；綁學程＝學程名（來源名稱）；不確定不寫
    session = SessionLocal()
    try:
        cards = [
            tied_card(session, "https://test-owner-a.example/", "Test owner A", "portable", provider="UK Government"),
            tied_card(session, "https://test-owner-b.example/", "Test owner B", "school", provider="University of Bath"),
            tied_card(session, "https://test-owner-c.example/", "Test owner C", "programme", provider="X Consortium"),
            tied_card(session, "https://test-owner-d.example/", "Test owner D", "unclear", provider="Fulbright"),
        ]
        rows = {r.id: r for r in list_scholarships(session).rows}
        expected = [
            ("portable", "UK Government"),
            ("school", "University of Bath"),
            ("programme", "Test owner C programme"),
            ("unclear", None),
        ]
        assert [(rows[c.id].tie, rows[c.id].tie_owner) for c in cards] == expected
        assert [(d.tie, d.tie_owner) for d in (read_scholarship(c.id, session) for c in cards)] == expected
    finally:
        session.rollback()
        session.close()
