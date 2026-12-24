"""scholarships 資料表（ADR-018 篩選欄位＋JSONB、ADR-024、ADR-025 整數主鍵）。"""

import enum
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Select,
    String,
    Text,
    UniqueConstraint,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

# 外鍵指向 sources、snapshots：先載入它們的資料表定義，只用到這個檔案的指令（例如 dedup）才不會找不到表
from app.features.sources import models as _source_models  # noqa: F401
from app.shared.db import Base

EMBEDDING_DIMENSIONS = 1536  # gemini-embedding-2 縮成 1,536 維，低於 pgvector 索引上限 2,000（ADR-050）


class ScholarshipStatus(enum.StrEnum):
    ACTIVE = "active"  # 使用中
    ARCHIVED = "archived"  # 已封存（截止後）


def _enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    # 讓資料庫存小寫的值（yes），而不是成員名稱（YES）
    return [member.value for member in enum_cls]


class Scholarship(Base):
    __tablename__ = "scholarships"
    # 一頁有幾個獎學金就存幾筆（ADR-108）：同一個來源用 key 分開
    __table_args__ = (UniqueConstraint("source_id", "key", name="scholarships_source_id_key_key"),)

    # ADR-025：整數自動遞增的主鍵
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)  # 原文名稱
    provider: Mapped[str | None] = mapped_column(Text)
    # 篩選用欄位（ADR-018）：一筆獎學金可能有多個國家、學位、領域，所以用陣列
    countries: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    degrees: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    fields: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    coverage: Mapped[str | None] = mapped_column(Text)
    amount: Mapped[str | None] = mapped_column(Text)  # 保留原文，例如「每月 GBP 1,400」
    # 國籍資格（ADR-043）：all／listed／excluded／unclear；評分時才和使用者的國籍比對
    nationality_scope: Mapped[str] = mapped_column(String(16), server_default="unclear")
    nationalities: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    nationality_conditions: Mapped[str | None] = mapped_column(Text)
    language_requirements: Mapped[str | None] = mapped_column(Text)
    other_eligibility: Mapped[str | None] = mapped_column(Text)
    requires_admission: Mapped[bool | None]  # 是否需先錄取；不知道就留空（ADR-119 換成 how_to_apply，網頁改完再拿掉）
    # 申請方式（ADR-119）：separate／after_offer／with_admission／automatic／after_enrolment／unclear
    how_to_apply: Mapped[str | None] = mapped_column(String(16))
    # 沒有申請期時，程式判斷的原因（ADR-119，no_date.py）；有申請期是空白
    no_date_reason: Mapped[str | None] = mapped_column(String(32))
    official_url: Mapped[str | None] = mapped_column(Text)
    # 最後驗證時間（UTC）；第 3 天由驗證者寫入
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 使用者上次打開詳情頁看變更紀錄的時間（UTC）；NULL 代表還沒看過（階段 4）
    changes_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[ScholarshipStatus] = mapped_column(
        Enum(ScholarshipStatus, native_enum=False, values_callable=_enum_values, length=16),
        server_default=ScholarshipStatus.ACTIVE.value,
    )
    # 這筆獎學金的申請期（ADR-047）；列表查詢時用 selectinload 一次載入，避免 N+1
    cycles: Mapped[list["Cycle"]] = relationship(passive_deletes=True)
    # 完整抽取結果（ADR-018）。修改時要整個重新指定，不要原地改字典
    extracted: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # 去重（ADR-048）：這筆是另一筆的重複時，指向代表的那筆；代表的那筆被刪掉就改回空白
    duplicate_of: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("scholarships.id", ondelete="SET NULL")
    )
    # 用一句話搜尋獎學金用的向量（ADR-032、050）；embed_hash 是組成向量的文字的雜湊，沒變就不重算
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIMENSIONS))
    embed_model: Mapped[str | None] = mapped_column(Text)
    embed_hash: Mapped[str | None] = mapped_column(String(64))
    # 抽自哪個來源；重跑時用（來源, key）找到同一筆更新（冪等）。跨來源合併是第 4 天的去重
    source_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sources.id"))
    # 同一來源裡的哪一個獎學金（ADR-108）：頁面的主角固定是 main，同一頁的其他獎學金是正規化的名稱
    key: Mapped[str] = mapped_column(Text, server_default="main")
    # 綁在哪（issue #108，scope.py）：portable 跟人走／school 綁學校／programme 綁學程／unclear 不確定；空白＝還沒判斷
    tie: Mapped[str | None] = mapped_column(String(16))
    # 線索卡：在別人的網頁（不是主辦單位官網）看到的卡；之後列表不顯示，等官網那筆出現（決定 4）
    off_site: Mapped[bool] = mapped_column(server_default=text("false"))


