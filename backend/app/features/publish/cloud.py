"""把公開的獎學金資料同步到雲端資料庫（issue #178、ADR-170）：Mac 是唯一的真實資料庫，雲端只有公開、唯讀的一份。

流程：把本機要送的列用 COPY 倒進雲端的暫存表 → 和雲端現有的比 → 在同一個交易裡新增、更新、刪除。
沒變的列不重寫（全部刪掉重寫會讓資料庫膨脹）；中途失敗整批復原，訪客看不到換到一半的資料。
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import psycopg
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import Connection, Engine, NullPool, create_engine, delete, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.features.scholarships.api import NOTIFIED_FIELDS, visible_count
from app.features.search_misses.models import SearchMiss
from app.features.search_misses.service import drop_oldest, merge_miss
from app.shared.settings import ENV_FILE, psycopg_url

# 雲端資料庫的連線網址另外放一個檔：backend/.env 有不認得的欄位時，背景工作會全部停掉
CLOUD_ENV_FILE = ENV_FILE.with_name(".env.cloud")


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

    @property
    def too_few(self) -> bool:
        return self.visible_cloud > 0 and self.visible_local <= self.visible_cloud * KEEP_AT_LEAST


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

# 可見筆數只剩這個比例（或更少）就停：多半是本機資料出錯，不是真的少了這麼多
KEEP_AT_LEAST = 0.8


@contextmanager
def without_connection_details() -> Iterator[None]:
    """資料庫的錯誤訊息會帶主機、帳號與寫入的內容；只留錯誤種類。from None：連原本的錯誤也不印。"""
    try:
        yield
    except (SQLAlchemyError, psycopg.Error) as error:
        cause = getattr(error, "orig", None) or error
        code = getattr(cause, "sqlstate", None)
        raise PublishError(f"同步到雲端失敗：{type(error).__name__}／{type(cause).__name__}{f'（{code}）' if code else ''}") from None


def check_target(source: Connection, target: Connection) -> None:
    """寫入前確認：兩邊資料表的版本相同，而且目標真的是雲端那份。"""
    version = text("SELECT version_num FROM alembic_version")
    mine, theirs = source.scalar(version), target.scalar(version)
    if mine != theirs:
        raise PublishError(f"雲端資料表的版本是 {theirs}，本機是 {mine}：先對雲端套用遷移再同步")
    # 雲端不會有這些資料；有的話多半是連線網址填成本機的真實資料庫，照做會把它當成雲端刪改
    filled = [
        name for name in NOT_SENT
        if name != "search_misses" and target.scalar(text(f"SELECT EXISTS (SELECT 1 FROM {name})"))
    ]
    if filled:
        raise PublishError(f"目標資料庫有不該在雲端的資料（{'、'.join(filled)}）：請確認連線網址是不是雲端的")


def publish(local: Engine, cloud: Engine, *, apply: bool, force: bool = False) -> Report:
    """回傳每張表的差異；apply=False 只比較，不寫入；force=True 才能跳過筆數保護。"""
    # REPEATABLE READ：從頭到尾讀到同一個時間點的本機資料，各張表才對得起來
    with (
        without_connection_details(),
        local.connect().execution_options(isolation_level="REPEATABLE READ") as source,
        cloud.connect() as target,
        target.begin() as transaction,
    ):
        check_target(source, target)
        counts = {connection: visible(connection) for connection in (source, target)}
        report = Report(counts[source], counts[target], [load(source, target, name) for name in SENT])
        if apply:
            if report.too_few and not force:
                raise PublishError(
                    f"訪客看得到的獎學金從 {report.visible_cloud} 筆變成 {report.visible_local} 筆，少了兩成以上，先不同步；"
                    "確認沒問題後，用 publish_cloud.py --apply --force"
                )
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


def driver(connection: Connection) -> psycopg.Connection:
    raw = connection.connection.driver_connection
    assert isinstance(raw, psycopg.Connection)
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


def carry_back_misses(local: Engine, cloud: Engine) -> int:
    """訪客在雲端搜不到的字帶回 Mac 的紀錄頁，雲端清空；回傳幾個字。
    先存好 Mac 再清雲端：中間斷線時下次會再讀到同一批，merge_miss 認得出來，不會重複加。"""
    with without_connection_details(), Session(local) as mine, Session(cloud) as theirs:
        # with_for_update：清空之前先鎖住這些列，這段時間有人搜同一個字，會等清空後記成新的一列
        found = theirs.scalars(select(SearchMiss).with_for_update()).all()
        for word in found:
            merge_miss(mine, word)
        drop_oldest(mine)
        mine.commit()
        theirs.execute(delete(SearchMiss).where(SearchMiss.id.in_([word.id for word in found])))
        theirs.commit()
        return len(found)


class CloudSettings(BaseSettings):
    """只讀 .env.cloud 的這一個值；檔案裡的其他值不管。"""

    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    cloud_database_direct_url: SecretStr | None = None


def cloud_engine() -> Engine | None:
    """雲端資料庫；沒有設定（沒有 .env.cloud）回傳 None。"""
    url = CloudSettings(_env_file=CLOUD_ENV_FILE).cloud_database_direct_url
    if url is None:
        return None
    try:
        # connect_timeout：連不上就快點放棄，不拖住每日報告
        return create_engine(psycopg_url(url.get_secret_value()), poolclass=NullPool, connect_args={"connect_timeout": 15})
    except (SQLAlchemyError, ValueError):
        raise PublishError(".env.cloud 的 CLOUD_DATABASE_DIRECT_URL 格式不對") from None


def sync(local: Engine) -> str | None:
    """每日檢查收尾後的同步：送公開資料、帶回搜不到的字。回傳結果的一句話；沒有設定雲端回傳 None。"""
    cloud = cloud_engine()
    if cloud is None:
        return None
    report = publish(local, cloud, apply=True)
    try:
        words = f"帶回 {carry_back_misses(local, cloud)} 個搜不到的字"
    except PublishError as error:
        words = f"搜不到的字這次沒帶回（{error}）"  # 網站已經更新好了；字還留在雲端，下次再帶
    written_rows = sum(table.added + table.changed + table.removed for table in report.tables)
    return f"雲端網站已更新：訪客看得到 {report.visible_local} 筆，動了 {written_rows} 列，{words}"
