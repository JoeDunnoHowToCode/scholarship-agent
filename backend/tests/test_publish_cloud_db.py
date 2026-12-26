"""把公開資料同步到雲端（issue #178）：用兩個臨時資料庫，一個當 Mac、一個當雲端，測完就刪。"""

import os
import subprocess
import sys
import traceback
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import Engine, create_engine, inspect, select, text
from sqlalchemy.orm import Session

from app.features.matching.models import Match
from app.features.profiles.models import Profile
from app.features.publish.cloud import (
    NOT_SENT,
    SENT,
    PublishError,
    carry_back_misses,
    publish,
)
from app.features.scholarships.api import list_scholarships, read_scholarship
from app.features.scholarships.models import (
    Change,
    Cycle,
    Requirement,
    Scholarship,
    ScholarshipCategory,
)
from app.features.search_misses.models import SearchMiss
from app.features.sources.models import Snapshot, Source, SourceKind
from app.shared.db import engine

BACKEND = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 27, 4, tzinfo=UTC)


def run_sql(statement: str) -> None:
    """CREATE／DROP DATABASE 不能在交易裡跑。"""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text(statement))


@pytest.fixture(scope="module")
def template() -> Iterator[str]:
    """套用全部遷移的空資料庫；每個測試從它複製，不用重跑遷移。"""
    name = f"publish_test_{uuid4().hex[:12]}"
    run_sql(f"CREATE DATABASE {name}")
    url = engine.url.set(database=name).render_as_string(hide_password=False)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True,
                   env=os.environ | {"DATABASE_URL": url}, capture_output=True)
    yield name
    run_sql(f"DROP DATABASE {name} WITH (FORCE)")