MAIN_KEY = "main"


def main_of(source_id: int) -> Select[tuple[Scholarship]]:
    """這個來源的主角那一筆（ADR-108）：一頁有好幾個獎學金時，頁面本身介紹的那一個。"""
    return select(Scholarship).where(Scholarship.source_id == source_id, Scholarship.key == MAIN_KEY)


class ScholarshipCategory(Base):
    """名額類別（ADR-040）：一個獎學金至少一筆，例如教育部的「北歐國家」。"""

    __tablename__ = "scholarship_categories"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    # 刪掉獎學金時，資料庫一起刪掉它的類別
    scholarship_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("scholarships.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(Text)
    quota: Mapped[int | None]  # 名額（ADR-036 D）；原文沒寫就留空
    degrees: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    countries: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    amount: Mapped[str | None] = mapped_column(Text)
    eligibility: Mapped[str | None] = mapped_column(Text)
    # 學位的附加條件（ADR-046），例如「碩士限藝術學群」；評分時有條件的學位算待確認
    degree_conditions: Mapped[str | None] = mapped_column(Text)


class Requirement(Base):
    """申請要交的一份文件（文件清單）。"""

    __tablename__ = "requirements"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    scholarship_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("scholarships.id", ondelete="CASCADE")
    )
    # 空白代表所有類別都要交
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("scholarship_categories.id", ondelete="CASCADE")
    )
    doc_type: Mapped[str] = mapped_column(String(32))  # 代號見 schemas.py 的 DocType
    details: Mapped[str | None] = mapped_column(Text)
    required: Mapped[bool | None]
    count: Mapped[int | None]
    evidence: Mapped[str | None] = mapped_column(Text)  # 原文出處（逐字引用）


# 截止日核對通過，只有開放日的年份是程式推算的（issue #170）
OPENS_YEAR_INFERRED = "opens_year_inferred"


class Cycle(Base):
    """申請期（ADR-047）：某一屆、某一群申請人的開放日與截止日。"""

    __tablename__ = "cycles"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    scholarship_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("scholarships.id", ondelete="CASCADE")
    )
    intake: Mapped[str | None] = mapped_column(Text)  # 入學年度，例如 2027/28
    label: Mapped[str | None] = mapped_column(Text)  # 原文的說明，例如 Partner countries
    # 時間都以 UTC 存，原始時區另外記（AGENTS.md 程式規範）
    opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str | None] = mapped_column(Text)  # 原文的時區（IANA 名稱）
    timezone_assumed: Mapped[bool] = mapped_column(server_default=text("false"))
    # 適用對象：國籍範圍沿用 ADR-043；申請類型：scholarship／self_funded／any
    nationality_scope: Mapped[str] = mapped_column(String(16), server_default="all")
    nationalities: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    funding: Mapped[str] = mapped_column(String(16), server_default="any")
    status: Mapped[str] = mapped_column(String(16))  # estimated／upcoming／open／closed
    estimated: Mapped[bool] = mapped_column(server_default=text("false"))  # 程式預估的下一屆
    recheck_from: Mapped[date | None] = mapped_column(Date)  # 預估的申請期從哪天開始每週檢查官網
    evidence: Mapped[str | None] = mapped_column(Text)
    # 這個截止日的驗證結果（ADR-008）：supported 以外都算待確認；預估的申請期是空白
    verification: Mapped[str | None] = mapped_column(String(32))

    @property
    def deadline_checked(self) -> bool:
        """截止日有沒有核對通過；只有開放日的年份是推算的，截止日仍算通過。"""
        return self.verification in ("supported", OPENS_YEAR_INFERRED)


class Change(Base):
    """變更紀錄（ADR-020）：重要欄位的舊值與新值，和覆寫在同一個交易裡寫入。"""

    __tablename__ = "changes"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    scholarship_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("scholarships.id", ondelete="CASCADE")
    )
    field: Mapped[str] = mapped_column(Text)
    old_value: Mapped[Any] = mapped_column(JSONB)
    new_value: Mapped[Any] = mapped_column(JSONB)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # 這次抽取用到的最新一份快照
    snapshot_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("snapshots.id", ondelete="SET NULL")
    )
