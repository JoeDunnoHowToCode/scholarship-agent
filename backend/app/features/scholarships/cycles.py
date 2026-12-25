"""申請期（cycle）的日期計算：換算成 UTC、算出狀態、推估明年的申請期、決定要不要封存。

用法：uv run python -m app.features.scholarships.cycles（更新狀態、封存、預估下一屆，不呼叫 AI）
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.features.costs.usage import TAIPEI
from app.features.scholarships.models import Cycle, Scholarship, ScholarshipStatus
from app.features.scholarships.taiwan import closed_to_taiwan
from app.features.sources.models import Source, SourceStatus
from app.shared.db import SessionLocal

# 申請期的四種狀態：推估的、還沒開放、開放中、已截止
Status = Literal["estimated", "upcoming", "open", "closed"]

# 24 小時制的 "HH:MM"：小時 00–23，分鐘 00–59
TIME_PATTERN = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
# UTC+14（吉里巴斯）；Etc/ 開頭的時區正負號是反的，所以寫成 GMT-14
EARLIEST_ZONE = ZoneInfo("Etc/GMT-14")


def to_utc(year: int, month: int, day: int, time: str | None, timezone: str | None) -> tuple[datetime, bool]:
    """把原文的當地日期時間換成 UTC；第二個值表示時區是不是我們假設的。"""
    # 沒寫時間或寫錯，就當成當天最後一分鐘 23:59（截止日通常指當天結束前）
    match = TIME_PATTERN.fullmatch(time or "")
    hour, minute = (int(match[1]), int(match[2])) if match else (23, 59)
    # 沒寫時區或時區名稱不存在，就用全世界最早過完這一天的 UTC+14：寧可算早，也不要讓使用者以為還來得及
    try:
        zone, assumed = ZoneInfo(timezone or ""), False
    except (ZoneInfoNotFoundError, ValueError):
        zone, assumed = EARLIEST_ZONE, True
    local = datetime(year, month, day, hour, minute, tzinfo=zone)
    return local.astimezone(UTC), assumed


# 原文寫的偏移量：GMT+1、UTC −05:00、UTC+0530。負號有好幾種寫法（連字號、減號、短破折號、全形）；
# 負號後面有空格時，數字後面要是結尾或括號、逗號、分號才算：「23:59 GMT – 5 January」是在分隔日期
QUOTED_OFFSET = re.compile(
    r"(?<![a-z])(?:GMT|UTC)\s*\(?\s*"
    r"(?:(?P<plus>[+＋])\s*|[-−–‐‑－](?:(?=\d)|\s+(?=\d{1,2}\s*(?:$|[(),;]))))"
    r"(?P<hour>\d{1,2})(?::?(?P<minute>\d{2}))?(?!\d|st|nd|rd|th)",
    re.IGNORECASE,
)


def quoted_zone(evidence: str | None, timezone: str | None, year: int, month: int, day: int) -> str | None:
    """截止日要用的時區（issue #171）：原文寫了 GMT／UTC＋數字就照原文算，不用 AI 填的；沒寫就維持 AI 填的。

    例：原文 GMT+1、AI 填 Etc/GMT+1 → Etc/GMT-1（Etc/ 的正負號是反的）。
    AI 填的時區那天的偏移和原文相符時不變（例如冬天的 Europe/Paris）。
    """
    offsets = []
    for found in QUOTED_OFFSET.finditer(evidence or ""):
        minutes = int(found["hour"]) * 60 + int(found["minute"] or 0)
        offsets.append(timedelta(minutes=minutes if found["plus"] else -minutes))
    # 世界上的時區只到 UTC-12～UTC+14，超出的不是偏移量
    offsets = [offset for offset in offsets if timedelta(hours=-12) <= offset <= timedelta(hours=14)]
    if not offsets:
        return timezone
    try:
        if datetime(year, month, day, 12, tzinfo=ZoneInfo(timezone or "")).utcoffset() in offsets:
            return timezone
    except (ZoneInfoNotFoundError, ValueError):
        pass  # AI 沒填或填了不存在的時區：照原文算（日期不存在時，之後 to_utc 會再丟一次 ValueError）
    # 寫了好幾個就用最早截止的（偏移最大）；不是整點的（+5:30）沒有 Etc 時區，進位到整點：寧可算早，不要算晚
    hours = math.ceil(max(offsets) / timedelta(hours=1))
    return f"Etc/GMT{-hours:+d}"


def next_year(month: int, day: int, today: date) -> int:
    """原文只寫月日時（ADR-110），取今天以後（含今天）最近的那一天的年份。"""
    return today.year if (month, day) >= (today.month, today.day) else today.year + 1


def opens_before(month: int, day: int, closes: date) -> date | None:
    """開放日只寫月日時（issue #170），取不晚於截止日的最近一次；日期不存在（例如 2 月 30 日）回傳 None。"""
    year = closes.year if (month, day) <= (closes.month, closes.day) else closes.year - 1
    try:
        return date(year, month, day)
    except ValueError:
        return None


