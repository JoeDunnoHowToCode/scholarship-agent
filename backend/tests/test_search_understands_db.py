"""搜尋看得懂國家、學位與中文領域（#112）：訪客打「德國碩士」「博士」「資工」也找得到。

真的資料庫：每個測試先加幾筆自己的獎學金，結束時整筆交易回滾，不污染資料庫；
CI 的空資料庫也能跑。比較時用「搜尋的結果」和「用篩選的結果」是否相同，不寫死筆數。
"""

from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.features.scholarships import api
from app.features.scholarships.models import Scholarship
from app.features.search_misses.models import SearchMiss
from app.features.sources.models import Source, SourceKind
from app.shared.db import SessionLocal, engine


@pytest.fixture
def db() -> Iterator[Session]:
    # 訪客搜到 0 筆時，API 會記下搜尋字並 commit（#118）。外面多包一層交易、裡面的 commit 只到 savepoint，
    # 最後整筆回滾才真的什麼都不留；只在結束時 rollback 擋不住已經 commit 的資料
    connection = engine.connect()
    outside = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outside.rollback()
        connection.close()


def add(
    session: Session, countries: list[str], degrees: list[str], fields: list[str] | None = None, name: str | None = None
) -> int:
    """加一筆測試用的獎學金，回傳 id。"""
    source = Source(name=f"Search {uuid4().hex}", url=f"https://search-{uuid4().hex}.example/", kind=SourceKind.UNIVERSITY)
    session.add(source)
    session.flush()
    row = Scholarship(
        source_id=source.id, name=name or f"Sample {uuid4().hex}", countries=countries, degrees=degrees,
        fields=fields or [], nationality_scope="all", nationalities=[], extracted={},
    )
    session.add(row)
    session.flush()
    return row.id


def ids(result: api.ScholarshipList) -> set[int]:
    return {row.id for row in result.rows}


def test_country_name_works_like_the_country_filter(db: Session) -> None:
    german = add(db, ["DE"], ["master"])
    searched = api.list_scholarships(db, q="德國")
    assert german in ids(searched)
    assert ids(searched) == ids(api.list_scholarships(db, country="DE"))
    # 回傳認出了什麼，前端用它把篩選列改成「德國」
    assert searched.understood is not None
    assert searched.understood.country == "DE"
    assert searched.understood.q == ""


@pytest.mark.parametrize("q", ["德國 碩士", "德國碩士"])
def test_country_and_degree_with_or_without_space(db: Session, q: str) -> None:
    german_master = add(db, ["DE"], ["master"])
    searched = api.list_scholarships(db, q=q)
    assert german_master in ids(searched)
    assert ids(searched) == ids(api.list_scholarships(db, country="DE", degree="master"))
    assert searched.understood is not None
    assert (searched.understood.country, searched.understood.degree, searched.understood.q) == ("DE", "master", "")


def test_phd_search_lists_only_scholarships_for_phd(db: Session) -> None:
    phd = add(db, ["FR"], ["phd"])
    searched = api.list_scholarships(db, q="博士")
    assert phd in ids(searched)
    assert all("phd" in row.degrees for row in searched.rows)


def test_chinese_field_finds_what_the_english_field_finds(db: Session) -> None:
    computing = add(db, ["NL"], ["master"], fields=["Computer Science"])
    english = ids(api.list_scholarships(db, q="computer science"))
    assert computing in english
    assert english <= ids(api.list_scholarships(db, q="資工"))


def test_taiwan_and_scholarship_words_are_ignored(db: Session) -> None:
    add(db, ["DE"], ["master"])
    add(db, ["TW"], ["master"])  # 台灣當留學國家的也有，但整個網站都是給台灣學生找的，搜「台灣」不當國家篩選
    assert ids(api.list_scholarships(db, q="台灣 德國 獎學金")) == ids(api.list_scholarships(db, q="德國"))


def test_zero_results_lists_each_condition_alone_with_its_count(db: Session) -> None:
    add(db, ["DE"], ["master"])
    searched = api.list_scholarships(db, q="德國 zzqxnothing")
    assert searched.rows == []
    alone = {(a.kind, a.value): a.count for a in searched.alternatives}
    # 「德國」單獨有結果就列出來，附筆數；關鍵字單獨也是 0 筆，就不列
    assert alone == {("country", "DE"): len(api.list_scholarships(db, country="DE").rows)}


def test_no_alternatives_when_only_one_condition(db: Session) -> None:
    assert api.list_scholarships(db, q="zzqxnothing").alternatives == []


def test_ai_search_lists_only_scholarships_tagged_ai(db: Session) -> None:
    learning = add(db, ["FR"], ["master"], fields=["Machine Learning"])
    # 兩筆都有「ai」這兩個字母，但不是人工智慧（#134：原本搜 AI 有 53 筆，大半是這種）
    sustainable = add(db, ["FR"], ["master"], fields=["Sustainability"], name="Sustainable Cities Fee Waiver")
    no_fields = add(db, ["FR"], ["master"], name="Fee Waiver")
    searched = api.list_scholarships(db, q="AI")
    assert learning in ids(searched)
    assert not {sustainable, no_fields} & ids(searched)
    # 前端用它告訴訪客「AI」被當成哪個分類
    assert searched.understood is not None
    assert searched.understood.tags == ["人工智慧"]


def test_ai_search_with_country_and_keyword_applies_all_of_them(db: Session) -> None:
    wanted = add(db, ["DE"], ["master"], fields=["AI"], name="Zqxgrant one")
    other_country = add(db, ["FR"], ["master"], fields=["AI"], name="Zqxgrant two")
    other_name = add(db, ["DE"], ["master"], fields=["AI"])
    other_field = add(db, ["DE"], ["master"], fields=["Law"], name="Zqxgrant three")
    found = ids(api.list_scholarships(db, q="AI 德國 Zqxgrant"))
    assert wanted in found
    assert not {other_country, other_name, other_field} & found


def test_field_search_puts_names_with_the_field_first(db: Session) -> None:
    plain = add(db, ["FR"], ["master"], fields=["AI"])
    named = add(db, ["FR"], ["master"], fields=["AI"], name="Artificial Intelligence Grant")
    order = [row.id for row in api.list_scholarships(db, q="AI").rows]
    assert order.index(named) < order.index(plain)  # plain 先建立，id 比較小，但名稱沒寫


def test_short_english_word_must_match_a_whole_word(db: Session) -> None:
    # 沒列在分類說法裡的縮寫也不會配到單字中間（#134）：3 個字母以內要整個字，4 個以上照舊找得到一部分
    whole = add(db, ["FR"], ["master"], name="The XQZ Grant")
    inside = add(db, ["FR"], ["master"], name="Fooxqzbar Grant")
    short = ids(api.list_scholarships(db, q="xqz"))
    assert whole in short
    assert inside not in short
    assert inside in ids(api.list_scholarships(db, q="oxqz"))


def test_zero_result_search_leaves_nothing_in_the_real_database(db: Session) -> None:
    # #137：搜不到時 record_miss() 會 commit；另一條連線看得到，就代表已經真的存進資料庫、回滾也救不回來
    sample = add(db, ["DE"], ["master"])
    word = f"zzqx{uuid4().hex}"
    assert api.list_scholarships(db, q=word).rows == []
    assert db.scalar(select(SearchMiss.count).where(SearchMiss.query == word)) == 1  # 真的走到會 commit 的那一步
    with SessionLocal() as other:
        assert other.get(Scholarship, sample) is None
        assert other.scalar(select(SearchMiss.id).where(SearchMiss.query == word)) is None
