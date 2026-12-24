"""通知判斷規則的單元測試（ADR-062、063）：截止提醒的格子、變更判斷、合併成摘要。"""

from datetime import date

from app.core.notify.base import Notification
from app.features.notifications import rules


def test_reminder_bucket_sends_the_current_bucket_once_and_skips_missed_ones() -> None:
    # 截止前 30、14、7、3、1 天各提醒一次
    assert rules.REMINDER_DAYS == (30, 14, 7, 3, 1)
    # 剛好剩 30 天：送「30 天」那格
    assert rules.reminder_bucket(30, set()) == 30
    # 剩 30 天那次電腦沒網路、沒跑到，現在剩 12 天：送「14 天」那格，不補送 30 天
    assert rules.reminder_bucket(12, set()) == 14
    # 「14 天」那格昨天送過了，今天剩 13 天：不再送，也不退回去送「30 天」
    assert rules.reminder_bucket(13, {14}) is None
    # 剩 7 天：送「7 天」那格
    assert rules.reminder_bucket(7, {30, 14}) == 7
    # 今天截止（剩 0 天）：算「1 天」那格
    assert rules.reminder_bucket(0, set()) == 1
    # 還有 31 天以上：還不用提醒；已經截止：不提醒
    assert rules.reminder_bucket(31, set()) is None
    assert rules.reminder_bucket(-1, set()) is None


def test_eligibility_and_deadline_changes_compare_normalized_values() -> None:
    # 截止日：同一個日期，只是標籤或引用換了說法（AI 重抽常這樣）：不通知
    old_windows = [
        {"label": "Partner countries", "closes_year": 2027, "closes_month": 1, "closes_day": 15,
         "evidence": "Deadline: 15 January 2027"},
    ]
    reworded = [
        {"label": "非歐盟申請人", "closes_year": 2027, "closes_month": 1, "closes_day": 15,
         "evidence": "Applications close on 15 January 2027"},
    ]
    assert rules.describe_change("windows", old_windows, reworded) is None
    # 截止日真的改了、又多了第二輪：通知，日期排序後用「、」連接
    moved = [
        {"label": "第二輪", "closes_year": 2027, "closes_month": 3, "closes_day": 1, "evidence": None},
        {"label": "第一輪", "closes_year": 2027, "closes_month": 1, "closes_day": 20, "evidence": None},
    ]
    assert rules.describe_change("windows", old_windows, moved) == "截止日：2027-01-15 → 2027-01-20、2027-03-01"
    # 年月日不齊全的截止日不算，所以這裡新的等於沒有截止日
    no_year = [{"label": None, "closes_year": None, "closes_month": 1, "closes_day": 20, "evidence": None}]
    assert rules.describe_change("windows", old_windows, no_year) is None
    # 舊的沒有截止日（新的一屆，另外通知；舊資料可能還沒有這個欄位）、新的沒抽到（多半是 AI 漏抽）：不通知
    assert rules.describe_change("windows", [], moved) is None
    assert rules.describe_change("windows", None, moved) is None
    assert rules.describe_change("windows", old_windows, []) is None

    # 國籍資格的範圍變了：用中文寫出前後
    assert rules.describe_change("nationality_scope", "all", "listed") == "國籍資格：不限國籍 → 只限列出的國家"
    # 變成「原文沒寫」：官網沒改，只是 AI 這次沒抽到（ADR-064）→ 不通知
    assert rules.describe_change("nationality_scope", "excluded", "unclear") is None
    assert rules.describe_change("nationality_scope", "listed", "listed") is None

    # 國家清單：國碼不分大小寫、不管順序；只寫有變的部分，國碼排序
    assert rules.describe_change("nationalities", ["tw", "KR"], ["KR", "TW"]) is None
    assert rules.describe_change("nationalities", ["TW", "KR"], ["TW", "JP", "DE"]) == "國籍清單：新增 DE、JP；移除 KR"
    assert rules.describe_change("nationalities", ["TW"], ["tw", "jp"]) == "國籍清單：新增 JP"
    assert rules.describe_change("nationalities", ["TW", "KR"], ["TW"]) == "國籍清單：移除 KR"
    # 有一邊是空清單（AI 有時沒把 EU 這種集合展開成國碼）：不通知
    assert rules.describe_change("nationalities", [], ["FR", "DE"]) is None
    assert rules.describe_change("nationalities", ["FR", "DE"], []) is None

    # 學位：照學士、碩士、博士的順序寫，不管原本的順序
    assert rules.describe_change("degrees", ["master"], ["phd", "master"]) == "可讀學位：碩士 → 碩士、博士"
    assert rules.describe_change("degrees", ["phd", "master"], ["master", "phd"]) is None
    # 新的是空清單（多半是 AI 漏抽）：不通知；舊的是空清單：寫「原文沒寫」
    assert rules.describe_change("degrees", ["master"], []) is None
    assert rules.describe_change("degrees", [], ["bachelor", "master"]) == "可讀學位：原文沒寫 → 學士、碩士"

    # 其他欄位（例如補助內容）不通知
    assert rules.describe_change("coverage", "學費", "學費、生活費") is None


