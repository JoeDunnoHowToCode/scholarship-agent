"""把公開的獎學金資料同步到雲端資料庫（issue #178、ADR-170）：Mac 是唯一的真實資料庫，雲端只有公開、唯讀的一份。

流程：把本機要送的列用 COPY 倒進雲端的暫存表 → 和雲端現有的比 → 在同一個交易裡新增、更新、刪除。
沒變的列不重寫（全部刪掉重寫會讓資料庫膨脹）；中途失敗整批復原，訪客看不到換到一半的資料。
"""

from dataclasses import dataclass, field

from psycopg import Connection as PsycopgConnection
from sqlalchemy import Connection, Engine, text
from sqlalchemy.orm import Session

from app.features.scholarships.api import NOTIFIED_FIELDS, visible_count


class PublishError(Exception):
    """同步沒有做。訊息會寫進每日報告，不可以有連線網址。"""


@dataclass(frozen=True)
class TableDiff:
    name: str
    local: int
    cloud: int
    added: int
    changed: int
    removed: int


@dataclass(frozen=True)
class Report:
    visible_local: int
    visible_cloud: int
    tables: list[TableDiff]


@dataclass(frozen=True)
class Rule:
    """一張表怎麼送。

    send 照原樣送；clear 不送，雲端是空的；fixed 也不送真的值，但雲端規定不能空，所以放固定內容（SQL 寫法）。
    rows 是從哪些列挑（FROM 開始的 SQL）；unique 是內容不能重複的文字欄位。
    """

    send: tuple[str, ...]
    clear: tuple[str, ...] = ()
    fixed: dict[str, str] = field(default_factory=dict)
    rows: str = ""
    distinct: str = ""
    unique: str | None = None


# 允許清單：沒寫在 send 裡的一律不送。順序是「被指向的表在前」，新增照這個順序、刪除反過來。
# 新增資料表或欄位時，tests/test_publish_cloud_db.py 會失敗，提醒你決定要不要送。
SENT: dict[str, Rule] = {
    "sources": Rule(
        send=(
            "id", "name", "parent_id", "url", "kind", "country", "fetch_method", "follow_pagination", "picked_urls",
            "picked_at", "page_zero_is_first", "last_page_count", "check_interval_hours", "enabled", "discovery",
            "status", "retry_on", "last_checked_at", "fail_days", "last_failed_on", "unreachable_since", "created_at",
            "decided_at", "empty_extractions", "disabled_at",
        ),
        clear=("last_error", "review_note", "manual_reason", "agent_run_id"),  # 內部備註
        unique="url",
    ),
    # 網頁只需要「官網最後一次抓得到的時間」，而且只有寫著官網抓不到的那幾張卡才用到：每個來源送最新的一列
    "snapshots": Rule(
        send=("id", "source_id", "seen_at"),
        clear=("etag", "last_modified"),
        fixed={"url": "''", "fetched_at": "seen_at", "content_hash": "''", "file_path": "''", "http_status": "0"},
        distinct="DISTINCT ON (source_id)",
        rows="""FROM snapshots WHERE seen_at IS NOT NULL AND source_id IN (
                    SELECT source_id FROM scholarships WHERE no_date_reason = 'unreachable'
                ) ORDER BY source_id, seen_at DESC, id""",
    ),
    "scholarships": Rule(
        send=(
            "id", "name", "provider", "countries", "degrees", "fields", "coverage", "amount", "nationality_scope",
            "nationalities", "nationality_conditions", "language_requirements", "other_eligibility",
            "requires_admission", "how_to_apply", "no_date_reason", "official_url", "last_verified_at", "status",
            "extracted", "duplicate_of", "source_id", "key", "tie", "off_site",
        ),
        clear=("changes_seen_at", "embedding", "embed_model", "embed_hash"),  # 使用者看過沒；雲端沒有語意搜尋
        unique="key",
    ),
    "scholarship_categories": Rule(send=(
        "id", "scholarship_id", "name", "quota", "degrees", "countries", "amount", "eligibility", "degree_conditions",
    )),
    "cycles": Rule(send=(
        "id", "scholarship_id", "intake", "label", "opens_at", "closes_at", "timezone", "timezone_assumed",
        "nationality_scope", "nationalities", "funding", "status", "estimated", "recheck_from", "evidence",
        "verification",
    )),
    "requirements": Rule(send=(
        "id", "scholarship_id", "category_id", "doc_type", "details", "required", "count", "evidence",
    )),
    "changes": Rule(
        send=("id", "scholarship_id", "field", "old_value", "new_value", "changed_at"),
        clear=("snapshot_id",),
        # 詳細頁的「變更紀錄」只顯示這幾個欄位；其他的是內部紀錄
        rows=f"FROM changes WHERE field IN ({', '.join(repr(name) for name in NOTIFIED_FIELDS)})",
    ),
}