def cycle_status(opens_at: datetime | None, closes_at: datetime, now: datetime, *, estimated: bool) -> Status:
    """依日期算出申請期現在的狀態；系統推估的申請期一律是 estimated。"""
    if estimated:
        return "estimated"
    if now >= closes_at:
        return "closed"
    if opens_at is not None and now < opens_at:
        return "upcoming"
    return "open"


# 四位數年份，後面可以接「/」或「-」加兩位數年份（例如 2026/27）
YEAR_PATTERN = re.compile(r"(?<!\d)(\d{4})(?!\d)(?:([/-])(\d{2})(?!\d))?")


def _next_year(match: re.Match[str]) -> str:
    text = str(int(match[1]) + 1)
    if match[3]:
        # 兩位數年份：補零，99 的下一年是 00
        text += match[2] + f"{(int(match[3]) + 1) % 100:02d}"
    return text


def next_intake(intake: str | None) -> str | None:
    """入學年度往後推一年（2026/27 → 2027/28）；找不到四位數年份就回傳 None。"""
    if intake is None or not YEAR_PATTERN.search(intake):
        return None
    return YEAR_PATTERN.sub(_next_year, intake)


@dataclass(frozen=True)
class Estimate:
    """推估的明年申請期；recheck_from 是開始回原網站確認真正日期的那一天。"""

    opens_at: datetime | None
    closes_at: datetime
    intake: str | None
    recheck_from: date


def _one_year_later(moment: datetime) -> datetime:
    try:
        return moment.replace(year=moment.year + 1)
    except ValueError:
        # 閏年的 2/29 明年不存在，改成 2/28
        return moment.replace(year=moment.year + 1, day=28)


def estimate_next(opens_at: datetime | None, closes_at: datetime, intake: str | None) -> Estimate:
    """猜明年的申請期：日期都加一年；開放前 30 天（沒寫開放日就截止前 90 天）開始檢查。"""
    next_opens = _one_year_later(opens_at) if opens_at is not None else None
    next_closes = _one_year_later(closes_at)
    if next_opens is not None:
        recheck = next_opens - timedelta(days=30)
    else:
        recheck = next_closes - timedelta(days=90)
    return Estimate(next_opens, next_closes, next_intake(intake), recheck.date())


def estimate_after(opens_at: datetime | None, closes_at: datetime, intake: str | None, today: date) -> Estimate:
    """預估下一屆（ADR-058）：先照 estimate_next 加一年；預估的截止日還在今天以前，就再加一年，直到截止日是今天或以後。"""
    estimate = estimate_next(opens_at, closes_at, intake)
    # 最新資料可能是好幾年前的，加一年還在過去：拿上一次的預估再加一年（入學年度也跟著加）
    while estimate.closes_at.date() < today:
        estimate = estimate_next(estimate.opens_at, estimate.closes_at, estimate.intake)
    return estimate