def test_bundle_merges_more_than_five_into_a_digest_grouped_by_kind() -> None:
    breaker = Notification(kind="system", title="斷路器打開：暫停抓取網頁")
    change = Notification(
        kind="change", title="DAAD 資料變更", lines=("金額：€934 → €992",), url="https://example.org/daad"
    )
    first = Notification(
        kind="deadline", title="學程 20 剩 7 天截止", lines=("截止日：2027-01-15",), url="https://example.org/20"
    )
    new = Notification(kind="new_scholarship", title="新獎學金：Eiffel 獎學金", url="https://example.org/eiffel")
    unknown = Notification(kind="unknown", title="沒有分組的類型")
    cycle = Notification(kind="new_cycle", title="學程 35 新年度開放", url="https://example.org/35")
    second = Notification(kind="deadline", title="教育部留學獎學金剩 14 天截止", url="https://example.org/moe")

    # 沒有通知：什麼都不送
    assert rules.bundle([]) == []
    # 5 則以內（系統通知不算）：照原樣各送各的，系統通知排最前面
    assert rules.bundle([change, first, breaker, new, cycle, second]) == [
        breaker, change, first, new, cycle, second,
    ]
    # 超過 5 則：合併成一則摘要，依類型分組、每組先寫標題，同一組照原本的順序；系統通知照樣單獨送
    assert rules.bundle([change, first, breaker, new, unknown, cycle, second]) == [
        breaker,
        Notification(
            kind="digest",
            title="今天有 6 則獎學金通知",
            lines=(
                "【截止提醒】", "學程 20 剩 7 天截止", "教育部留學獎學金剩 14 天截止",
                "【新年度公布】", "學程 35 新年度開放",
                "【新獎學金】", "新獎學金：Eiffel 獎學金",
                "【資料變更】", "DAAD 資料變更",
                "【其他】", "沒有分組的類型",
            ),
            url=None,
        ),
    ]


def test_deadline_changes_compare_only_within_the_same_intake() -> None:
    # 官網把上一屆換成下一屆（2026 → 2027）：那是新年度開放（另外通知），不是截止日變更（子 agent 提出）
    last = [{"intake": None, "closes_year": 2026, "closes_month": 1, "closes_day": 15}]
    next_year = [{"intake": None, "closes_year": 2027, "closes_month": 1, "closes_day": 15}]
    assert rules.describe_change("windows", last, next_year) is None
    # 同一屆（入學年度寫 2027/28）從 2026-12-15 改到 2027-01-10：跨了年，還是同一屆，要通知
    december = [{"intake": "2027/28", "closes_year": 2026, "closes_month": 12, "closes_day": 15}]
    january = [{"intake": "2027/2028", "closes_year": 2027, "closes_month": 1, "closes_day": 10}]
    assert rules.describe_change("windows", december, january) == "截止日：2026-12-15 → 2027-01-10"
    # 哪一屆：入學年度裡第一個四位數年份；沒寫入學年度就用截止的年份
    assert rules.cycle_year("2027-2029 cohort", 2026) == 2027
    assert rules.cycle_year(None, 2026) == 2026


