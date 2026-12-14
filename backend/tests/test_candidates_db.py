"""候選來源進出資料庫（ADR-078），在真的資料庫上跑：交易裡跑完就復原。"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.features.costs.usage import TAIPEI
from app.features.discovery.candidates import EMPTY_LIMIT, WEEKLY_DECISIONS
from app.features.discovery.intake import (
    add_candidates,
    add_weekly_digest,
    decide_candidate,
    digest_items,
    pending_candidate_ids,
    review_after_extraction,
    track_extraction,
)
from app.features.discovery.tools import Submission
from app.features.notifications.models import Event
from app.features.pipeline.jobs import due_source_ids
from app.features.scholarships.models import Cycle, Scholarship
from app.features.sources.models import Discovery, Source, SourceKind, SourceStatus
from app.shared.db import SessionLocal

NOW = datetime.now(UTC)


def without_real_candidates(session: Session) -> None:
    """本機資料庫有真的候選與這 7 天的決定（每週上限 50 個）：在這個交易裡先移開，測試只看自己建的資料，跑完復原。"""
    session.execute(update(Source).where(Source.status == SourceStatus.CANDIDATE).values(enabled=False))
    session.execute(
        update(Source).where(Source.decided_at >= NOW - timedelta(days=7)).values(decided_at=NOW - timedelta(days=8))
    )


def candidate(session: Session, url: str) -> Source:
    add_candidates(session, [Submission(url, "獎學金頁")], SourceKind.UNIVERSITY, None)
    session.flush()
    source = session.scalars(select(Source).where(Source.url == url)).first()
    assert source is not None, "提交應該變成一筆候選來源"
    return source


def scholarship(session: Session, source: Source, countries: list[str], name: str = "Lund Global Scholarship") -> None:
    row = Scholarship(
        name=name, source_id=source.id, countries=countries, degrees=["master"],
        nationality_scope="all", nationalities=[], extracted={"verification": {"degrees": "supported"}},
    )
    session.add(row)
    session.flush()
    session.add(Cycle(scholarship_id=row.id, closes_at=NOW + timedelta(days=60), status="upcoming"))
    session.flush()


def test_submissions_become_candidates_once() -> None:
    session = SessionLocal()
    try:
        existing = session.scalars(select(Source.url).limit(1)).one()
        added = add_candidates(
            session, [Submission("https://test-candidate.example/s", "獎學金頁"), Submission(existing, "已經有了")],
            SourceKind.UNIVERSITY, None,
        )
        session.flush()
        assert added == 1  # 已經有的網址略過
        source = session.scalars(select(Source).where(Source.url == "https://test-candidate.example/s")).one()
        assert (source.status, source.discovery, source.kind, source.name) == (
            SourceStatus.CANDIDATE, Discovery.SEARCH, SourceKind.UNIVERSITY, "https://test-candidate.example/s",
        )
    finally:
        session.rollback()
        session.close()


def test_pending_candidates_respect_the_weekly_budget() -> None:
    session = SessionLocal()
    try:
        without_real_candidates(session)
        first = candidate(session, "https://test-a.example/s")
        second = candidate(session, "https://test-b.example/s")
        pending = pending_candidate_ids(session, NOW)
        assert first.id in pending and second.id in pending
        assert pending.index(first.id) < pending.index(second.id)  # 最舊的先
        # 這 7 天已經決定了 50 個：今天一個都不評
        for n in range(WEEKLY_DECISIONS):
            session.add(Source(
                name=f"decided {n}", url=f"https://test-decided-{n}.example/", kind=SourceKind.UNIVERSITY,
                discovery=Discovery.SEARCH, status=SourceStatus.REJECTED, decided_at=NOW - timedelta(days=1),
            ))
        session.flush()
        assert pending_candidate_ids(session, NOW) == []
    finally:
        session.rollback()
        session.close()


def test_candidates_are_approved_or_rejected_by_the_rules() -> None:
    session = SessionLocal()
    try:
        good = candidate(session, "https://test-good.example/s")
        scholarship(session, good, ["SE"])
        assert decide_candidate(session, good, NOW) == "approved"
        assert (good.status, good.enabled, good.name) == (SourceStatus.APPROVED, True, "Lund Global Scholarship")
        assert good.decided_at == NOW

        far = candidate(session, "https://test-far.example/s")
        scholarship(session, far, ["US"], name="US Scholarship")
        assert decide_candidate(session, far, NOW) == "rejected"
        assert (far.status, far.enabled, far.review_note) == (SourceStatus.REJECTED, False, "留學國家不在歐洲")

        empty = candidate(session, "https://test-empty.example/s")
        assert decide_candidate(session, empty, NOW) == "rejected"
        assert empty.review_note == "沒有抽出獎學金"

        added, rejected, _ = digest_items(session, NOW)
        assert ("Lund Global Scholarship", "https://test-good.example/s") in added
        assert ("US Scholarship", "留學國家不在歐洲") in rejected
    finally:
        session.rollback()
        session.close()


def test_agent_sources_are_disabled_after_three_empty_extractions() -> None:
    session = SessionLocal()
    try:
        source = candidate(session, "https://test-decay.example/s")
        scholarship(session, source, ["US"], name="Moved programme")  # 規則不過：算抽不到有效獎學金
        source.status = SourceStatus.APPROVED
        results = [track_extraction(session, source, NOW) for _ in range(EMPTY_LIMIT)]
        assert results == [False] * (EMPTY_LIMIT - 1) + [True]
        assert (source.enabled, source.disabled_at, source.review_note) == (
            False, NOW, f"連續 {EMPTY_LIMIT} 次抽不到有效獎學金",
        )
        _, _, disabled = digest_items(session, NOW)
        assert ("Moved programme", f"連續 {EMPTY_LIMIT} 次抽不到有效獎學金") in disabled
    finally:
        session.rollback()
        session.close()


def test_daily_flow_checks_candidates_and_reviews_them_after_extraction() -> None:
    session = SessionLocal()
    try:
        without_real_candidates(session)
        source = candidate(session, "https://test-daily.example/s")
        # 2026-12-14 使用者選 2C：候選不再自動排進每日檢查，改手動處理
        assert source.id not in due_source_ids(session, NOW.astimezone(TAIPEI).date())
        scholarship(session, source, ["FI"])
        # 抽完：候選就決定
        assert review_after_extraction(session, source, "類別 1、文件 3", NOW) == "approved"
        # 已加入的 agent 來源：內容沒變、只有無關內容變了，都不算一次抽取
        assert review_after_extraction(session, source, "unchanged", NOW) is None
        assert review_after_extraction(session, source, "noise", NOW) is None
        assert source.empty_extractions == 0
        # 種子和目錄來的來源不管
        seed = session.scalars(select(Source).where(Source.discovery != Discovery.SEARCH).limit(1)).one()
        assert review_after_extraction(session, seed, "類別 1", NOW) is None
    finally:
        session.rollback()
        session.close()


def test_weekly_digest_is_added_once_per_week() -> None:
    session = SessionLocal()
    try:
        source = candidate(session, "https://test-digest.example/s")
        scholarship(session, source, ["DK"], name="Copenhagen Scholarship")
        decide_candidate(session, source, NOW)
        session.flush()
        # 真的資料庫裡可能已經有本週的摘要（每日檢查送過）：在交易裡先移開，測完復原（和 c6bf24a 同一類）
        year, week, _ = NOW.astimezone(TAIPEI).date().isocalendar()
        session.execute(delete(Event).where(Event.dedup_key == f"discovery:{year}-W{week:02d}"))
        assert add_weekly_digest(session, NOW) is True
        assert add_weekly_digest(session, NOW) is False  # 同一週只送一次
        event = session.scalars(select(Event).where(Event.dedup_key == f"discovery:{year}-W{week:02d}")).first()
        assert event is not None
    finally:
        session.rollback()
        session.close()


def existing(session: Session, provider: str, countries: list[str], close: datetime | None) -> Scholarship:
    """一筆已經在每日檢查裡的獎學金（另一個來源）。"""
    source = Source(name=f"T existing {provider}", url=f"https://t-existing-{len(provider)}-{countries}.example/".replace(" ", ""),
                    kind=SourceKind.INSTITUTION)
    session.add(source)
    session.flush()
    row = Scholarship(name="Chevening Scholarship – Taiwan", provider=provider, source_id=source.id, countries=countries,
                      degrees=["master"], nationality_scope="all", nationalities=[], extracted={})
    session.add(row)
    session.flush()
    if close is not None:
        session.add(Cycle(scholarship_id=row.id, closes_at=close, status="upcoming"))
        session.flush()
    return row


def test_a_candidate_that_duplicates_an_existing_scholarship_is_rejected() -> None:
    # 11-09 使用者選 E＋D：抽取後比內容，和已有的獎學金重複就排除，留舊的
    session = SessionLocal()
    try:
        close = NOW + timedelta(days=60)
        old = existing(session, "Test Provider Same", ["GB"], close)
        new = candidate(session, "https://test-dup-a.example/s")
        scholarship(session, new, ["GB"], name="Test duplicate page")
        session.scalars(select(Scholarship).where(Scholarship.source_id == new.id)).one().provider = "Test Provider Same"
        session.flush()
        assert decide_candidate(session, new, NOW) == "rejected"  # 國家和截止日都相同：規則就判定重複
        assert new.review_note == f"和 #{old.id} 重複：{old.name}"
        dup = session.scalars(select(Scholarship).where(Scholarship.source_id == new.id)).one()
        assert dup.duplicate_of == old.id
    finally:
        session.rollback()
        session.close()


def test_unclear_pairs_go_to_the_ai() -> None:
    session = SessionLocal()
    try:
        old = existing(session, "Test Provider Unclear", ["GB"], None)  # 舊的沒抽到截止日：規則判斷不了
        asked: list[tuple[int, int]] = []

        def ai(first: Scholarship, second: Scholarship) -> bool:
            asked.append((first.id, second.id))
            return True

        new = candidate(session, "https://test-dup-b.example/s")
        scholarship(session, new, ["GB"], name="Test unclear page")
        session.scalars(select(Scholarship).where(Scholarship.source_id == new.id)).one().provider = "Test Provider Unclear"
        session.flush()
        assert decide_candidate(session, new, NOW, ask=ai) == "rejected"
        assert [pair[1] for pair in asked] == [old.id]  # 只問同一個提供者的那一筆
    finally:
        session.rollback()
        session.close()


def test_a_candidate_is_approved_when_any_scholarship_on_the_page_passes() -> None:
    # ADR-108：一頁有好幾筆獎學金時，候選的四條規則以獎學金為單位，任一筆通過就加入；
    # agent 加的來源重抽後也一樣，任一筆有效就不算「抽不到有效獎學金」
    session = SessionLocal()
    try:
        without_real_candidates(session)
        source = candidate(session, "https://test-multi-candidate.example/s")
        scholarship(session, source, ["US"], name="US Main Scholarship")  # 主角不過；key 是 main，依索引排在下面那筆前面
        other = Scholarship(
            name="Europe Grant", source_id=source.id, key="regionaleuropegrant", countries=["SE"], degrees=["master"],
            nationality_scope="all", nationalities=[], extracted={"verification": {"degrees": "supported"}},
        )
        session.add(other)
        session.flush()
        assert decide_candidate(session, source, NOW) == "approved"
        assert track_extraction(session, source, NOW) is False and source.empty_extractions == 0
    finally:
        session.rollback()
        session.close()


def test_a_candidate_is_not_a_duplicate_of_another_scholarship_on_its_own_page() -> None:
    # ADR-108：同一來源拆出來的多筆不互相比對（提供者一樣，AI 比對又可能說是同一個）
    session = SessionLocal()
    try:
        without_real_candidates(session)
        source = candidate(session, "https://test-sibling.example/s")
        scholarship(session, source, ["SE"], name="Test Sibling Scholarship")
        session.add(Scholarship(
            name="Test Sibling Grant", provider=None, source_id=source.id, key="testsiblinggrant", countries=["SE"],
            degrees=["master"], nationality_scope="all", nationalities=[], extracted={},
        ))
        session.execute(update(Scholarship).where(Scholarship.source_id == source.id).values(provider="Test Sibling U"))
        session.flush()
        assert decide_candidate(session, source, NOW, ask=lambda new, old: True) == "approved"
    finally:
        session.rollback()
        session.close()