STALE_AFTER_DAYS = 730  # 最近一次真的截止日超過 24 個月就算資料過舊（ADR-058）


def is_stale(latest_close: datetime, today: date) -> bool:
    """最近一次真的截止日，距離今天超過 730 天就算資料過舊。"""
    # 只比日期：今天減掉截止那天，得到相隔幾天
    return (today - latest_close.date()).days > STALE_AFTER_DAYS


def should_archive(statuses: list[Status]) -> bool:
    """沒有任何申請期還能申請（開放中或即將開放）就封存；一個申請期都沒有時不封存。"""
    return bool(statuses) and not any(status in ("upcoming", "open") for status in statuses)


def opened_without_deadline(windows: list[dict[str, Any]], today: date) -> bool:
    """有沒有哪一個申請期已經開放、但官網沒寫截止日；開放超過一年的不算，那一屆早就過了。"""
    for w in windows:
        if w.get("closes_month") or not (w.get("opens_year") and w.get("opens_month") and w.get("opens_day")):
            continue
        try:
            opens = date(w["opens_year"], w["opens_month"], w["opens_day"])
        except ValueError:
            continue  # 不存在的日期（例如 2 月 30 日）
        if opens <= today <= opens + timedelta(days=365):
            return True
    return False


def no_date_reason(
    extracted: dict[str, Any], *, has_cycles: bool, reachable: bool, today: date, all_closed: bool = False
) -> str | None:
    """沒有申請期時，原因是什麼（ADR-119）：依序檢查，第一個符合的就是原因；有申請期回傳 None。
    has_cycles、all_closed 只看給申請獎學金的人的申請期：有沒有、是不是全部都截止了（自費生的不算，issue #170）。

    reachable：來源最近還抓得到。網頁上照原因寫一句話，不用假的日期繞過（總檢查 C1）。
    """
    windows = [w for w in extracted.get("windows") or [] if w.get("kind", "scholarship") == "scholarship"]
    if all_closed:
        # 舊的截止了、新的一屆已開放但沒寫截止日時，寫新的那一屆
        return "open_no_deadline" if opened_without_deadline(windows, today) else "closed"
    if has_cycles:
        return None
    if extracted.get("offered") == "no":
        return "not_offered"  # 原文寫明這一屆不提供
    if not reachable:
        return "unreachable"  # 網站最近抓不到，資料停在以前
    if extracted.get("missing_date") == "rolling":
        return "rolling"  # 官網明寫隨時可以申請，比申請方式更直接（issue #170）
    how = extracted.get("how_to_apply")
    if how in ("automatic", "after_enrolment"):
        return "no_application"  # 不用另外申請：自動給，或入學後才申請
    if opened_without_deadline(windows, today):
        return "open_no_deadline"  # 開放日到了，官網沒寫截止日（issue #170）
    if extracted.get("missing_date") == "not_announced" or any(not w.get("closes_month") for w in windows):
        return "not_announced"  # 只有開放日或「即將開放」，截止日還沒公布（隨入學一起審的也先看這條）
    if how == "with_admission":
        return "admission_date_elsewhere"  # 跟著入學申請一起審，這幾頁沒寫入學截止日
    if any(w.get("closes_month") and not w.get("closes_day") for w in windows):
        return "month_only"  # 原文只寫到月份
    if extracted.get("missing_date") == "elsewhere":
        return "elsewhere"  # 日期在別的網頁
    return "not_found"  # 抓到的網頁都沒寫截止日


# 段 9（ADR-119）：每個原因在網頁上的一句話，說「這代表什麼、你要做什麼」
NO_DATE_SENTENCES = {
    "not_offered": "官網寫明這一屆不提供這個獎學金",
    "admission_date_elsewhere": "跟著入學申請一起審，截止日就是入學申請的截止日；官網這幾頁沒寫，請看學校的入學申請頁",
    "rolling": "隨時可以申請",
    "open_no_deadline": "已開放，官網沒寫截止日",
    "closed": "這一屆已截止",
    "elsewhere": "官網說日期寫在別的網頁，請看官網",
    "not_found": "官網這幾頁都沒寫截止日，請看官網",
}