def test_changes_the_ai_probably_missed_are_not_reported() -> None:
    # 舊的文件清單是空的：多半是之前漏抽，不把全部文件都當成新增（子 agent 提出）
    assert rules.describe_change("requirements", [], [{"doc_type": "cv"}]) is None
    assert rules.describe_change("requirements", None, [{"doc_type": "cv"}]) is None
    # 國籍資格是空值或不認得的值（舊資料）：不通知，也不會出錯
    assert rules.describe_change("nationality_scope", None, "all") is None
    assert rules.describe_change("nationality_scope", "all", "everyone") is None


def test_amount_and_document_changes_are_not_notified() -> None:
    # ADR-064（使用者第 8 天的決定）：金額不影響能不能申請；文件要求公告後很少改、
    # 系統偵測到的多半是 AI 每次抽取不同 → 兩種都不推播，點進詳細頁就看得到
    assert rules.describe_change("amount", "€1,400 per month", "€1,500 per month") is None
    before = [{"doc_type": "cv"}]
    after = [{"doc_type": "cv"}, {"doc_type": "language_test"}]
    assert rules.describe_change("requirements", before, after) is None


def test_a_deadline_moved_to_a_date_already_past_is_not_notified() -> None:
    # ADR-065（ReSound）：官網改寫了 2027 屆那句，AI 卻抽到同一頁 2025/26 屆的句子、標成 2027 屆
    # → 新的截止日已經過去，多半是抽錯，不通知
    today = date(2026, 10, 24)
    old = [{"intake": "2027", "closes_year": 2027, "closes_month": 1, "closes_day": 12}]
    old_cycle_picked = [{"intake": "2027", "closes_year": 2026, "closes_month": 1, "closes_day": 20}]
    assert rules.describe_change("windows", old, old_cycle_picked, today=today) is None
    # 新的截止日還沒到：照樣通知；今天截止的不算過去
    moved = [{"intake": "2027", "closes_year": 2027, "closes_month": 1, "closes_day": 20}]
    assert rules.describe_change("windows", old, moved, today=today) == "截止日：2027-01-12 → 2027-01-20"
    due_today = [{"intake": "2027", "closes_year": 2026, "closes_month": 10, "closes_day": 24}]
    assert rules.describe_change("windows", old, due_today, today=today) == "截止日：2027-01-12 → 2026-10-24"
    # 同一屆有好幾個新的截止日：全部都過去才不通知
    mixed = old_cycle_picked + [{"intake": "2027", "closes_year": 2027, "closes_month": 2, "closes_day": 1}]
    assert rules.describe_change("windows", old, mixed, today=today) == "截止日：2027-01-12 → 2026-01-20、2027-02-01"


def test_cycle_line_reads_opens_arrow_closes_with_the_status_at_that_moment() -> None:
    # ADR-081：「開放日 → 截止日（狀態）」，狀態看產生的那一刻；日期用原文的時區
    from datetime import UTC, datetime

    from app.features.matching.score import describe_cycle
    from app.features.scholarships.models import Cycle

    # MULTICOM：原文沒寫時區，存成全世界最早的 UTC+14（11-01 00:00 → UTC 10-31 10:00）
    # 資料庫裡存的狀態是上次更新時的（這裡故意都寫 open），文字要照產生的那一刻重算
    multicom = Cycle(
        opens_at=datetime(2026, 10, 31, 10, 0, tzinfo=UTC), closes_at=datetime(2027, 2, 12, 9, 59, tzinfo=UTC),
        timezone=None, timezone_assumed=True, status="open", estimated=False, verification="supported", label=None, evidence=None,
    )
    assert describe_cycle(multicom, datetime(2026, 10, 30, 14, 37, tzinfo=UTC)) == "2026-11-01 → 2027-02-12（即將開放）"
    assert describe_cycle(multicom, datetime(2026, 11, 4, 3, 0, tzinfo=UTC)) == "2026-11-01 → 2027-02-12（開放中）"
    # 原文寫了時區（布魯塞爾）：用當地日期
    brussels = Cycle(
        opens_at=datetime(2026, 10, 31, 23, 0, tzinfo=UTC), closes_at=datetime(2027, 1, 15, 22, 59, tzinfo=UTC),
        timezone="Europe/Brussels", timezone_assumed=False, status="open", estimated=False, verification="supported",
        label="Partner countries", evidence=None,
    )
    assert describe_cycle(brussels, datetime(2026, 11, 4, tzinfo=UTC)) == "2026-11-01 → 2027-01-15（開放中）Partner countries"
    # 原文沒寫開放日
    no_open = Cycle(
        opens_at=None, closes_at=datetime(2027, 2, 12, 9, 59, tzinfo=UTC),
        timezone=None, timezone_assumed=True, status="open", estimated=False, verification="unsupported", label=None, evidence=None,
    )
    assert describe_cycle(no_open, datetime(2026, 11, 4, tzinfo=UTC)) == "開放日原文沒寫 → 2027-02-12（開放中，截止日要再看官網確認）"  # 段 9：不用內部的「未核對」


