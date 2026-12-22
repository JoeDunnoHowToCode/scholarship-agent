"""一頁有幾個獎學金就存幾筆（A1 C，ADR-108）。真的資料庫，交易裡跑完就復原。"""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.features.scholarships import api
from app.features.scholarships.extract import (
    build_extraction,
    current_prompts,
    documents,
    extract_source,
)
from app.features.scholarships.models import Scholarship, ScholarshipStatus
from app.features.scholarships.schemas import (
    AmountDraft,
    OtherScholarship,
    ScholarshipDraft,
)
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import SessionLocal
from tests.test_extract_build import DRAFT, PAGE, FakeLLM


def scholarship(source_id: int, key: str) -> Scholarship:
    return Scholarship(name=f"Test {key}", source_id=source_id, key=key, countries=["FR"], degrees=["master"],
                       nationality_scope="all", nationalities=[], extracted={})


def source_with_page(session: Session, tmp_path: Path, page: str = PAGE) -> Source:
    path = tmp_path / "page.html"
    path.write_text(page, encoding="utf-8")
    source = Source(name="Test multi page", url="https://test-multi-page.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    now = datetime.now(UTC)
    session.add(Snapshot(source_id=source.id, url=source.url, fetched_at=now, seen_at=now,
                         content_hash="8" * 64, file_path=str(path), http_status=200, etag=None, last_modified=None))
    session.flush()
    return source


def test_one_source_can_hold_several_scholarships_with_different_keys() -> None:
    # 主角的 key 固定是 main（既有資料遷移後都是 main）；同一頁其他獎學金用正規化的名稱
    session = SessionLocal()
    try:
        source = Source(name="Test multi", url="https://test-multi.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        session.add_all([scholarship(source.id, "main"), scholarship(source.id, "regionalgrant")])
        session.flush()
        session.add(scholarship(source.id, "regionalgrant"))
        with pytest.raises(IntegrityError):
            session.flush()  # 同一來源、同一個 key 只能有一筆
    finally:
        session.rollback()
        session.close()


def test_reextracting_the_page_updates_its_main_scholarship(tmp_path: Path) -> None:
    # 同一來源已經有其他獎學金時，重抽主角要更新 key=main 那一筆，不能隨便拿到第一筆
    session = SessionLocal()
    try:
        source = source_with_page(session, tmp_path)
        other = scholarship(source.id, "erasmusgrant")  # 依 (source_id, key) 索引排序時排在 main 前面
        main = scholarship(source.id, "main")
        session.add_all([other, main])
        session.flush()
        extract_source(session, FakeLLM(), source)  # type: ignore[arg-type]
        assert main.name == "Test Global Scholarship"
        assert other.name == "Test erasmusgrant"
    finally:
        session.rollback()
        session.close()


class MultiLLM(FakeLLM):
    """主角的抽取列出同一頁的其他獎學金；提示詞寫「只抽『某某』」時回傳那一個（假的 AI）。"""

    def __init__(self, others: list[str], focused_name: str | None = None) -> None:
        super().__init__(DRAFT.model_copy(update={
            "other_scholarships": [OtherScholarship(name=name, evidence=f"{name} is also offered") for name in others],
        }))
        self.focused_name = focused_name

    def extract(self, prompt: str, schema: type[Any]) -> Any:
        if schema is ScholarshipDraft:
            for name in self.draft.other_scholarships:
                if f"只抽「{name.name}」" in prompt:
                    # 頁面自己寫了這個獎學金的金額（沒有金額也沒有申請期的不會存，見下面的測試）
                    own = AmountDraft(value=600, currency="EUR", period="once", kind="other", applies_to=None,
                                      evidence=f"{name.name}: 600 EUR")
                    return DRAFT.model_copy(update={"name": self.focused_name or name.name, "amounts": [own]})
        return super().extract(prompt, schema)


def test_other_scholarships_are_kept_without_focus_extraction(tmp_path: Path) -> None:
    """2026-12-14 使用者選 4C-1（修改 ADR-108）：不再用 focus 另外花錢抽同頁其他獎學金，
    只在抽取結果保存 other_scholarships 清單（PR 3 找官網用；詳細頁改列 siblings，issue #127）；
    既有同頁獎學金原樣保留，不封存。"""
    session = SessionLocal()
    try:
        source = source_with_page(session, tmp_path)
        llm: Any = MultiLLM(["Regional Grant"])
        extract_source(session, llm, source)
        rows = {row.key: row for row in session.scalars(select(Scholarship).where(Scholarship.source_id == source.id))}
        assert sorted(rows) == ["main"]
        assert [(o["name"], o["evidence"]) for o in rows["main"].extracted["other_scholarships"]] == [
            ("Regional Grant", "Regional Grant is also offered"),
        ]
        # 既有同頁其他獎學金原樣保留，即使新版頁面的清單沒再列出也不自動封存
        existing_other = scholarship(source.id, "regionalgrant")
        session.add(existing_other)
        session.flush()
        empty_llm: Any = MultiLLM([])
        extract_source(session, empty_llm, source, force=True)
        assert existing_other.status == ScholarshipStatus.ACTIVE
    finally:
        session.rollback()
        session.close()


def test_a_source_with_several_scholarships_is_checked_once_a_day() -> None:
    # 每天的檢查以來源為單位：同一來源有好幾筆獎學金也只排一次（頻率看主角那一筆）
    from app.features.pipeline.jobs import due_source_ids, taipei_date
    from app.features.sources.models import SourceStatus

    session = SessionLocal()
    try:
        source = Source(name="Test due", url="https://test-due.example/", kind=SourceKind.UNIVERSITY,
                        status=SourceStatus.APPROVED, enabled=True)
        session.add(source)
        session.flush()
        session.add_all([scholarship(source.id, "main"), scholarship(source.id, "regionalgrant")])
        session.flush()
        assert due_source_ids(session, taipei_date()).count(source.id) == 1
    finally:
        session.rollback()
        session.close()


class FakeEmbedder:
    """假的向量模型：每段文字回傳固定的向量。"""

    model_id = "fake-embedder"

    def embed_documents(self, items: list[tuple[str, str]]) -> list[list[float]]:
        from app.features.scholarships.models import EMBEDDING_DIMENSIONS

        return [[0.1] * EMBEDDING_DIMENSIONS for _ in items]


def test_every_scholarship_of_a_source_gets_a_vector() -> None:
    # 去重（ADR-097）用獎學金的向量比對；一頁有好幾筆時每一筆都要有
    from app.features.search.index import index_scholarship

    session = SessionLocal()
    try:
        source = Source(name="Test vectors", url="https://test-vectors.example/", kind=SourceKind.UNIVERSITY)
        session.add(source)
        session.flush()
        rows = [scholarship(source.id, "main"), scholarship(source.id, "regionalgrant")]
        session.add_all(rows)
        session.flush()
        assert index_scholarship(session, FakeEmbedder(), source) == 2  # type: ignore[arg-type]
        assert all(row.embed_model == "fake-embedder" for row in rows)
    finally:
        session.rollback()
        session.close()


def test_another_scholarship_without_amounts_or_dates_on_the_page_is_not_saved(tmp_path: Path) -> None:
    # ADR-108：只列出名字、簡介或連結的外部資助管道不是同一頁的另一個獎學金；
    # 11-17 重抽後拆出來的 150 筆有 41 筆沒有金額也沒有申請期，程式擋下來
    session = SessionLocal()
    try:
        source = source_with_page(session, tmp_path)
        llm = MultiLLM(["Campus France"])
        bare = DRAFT.model_copy(update={"name": "Campus France", "amounts": [], "windows": []})
        llm.extract = lambda prompt, schema: (  # type: ignore[method-assign]
            bare if schema is ScholarshipDraft and "只抽「Campus France」" in prompt else MultiLLM.extract(llm, prompt, schema)
        )
        extract_source(session, llm, source)  # type: ignore[arg-type]
        keys = sorted(session.scalars(select(Scholarship.key).where(Scholarship.source_id == source.id)))
        assert keys == ["main"]
    finally:
        session.rollback()
        session.close()


def test_another_scholarship_on_a_catalogue_page_does_not_take_the_catalogue_nationality(tmp_path: Path) -> None:
    # ADR-053 的目錄依據只適用於 Erasmus Mundus 學程本身（主角）；同一頁拆出來的其他獎學金（例如學校的補助）
    # 沒寫國籍就是不清楚，不能借用目錄頁（11-17 依標準重新檢查發現）
    from app.features.sources.catalogue import CATALOGUE_URL

    session = SessionLocal()
    try:
        source = source_with_page(session, tmp_path)
        source.parent_id = session.scalars(select(Source.id).where(Source.url == CATALOGUE_URL)).one()
        own = AmountDraft(value=600, currency="EUR", period="once", kind="other", applies_to=None, evidence="600 EUR")
        unclear = DRAFT.model_copy(update={"name": "Regional Grant", "amounts": [own], "nationality_scope": "unclear",
                                           "nationalities": [], "nationality_evidence": None})
        unclear_llm: Any = MultiLLM(["Regional Grant"])
        unclear_llm.extract = lambda prompt, schema: (
            unclear if schema is ScholarshipDraft and "只抽「Regional Grant」" in prompt
            else MultiLLM.extract(unclear_llm, prompt, schema)
        )
        meta = {"snapshots": ["8" * 64], "prompts": current_prompts(), "model": "fake-model"}
        other_verified, other_extracted = build_extraction(
            session, unclear_llm, source, documents(session, source), meta, focus="Regional Grant",
        )
        assert other_verified.nationality_scope == "unclear"
        assert other_extracted["verification"]["nationality"] != "catalogue"
    finally:
        session.rollback()
        session.close()


def test_award_keys_match_without_generic_words() -> None:
    # 總檢查 A2：AI 這次寫「Asia top up scholarships」、下次寫「Asia scholarships」，key 相似度 0.865 沒過門檻，
    # 同一個獎學金存成兩筆。比對前去掉 scholarship、top up、grant、award 這類通用字
    from app.features.scholarships.extract import same_award

    assert same_award("asiatopupscholarships", "asiascholarships") is True
    assert same_award("centralasiatopupscholarships", "asiascholarships") is False  # 中亞和亞洲是不同的名額
    assert same_award("latinamericascholarships", "latinamericascholarship") is True


def visible_card(session: Session, source: Source, key: str, tie: str, **change: Any) -> Scholarship:
    row = scholarship(source.id, key)
    row.tie = tie
    for field, value in change.items():
        setattr(row, field, value)
    session.add(row)
    session.flush()
    return row


def new_source(session: Session, url: str) -> Source:
    source = Source(name=f"Test {url}", url=url, kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    return source


def test_programme_detail_lists_the_other_visible_cards_of_the_same_programme() -> None:
    # 同學程＝同一個來源；看不到的（重複、封存、線索卡）不列
    session = SessionLocal()
    try:
        site = new_source(session, "https://test-siblings-programme.example/")
        main = visible_card(session, site, "main", "programme")
        other = visible_card(session, site, "partialgrant", "programme", name_zh="部分獎學金")
        visible_card(session, site, "copy", "programme", duplicate_of=main.id)
        visible_card(session, site, "old", "programme", status=ScholarshipStatus.ARCHIVED)
        visible_card(session, site, "lead", "portable", off_site=True)
        visible_card(session, new_source(session, "https://test-siblings-elsewhere.example/"), "main", "programme")
        detail = api.read_scholarship(main.id, session)
        assert [(s.id, s.name, s.name_zh) for s in detail.siblings] == [(other.id, "Test partialgrant", "部分獎學金")]
    finally:
        session.rollback()
        session.close()


def test_school_detail_lists_cards_from_the_same_school_domain_up_to_20() -> None:
    # 同校＝同網域組（education.test-siblings.ac.uk 和 www.test-siblings.ac.uk 是同一所）；最多 20 張
    session = SessionLocal()
    try:
        main = visible_card(session, new_source(session, "https://education.test-siblings.ac.uk/fees"), "main", "school")
        same = [
            visible_card(session, new_source(session, f"https://www.test-siblings.ac.uk/s{n}"), "main", "school")
            for n in range(21)
        ]
        visible_card(session, new_source(session, "https://www.test-other-siblings.ac.uk/"), "main", "school")
        detail = api.read_scholarship(main.id, session)
        assert [s.id for s in detail.siblings] == [row.id for row in same[:20]]
    finally:
        session.rollback()
        session.close()


def test_portable_detail_has_no_siblings() -> None:
    # 跟人走不屬於哪一所學校或學程；決定 3：不寫「哪些學校也提到它」
    session = SessionLocal()
    try:
        site = new_source(session, "https://test-siblings-portable.example/")
        main = visible_card(session, site, "main", "portable")
        visible_card(session, site, "other", "portable")
        assert api.read_scholarship(main.id, session).siblings == []
    finally:
        session.rollback()
        session.close()


def test_opening_a_lead_card_shows_its_official_card_or_404() -> None:
    # 決定 4=A：線索卡（off_site）有代表（官網那張）就給代表的內容，前端再把網址換成代表的；沒有代表就和不存在一樣
    session = SessionLocal()
    try:
        official = visible_card(session, new_source(session, "https://test-lead-official.example/"), "main", "portable")
        lead_site = new_source(session, "https://test-lead-page.example/")
        found = visible_card(session, lead_site, "chevening", "portable", off_site=True, duplicate_of=official.id)
        alone = visible_card(session, lead_site, "aziz", "portable", off_site=True)
        assert api.read_scholarship(found.id, session).id == official.id
        with pytest.raises(HTTPException) as missing:
            api.read_scholarship(alone.id, session)
        assert missing.value.status_code == 404
    finally:
        session.rollback()
        session.close()