def opening_note(windows: list[dict[str, Any]]) -> str:
    """句子後面補充開放日：「（2026-11-01 開放）」；官網沒寫年份、也沒有截止日可推時只寫月日（issue #170）。"""
    dated = [w for w in windows if w.get("opens_month") and w.get("opens_day")]
    if not dated:
        return ""
    opens = max(dated, key=lambda w: bool(w.get("opens_year")))  # 有寫年份的優先
    if opens.get("opens_year"):
        return f"（{opens['opens_year']:04d}-{opens['opens_month']:02d}-{opens['opens_day']:02d} 開放）"
    return f"（{opens['opens_month']} 月 {opens['opens_day']} 日開放，官網沒寫年份）"


def no_date_sentence(reason: str | None, extracted: dict[str, Any], *, last_seen: datetime | None) -> str | None:
    """沒有申請期的原因換成給人看的一句話；last_seen 是最後一次抓到官網的時間。沒有原因回傳 None。"""
    windows = [w for w in extracted.get("windows") or [] if w.get("kind", "scholarship") == "scholarship"]
    if reason == "unreachable":
        if last_seen is None:
            return "官網最近抓不到，請直接看官網"  # 不知道最後一次抓到是哪天，不寫假的日期
        return f"官網最近抓不到，資料停在 {last_seen.astimezone(TAIPEI):%Y-%m-%d}，請直接看官網"
    if reason == "no_application":
        if extracted.get("how_to_apply") == "after_enrolment":
            return "入學後才申請，入學前沒有截止日"
        return "不用另外申請：符合條件就自動給"
    if reason == "not_announced":
        return f"下一屆的截止日還沒公布{opening_note(windows)}"
    if reason == "month_only":
        window: dict[str, Any] = next((w for w in windows if w.get("closes_month") and not w.get("closes_day")), {})
        year = f"{window['closes_year']} 年 " if window.get("closes_year") else ""
        return f"官網只寫 {year}{window.get('closes_month')} 月截止，沒寫哪一天{opening_note([window])}"
    return NO_DATE_SENTENCES.get(reason) if reason else None