def test_opened_notification_only_for_cycles_announced_before_they_opened() -> None:
    # ADR-081：即將開放時公布過的申請期，真的開放後送一則「已開放」；晚幾天跑到也送，截止了就不送
    from datetime import UTC, datetime

    opens = datetime(2026, 10, 31, 10, 0, tzinfo=UTC)
    closes = datetime(2027, 2, 12, 9, 59, tzinfo=UTC)
    announced = datetime(2026, 10, 30, 14, 37, tzinfo=UTC)
    now = datetime(2026, 11, 4, tzinfo=UTC)  # 開放 4 天後才跑到
    assert rules.should_notify_opened(opens, closes, False, announced, now) is True
    # 公布時就已經開放了：當時的通知已經寫「開放中」，不用再送
    assert rules.should_notify_opened(opens, closes, False, datetime(2026, 11, 2, tzinfo=UTC), now) is False
    # 已經截止
    assert rules.should_notify_opened(opens, closes, False, announced, datetime(2027, 3, 1, tzinfo=UTC)) is False
    # 還沒開放
    assert rules.should_notify_opened(opens, closes, False, announced, datetime(2026, 10, 31, tzinfo=UTC)) is False
    # 原文沒寫開放日、系統推估的申請期、沒公布過：都不送
    assert rules.should_notify_opened(None, closes, False, announced, now) is False
    assert rules.should_notify_opened(opens, closes, True, announced, now) is False
    assert rules.should_notify_opened(opens, closes, False, None, now) is False


def test_a_cycle_with_an_inferred_year_is_reminded_and_says_so() -> None:
    # ADR-110：程式推算年份的申請期照常提醒（estimated 是 False，generate 只跳過預估的），
    # 提醒與通知裡的申請期文字寫明年份是推算的（段 9 改寫），不寫「截止日要再看官網確認」
    from datetime import UTC, datetime

    from app.features.matching.score import describe_cycle
    from app.features.scholarships.models import Cycle

    inferred = Cycle(
        opens_at=None, closes_at=datetime(2027, 3, 1, 22, 59, tzinfo=UTC), timezone="Europe/Paris",
        timezone_assumed=False, status="open", estimated=False, verification="year_inferred", label=None, evidence=None,
    )
    assert describe_cycle(inferred, datetime(2027, 2, 20, tzinfo=UTC)) == "開放日原文沒寫 → 2027-03-01（開放中，官網沒寫年份，年份是推算的）"


def test_a_cycle_with_only_the_opening_year_inferred_keeps_its_checked_deadline() -> None:
    # issue #170 第 3 條：截止日有核對過，只說開放日的年份是推算的，不叫你再去確認截止日
    from datetime import UTC, datetime

    from app.features.matching.score import cycle_infos, describe_cycle
    from app.features.scholarships.models import Cycle

    cycle = Cycle(
        opens_at=datetime(2026, 11, 14, 23, 0, tzinfo=UTC), closes_at=datetime(2027, 1, 15, 22, 59, tzinfo=UTC),
        timezone="Europe/Paris", timezone_assumed=False, status="open", estimated=False,
        verification="opens_year_inferred", label=None, evidence=None, nationality_scope="all", nationalities=[],
        funding="scholarship",
    )
    now = datetime(2026, 12, 24, tzinfo=UTC)
    assert describe_cycle(cycle, now) == "2026-11-15 → 2027-01-15（開放中，官網沒寫開放日的年份，年份是推算的）"
    assert describe_cycle(cycle, now, inferred_note=False) == "2026-11-15 → 2027-01-15（開放中）"  # 訪客（issue #120）
    assert cycle_infos([cycle])[0].verified  # 時間條件照樣算核對過