# 個人資料與內部紀錄：雲端只有空表（search_misses 是訪客在雲端寫的，方向相反）
NOT_SENT = (
    "agent_runs", "agent_steps", "app_settings", "breakers", "chunks", "events", "llm_calls", "matches", "profiles",
    "runs", "search_misses", "universities", "users",
)


def publish(local: Engine, cloud: Engine, *, apply: bool, force: bool = False) -> Report:
    """回傳每張表的差異；apply=False 只比較，不寫入。"""
    # REPEATABLE READ：從頭到尾讀到同一個時間點的本機資料，各張表才對得起來
    with (
        local.connect().execution_options(isolation_level="REPEATABLE READ") as source,
        cloud.connect() as target,
        target.begin() as transaction,
    ):
        counts = {connection: visible(connection) for connection in (source, target)}
        report = Report(counts[source], counts[target], [load(source, target, name) for name in SENT])
        if apply:
            write(target)
        else:
            transaction.rollback()
    return report


def visible(connection: Connection) -> int:
    with Session(connection, join_transaction_mode="create_savepoint") as session:
        return visible_count(session)


def quoted(columns: tuple[str, ...], prefix: str = "") -> str:
    return ", ".join(f'{prefix}"{column}"' for column in columns)


def written(name: str) -> tuple[str, ...]:
    return (*SENT[name].send, *SENT[name].fixed)


def driver(connection: Connection) -> PsycopgConnection:
    raw = connection.connection.driver_connection
    assert isinstance(raw, PsycopgConnection)
    return raw


def load(source: Connection, target: Connection, name: str) -> TableDiff:
    """把這張表要送的列倒進雲端的暫存表 new_<表名>（交易結束就消失），並算出和現有資料的差異。"""
    rule, columns = SENT[name], quoted(written(name))
    target.execute(text(f"CREATE TEMP TABLE new_{name} ON COMMIT DROP AS SELECT {columns} FROM {name} WITH NO DATA"))
    values = ", ".join([quoted(rule.send), *(f'{value} AS "{column}"' for column, value in rule.fixed.items())])
    query = f"COPY (SELECT {rule.distinct} {values} {rule.rows or f'FROM {name}'}) TO STDOUT"
    with (
        driver(source).cursor().copy(query.encode()) as reading,
        driver(target).cursor().copy(f"COPY new_{name} FROM STDIN".encode()) as writing,
    ):
        for block in reading:
            writing.write(block)
    row = target.execute(text(f"""
        SELECT count(new.id) AS local, count(old.id) AS cloud,
               count(*) FILTER (WHERE old.id IS NULL) AS added,
               count(*) FILTER (WHERE old.id = new.id AND {differs(name)}) AS changed,
               count(*) FILTER (WHERE new.id IS NULL) AS removed
        FROM new_{name} AS new FULL JOIN {name} AS old ON old.id = new.id
    """)).one()
    return TableDiff(name, **row._mapping)


def differs(name: str) -> str:
    columns = written(name)
    return f"({quoted(columns, 'old.')}) IS DISTINCT FROM ({quoted(columns, 'new.')})"


def write(target: Connection) -> None:
    for name, rule in SENT.items():
        columns = written(name)
        if rule.unique:
            # 兩列互換網址時，先改的那一列會和還沒改的撞到：要換掉的先改成暫時的名字
            target.execute(text(f"""
                UPDATE {name} AS old SET "{rule.unique}" = 'moving:' || old.id
                WHERE NOT EXISTS (
                    SELECT 1 FROM new_{name} AS new WHERE new.id = old.id AND new."{rule.unique}" = old."{rule.unique}"
                )
            """))
        # 先新增再更新：更新後的 duplicate_of 可能指向這次才新增的那一筆
        target.execute(text(f"""
            INSERT INTO {name} ({quoted(columns)})
            SELECT {quoted(columns)} FROM new_{name} AS new
            WHERE NOT EXISTS (SELECT 1 FROM {name} AS old WHERE old.id = new.id)
        """))
        target.execute(text(f"""
            UPDATE {name} AS old SET {', '.join(f'"{c}" = new."{c}"' for c in columns)}
            FROM new_{name} AS new WHERE old.id = new.id AND {differs(name)}
        """))
    for name in reversed(SENT):
        target.execute(text(f"DELETE FROM {name} AS old WHERE NOT EXISTS (SELECT 1 FROM new_{name} AS new WHERE new.id = old.id)"))