def refresh(session: Session, now: datetime) -> Counter[str]:
    """更新所有申請期的狀態、封存或喚回獎學金、替封存的獎學金產生預估的下一屆（不呼叫 AI）。"""
    counts: Counter[str] = Counter()
    rows = session.scalars(select(Scholarship).options(selectinload(Scholarship.cycles))).all()
    # 總檢查 A6：來源不在每日檢查裡（被排除、停用、還沒決定的候選），它的獎學金不再更新，不該留在列表上
    outside = set(session.scalars(
        select(Scholarship.id)
        .join(Source, Source.id == Scholarship.source_id)
        .where(~((Source.status == SourceStatus.APPROVED) & Source.enabled))
    ))
    unreachable = set(session.scalars(select(Source.id).where(Source.unreachable_since.is_not(None))))
    for row in rows:
        for cycle in row.cycles:
            cycle.status = cycle_status(cycle.opens_at, cycle.closes_at, now, estimated=cycle.estimated)
            counts[cycle.status] += 1
        # ADR-119：沒有申請期的原因（有還沒截止的真的申請期就是空白），網頁照實寫出來；自費生的申請期不是獎學金的
        funded = [c for c in row.cycles if not c.estimated and c.funding != "self_funded"]
        row.no_date_reason = no_date_reason(
            row.extracted,
            has_cycles=bool(funded),
            all_closed=bool(funded) and all(c.status == "closed" for c in funded),
            reachable=row.source_id not in unreachable,
            today=now.date(),
        )
        if row.id in outside:
            # 不看申請期：一律封存、不喚回、不預估下一屆；來源重新加入後，下一次 refresh 照申請期喚回
            if row.status == ScholarshipStatus.ACTIVE:
                row.status = ScholarshipStatus.ARCHIVED
                counts["archived_source"] += 1
            continue
        if row.extracted.get("offered") == "no":
            # 原文寫明這一屆不提供（ADR-114）：封存；重抽後不再是 no、又有開放中的申請期，下面的規則照常喚回
            if row.status == ScholarshipStatus.ACTIVE:
                row.status = ScholarshipStatus.ARCHIVED
                counts["archived_not_offered"] += 1
            continue
        if closed_to_taiwan(row.nationality_scope, row.nationalities, row.extracted.get("manual")):
            # 台灣學生不能申請（issue #174）：封存、不喚回；之後可以申請了，下面的規則照申請期喚回
            if row.status == ScholarshipStatus.ACTIVE:
                row.status = ScholarshipStatus.ARCHIVED
                counts["archived_not_for_taiwan"] += 1
            continue
        statuses: list[Status] = [cast(Status, c.status) for c in row.cycles]
        if should_archive(statuses):
            if row.status == ScholarshipStatus.ACTIVE:
                row.status = ScholarshipStatus.ARCHIVED
                counts["archived"] += 1
            estimates = [c for c in row.cycles if c.estimated]
            # 還沒有預估、或預估的截止日也過了：依最近一次真的申請期重新產生（ADR-058）
            if not estimates or any(c.closes_at < now for c in estimates):
                for cycle in estimates:
                    session.delete(cycle)
                counts["estimated_new"] += add_estimates(session, row, now.date())
            latest = max((c.closes_at for c in row.cycles if not c.estimated), default=None)
            if latest is not None and is_stale(latest, now.date()):
                counts["stale"] += 1
        elif row.status == ScholarshipStatus.ARCHIVED and statuses:
            # 有開放中或即將開放的申請期：喚回；一個申請期都沒有的（例如判斷不是獎學金而封存的）維持封存
            row.status = ScholarshipStatus.ACTIVE
            counts["recalled"] += 1
    return counts


def add_estimates(session: Session, row: Scholarship, today: date) -> int:
    """依最近一屆已截止的申請期，產生下一屆的預估申請期（同一屆有好幾個截止日就各產生一筆）。
    預估往後推到今天以後；最近一次截止超過 24 個月就不預估，算資料過舊（ADR-058）。"""
    closed = [c for c in row.cycles if c.status == "closed"]
    if not closed:
        return 0
    latest = max(closed, key=lambda c: c.closes_at)
    if is_stale(latest.closes_at, today):
        return 0
    same_intake = [c for c in closed if latest.intake is not None and c.intake == latest.intake] or [latest]
    for cycle in same_intake:
        estimate = estimate_after(cycle.opens_at, cycle.closes_at, cycle.intake, today)
        session.add(
            Cycle(
                scholarship_id=row.id,
                intake=estimate.intake,
                label=cycle.label,
                opens_at=estimate.opens_at,
                closes_at=estimate.closes_at,
                timezone=cycle.timezone,
                timezone_assumed=cycle.timezone_assumed,
                nationality_scope=cycle.nationality_scope,
                nationalities=cycle.nationalities,
                funding=cycle.funding,
                status="estimated",
                estimated=True,
                recheck_from=estimate.recheck_from,
                evidence=f"依 {cycle.closes_at:%Y} 年的日期推估",  # 預估的沒有原文，改記推估的依據（ADR-058）
            )
        )
    return len(same_intake)


def main() -> None:
    with SessionLocal() as session, session.begin():
        counts = refresh(session, datetime.now(UTC))
    print(
        f"申請期：開放中 {counts['open']}、即將開放 {counts['upcoming']}、"
        f"已截止 {counts['closed']}、預估 {counts['estimated']}"
    )
    print(
        f"這次封存 {counts['archived']} 筆、喚回 {counts['recalled']} 筆、"
        f"新增預估申請期 {counts['estimated_new']} 筆；資料過舊 {counts['stale']} 筆"
    )


if __name__ == "__main__":
    main()