def copy_of(template: str) -> Iterator[Engine]:
    name = f"publish_test_{uuid4().hex[:12]}"
    run_sql(f"CREATE DATABASE {name} TEMPLATE {template}")
    copied = create_engine(engine.url.set(database=name))
    yield copied
    copied.dispose()
    run_sql(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def mac(template: str) -> Iterator[Engine]:
    yield from copy_of(template)


@pytest.fixture
def cloud(template: str) -> Iterator[Engine]:
    yield from copy_of(template)


def add_scholarship(session: Session, name: str, **fields: Any) -> Scholarship:
    """一筆獎學金與它的來源；來源帶著只有自己看得懂的內部備註。"""
    source = Source(
        name=f"{name} source", url=f"https://{uuid4()}.example/", kind=SourceKind.UNIVERSITY,
        last_error="internal: timeout", review_note="internal: note", manual_reason="403",
    )
    session.add(source)
    session.flush()
    row = Scholarship(**{"name": name, "source_id": source.id, "nationality_scope": "all",
                         "extracted": {"summary": [], "note": None}, **fields})
    session.add(row)
    session.flush()
    return row


def tables(database: Engine, *names: str) -> dict[str, list[dict[str, Any]]]:
    with database.connect() as connection:
        return {
            name: [dict(row) for row in connection.execute(text(f"SELECT * FROM {name} ORDER BY id")).mappings()]
            for name in names
        }


def test_every_table_and_column_has_been_decided(template: str) -> None:
    # 新增資料表或欄位時會失敗：先決定要不要送到公開的雲端，再寫進 publish/cloud.py
    database = create_engine(engine.url.set(database=template))
    columns = {
        table: {column["name"] for column in inspect(database).get_columns(table)}
        for table in inspect(database).get_table_names() if table != "alembic_version"
    }
    database.dispose()
    assert set(SENT) | set(NOT_SENT) == set(columns)
    assert not set(SENT) & set(NOT_SENT)
    for table, rule in SENT.items():
        assert sorted([*rule.send, *rule.fixed, *rule.clear]) == sorted(columns[table]), table


def test_sends_public_data_and_nothing_personal(mac: Engine, cloud: Engine) -> None:
    with Session(mac) as session:
        row = add_scholarship(session, "Grant", embedding=[0.1] * 1536, embed_model="m", embed_hash="h",
                              changes_seen_at=NOW, countries=["DE"], amount="每月 1,400 EUR")
        category = ScholarshipCategory(scholarship_id=row.id, name="Nordic", quota=3)
        session.add(category)
        session.flush()
        gone = add_scholarship(session, "Gone", no_date_reason="unreachable")
        session.add_all([
            Cycle(scholarship_id=row.id, closes_at=NOW + timedelta(days=9), status="open", evidence="by 5 Jan"),
            Requirement(scholarship_id=row.id, category_id=category.id, doc_type="cv"),
            Change(scholarship_id=row.id, field="degrees", old_value=[], new_value=["master"], changed_at=NOW),
            Change(scholarship_id=row.id, field="amount", old_value="1", new_value="2", changed_at=NOW),
            *[Snapshot(source_id=source, url="https://internal.example/", fetched_at=NOW, seen_at=NOW - timedelta(days=days),
                       content_hash="abc", file_path="internal/path.html", http_status=200)
              for source, days in ((row.source_id, 0), (gone.source_id, 5), (gone.source_id, 2))],
            Profile(user_id=1, nationality="TW", target_degree="master", updated_at=NOW),
            Match(user_id=1, scholarship_id=row.id, category_name="Nordic", total=80, checks={}, sub_scores={},
                  profile_version=1, computed_at=NOW),
        ])
        session.commit()
        seen = [list_scholarships(session), read_scholarship(row.id, session), read_scholarship(gone.id, session)]
        ids = row.id, gone.id

    publish(mac, cloud, apply=True)

    # 訪客在雲端看到的，和本機一樣
    with Session(cloud) as session:
        assert [list_scholarships(session), *(read_scholarship(i, session) for i in ids)] == seen
        assert session.scalars(select(Change.field)).all() == ["degrees"]  # 只送會通知的欄位
    sent = tables(cloud, *SENT)
    assert [s["amount"] for s in sent["scholarships"]] == ["每月 1,400 EUR", None]
    # 不送的欄位是空的；只有「官網抓不到」的來源有快照，而且只有最後看到的時間
    for table, rule in SENT.items():
        assert {row[column] for row in sent[table] for column in rule.clear} <= {None}, table
    assert {s["last_error"] for s in sent["sources"]} == {None}
    assert [(s["seen_at"], s["url"], s["file_path"]) for s in sent["snapshots"]] == [(NOW - timedelta(days=2), "", "")]
    assert tables(cloud, *NOT_SENT) == {table: [] for table in NOT_SENT}


def test_second_run_only_touches_what_changed(mac: Engine, cloud: Engine) -> None:
    with Session(mac) as session:
        same = add_scholarship(session, "Same")
        # 指向比自己晚建的那一筆；網址互換是目錄搬家時會發生的事
        first, second = add_scholarship(session, "First"), add_scholarship(session, "Second")
        first.duplicate_of = second.id
        removed = add_scholarship(session, "Removed")
        session.commit()
        same_id, first_id, second_id, removed_id = same.id, first.id, second.id, removed.id
    publish(mac, cloud, apply=True)
    versions = text("SELECT id, xmin::text FROM scholarships ORDER BY id")
    with cloud.connect() as connection:
        before = {row.id: row.xmin for row in connection.execute(versions)}

    with Session(mac) as session:
        one, two = (session.get_one(Source, session.get_one(Scholarship, i).source_id) for i in (first_id, second_id))
        urls = one.url, two.url
        one.url = "https://moving.example/"
        session.flush()
        two.url = urls[0]
        session.flush()
        one.url = urls[1]
        session.get_one(Scholarship, second_id).name = "Second, renamed"
        session.delete(session.get_one(Scholarship, removed_id))
        session.commit()
    report = publish(mac, cloud, apply=True, force=True)  # 3 筆少 1 筆會觸發筆數保護

    diff = next(t for t in report.tables if t.name == "scholarships")
    assert (diff.local, diff.cloud, diff.added, diff.changed, diff.removed) == (3, 4, 0, 1, 1)
    with cloud.connect() as connection:
        after = {row.id: row.xmin for row in connection.execute(versions)}
    assert after.keys() == {same_id, first_id, second_id}
    assert after[same_id] == before[same_id]  # 沒變的列沒有重寫，雲端資料庫不會膨脹
    assert [s["url"] for s in tables(cloud, "sources")["sources"]] == [s["url"] for s in tables(mac, "sources")["sources"]]


def test_dry_run_reports_and_writes_nothing(mac: Engine, cloud: Engine) -> None:
    with Session(mac) as session:
        add_scholarship(session, "Grant")
        session.commit()
    report = publish(mac, cloud, apply=False)
    assert (report.visible_local, report.visible_cloud) == (1, 0)
    assert [(t.name, t.added) for t in report.tables if t.added] == [("sources", 1), ("scholarships", 1)]
    assert tables(cloud, *SENT) == {table: [] for table in SENT}


def published(mac: Engine, cloud: Engine, count: int) -> dict[str, list[dict[str, Any]]]:
    """先成功同步 count 筆；回傳雲端現在的內容，給「維持原樣」的測試比對。"""
    with Session(mac) as session:
        for number in range(count):
            add_scholarship(session, f"Grant {number}")
        session.commit()
    publish(mac, cloud, apply=True)
    return tables(cloud, *SENT)


def test_stops_when_visible_scholarships_drop_by_a_fifth(mac: Engine, cloud: Engine) -> None:
    before = published(mac, cloud, 5)
    with mac.begin() as connection:
        connection.execute(text("UPDATE scholarships SET status = 'archived' WHERE name = 'Grant 0'"))
    with pytest.raises(PublishError, match="5 筆變成 4 筆.*--force"):
        publish(mac, cloud, apply=True)
    assert tables(cloud, *SENT) == before
    assert publish(mac, cloud, apply=False).visible_local == 4  # 試跑照常列出差異
    publish(mac, cloud, apply=True, force=True)
    assert tables(cloud, "scholarships") == tables(mac, "scholarships")


def test_keeps_the_old_data_when_writing_fails_halfway(mac: Engine, cloud: Engine) -> None:
    before = published(mac, cloud, 1)
    with cloud.begin() as connection:  # 讓最後才寫的那張表寫不進去
        connection.execute(text("ALTER TABLE changes ADD CONSTRAINT broken CHECK (field = 'never')"))
    with Session(mac) as session:
        row = add_scholarship(session, "New")
        session.add(Change(scholarship_id=row.id, field="degrees", old_value=[], new_value=["phd"], changed_at=NOW))
        session.commit()
    with pytest.raises(PublishError, match="CheckViolation"):
        publish(mac, cloud, apply=True)
    assert tables(cloud, *SENT) == before


def test_stops_when_the_cloud_schema_is_another_version(mac: Engine, cloud: Engine) -> None:
    with cloud.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = 'older'"))
    with pytest.raises(PublishError, match="older"):
        publish(mac, cloud, apply=False)


def test_refuses_a_target_that_holds_personal_data(mac: Engine) -> None:
    # 連線網址填錯、指到本機的真實資料庫時，不能把它當成雲端來刪
    with Session(mac) as session:
        add_scholarship(session, "Grant")
        session.add(Profile(user_id=1, nationality="TW", target_degree="master", updated_at=NOW))
        session.commit()
    before = tables(mac, *SENT)
    with pytest.raises(PublishError, match="profiles"):
        publish(mac, mac, apply=True, force=True)
    assert tables(mac, *SENT) == before


def test_errors_never_show_the_connection_url(mac: Engine) -> None:
    secret = create_engine("postgresql+psycopg://owner:hunter2@secret-host.invalid:1/prod", connect_args={"connect_timeout": 2})
    with pytest.raises(PublishError) as caught:
        publish(mac, secret, apply=False)
    printed = "".join(traceback.format_exception(caught.value))
    assert not [word for word in ("owner", "hunter2", "secret-host", "prod") if word in printed]
    assert "OperationalError" in printed


def miss(query: str, count: int, first: int, last: int) -> SearchMiss:
    """first、last：NOW 之前幾天。"""
    return SearchMiss(query=query, count=count, first_seen_at=NOW - timedelta(days=first), last_seen_at=NOW - timedelta(days=last))


def add_misses(database: Engine, *misses: SearchMiss) -> None:
    with Session(database) as session:
        session.add_all(misses)
        session.commit()


def misses_in(database: Engine) -> list[tuple[str, int, int, int]]:
    return [
        (row["query"], row["count"], (NOW - row["first_seen_at"]).days, (NOW - row["last_seen_at"]).days)
        for row in sorted(tables(database, "search_misses")["search_misses"], key=lambda row: str(row["query"]))
    ]


def test_words_nobody_found_come_back_to_the_mac_once(mac: Engine, cloud: Engine) -> None:
    add_misses(mac, miss("iceland", 2, 9, 5))
    add_misses(cloud, miss("iceland", 3, 4, 1), miss("malta", 1, 2, 2))
    assert carry_back_misses(mac, cloud) == 2
    total = [("iceland", 5, 9, 1), ("malta", 1, 2, 2)]
    assert misses_in(mac) == total
    assert misses_in(cloud) == []
    assert carry_back_misses(mac, cloud) == 0
    assert misses_in(mac) == total
    add_misses(cloud, miss("iceland", 1, 0, 0))  # 之後又有人搜，只加新的次數
    carry_back_misses(mac, cloud)
    assert misses_in(mac) == [("iceland", 6, 9, 0), ("malta", 1, 2, 2)]


def test_words_are_not_counted_twice_when_the_cloud_was_not_cleared(mac: Engine, cloud: Engine) -> None:
    # Mac 這邊已經存好，清掉雲端之前斷線：下次會再讀到同一批
    add_misses(cloud, miss("iceland", 3, 4, 1))
    with cloud.begin() as connection:
        connection.execute(text("CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE 'offline'; END $$"))
        connection.execute(text("CREATE TRIGGER offline BEFORE DELETE ON search_misses EXECUTE FUNCTION refuse()"))
    with pytest.raises(PublishError):
        carry_back_misses(mac, cloud)
    with cloud.begin() as connection:
        connection.execute(text("DROP TRIGGER offline ON search_misses"))
    carry_back_misses(mac, cloud)
    assert misses_in(mac) == [("iceland", 3, 4, 1)]
    assert misses_in(cloud) == []
