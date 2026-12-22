"""重複獎學金比對規則的單元測試（ADR-048）。"""

from app.features.scholarships import dedup


def test_normalize_url_ignores_scheme_www_fragment_and_trailing_slash() -> None:
    # 同一個申請頁，有人抄成 HTTP、加 www、帶著 #錨點，仍是同一個網址
    assert dedup.normalize_url("HTTP://www.Example.eu/Apply/#deadlines") == "https://example.eu/Apply"
    assert dedup.normalize_url("https://example.eu/") == dedup.normalize_url("https://example.eu")
    # 路徑的大小寫和查詢字串要保留：它們可能指向不同的頁面
    assert dedup.normalize_url("https://example.eu/apply?id=7") == "https://example.eu/apply?id=7"
    assert dedup.normalize_url("https://example.eu/Apply") != dedup.normalize_url("https://example.eu/apply")


def test_normalize_name_keeps_only_letters_and_digits() -> None:
    # 同一個獎學金，有的頁面用破折號「–」、有的大寫、有的多空白
    assert dedup.normalize_name("Erasmus Mundus Scholarship – SuCat") == "erasmusmundusscholarshipsucat"
    assert dedup.normalize_name("ERASMUS  MUNDUS scholarship-SuCat") == "erasmusmundusscholarshipsucat"
    # 中文字算文字要保留；全形數字轉成半形
    assert dedup.normalize_name("臺灣獎學金（２０２７）") == "臺灣獎學金2027"


def test_find_duplicates_by_same_link_or_same_provider_and_title() -> None:
    # 同一個 DAAD 獎學金從不同列表頁收進來三次：3 和 7 網址相同，3 和 9 提供者加名稱相同
    items = [
        dedup.Candidate(7, "DAAD", "Study Scholarships for Graduates", "http://www.daad.de/scholarship/#apply"),
        dedup.Candidate(3, "DAAD", "DAAD Study Scholarship", "https://daad.de/scholarship"),
        dedup.Candidate(9, "daad", "DAAD study  scholarship", "https://www.daad.de/en/study-scholarship"),
        # 沒有網址、也沒有提供者（或提供者是空字串）的，光名稱一樣不算重複
        dedup.Candidate(12, None, "DAAD Study Scholarship", None),
        dedup.Candidate(13, "", "DAAD Study Scholarship", None),
    ]
    # 7 和 9 名稱、網址都不同，但都跟 3 重複，所以也是同一組（遞移）；整組由最小的 3 代表
    assert dedup.find_duplicates(items) == {7: 3, 9: 3}

    # 真的碰過的問題：五個不同的 Erasmus Mundus 學程都叫同一個名字，但學校和網址不同，不是重複
    erasmus = [
        dedup.Candidate(20, "SuCat consortium", "Erasmus Mundus Scholarships", "https://sucat.eu/scholarships"),
        dedup.Candidate(21, "University of Barcelona", "Erasmus Mundus Scholarships", "https://ub.edu/emjm"),
        dedup.Candidate(22, "KU Leuven", "Erasmus Mundus Scholarships", "https://kuleuven.be/em"),
        dedup.Candidate(23, "Uppsala University", "Erasmus Mundus Scholarships", "https://uu.se/em"),
        dedup.Candidate(24, "IMBRSea consortium", "Erasmus Mundus Scholarships", "https://imbrsea.eu/apply"),
    ]
    assert dedup.find_duplicates(erasmus) == {}


def test_scholarships_from_the_same_page_are_not_duplicates_by_url() -> None:
    # ADR-108：一頁拆成好幾筆時，它們的官方網址都是那一頁；同一來源的多筆不互相比對網址
    same_page = "https://test.example/scholarships"
    found = dedup.find_duplicates([
        dedup.Candidate(1, "Test University", "Global Scholarship", same_page),
        dedup.Candidate(2, "Test University", "Regional Grant", same_page, main=False),
    ])
    assert found == {}
    # 不同來源、網址一樣的照舊算重複
    assert dedup.find_duplicates([dedup.Candidate(1, None, "A", same_page), dedup.Candidate(3, None, "B", same_page)]) == {3: 1}


def test_an_active_scholarship_represents_its_group_over_an_archived_one() -> None:
    # 總檢查 A4：同一個獎學金的舊列 #2436 已封存、新列 #2771 使用中；以前由 id 小的當代表，
    # 使用中的那筆被標成重複，列表不列重複的、也不列封存的，兩筆都看不到
    found = dedup.find_duplicates([
        dedup.Candidate(2436, "Europhotonics", "Europhotonics Consortium Scholarship", None, active=False),
        dedup.Candidate(2771, "Europhotonics", "Europhotonics Consortium Scholarship", None, active=True),
    ])
    assert found == {2436: 2771}


def test_programme_twin_points_to_the_main_card() -> None:
    # 同一個學程網站（來源 32）上，同一個 Erasmus Mundus 獎學金被抽成主角＋分身（#17/#2385 MITRA）
    mitra = "每月 1,400 EUR（生活津貼）"
    found = dedup.find_duplicates([
        dedup.Candidate(17, "Université de Lille", "Erasmus Mundus Scholarship – Master MITRA", None,
                        tie="programme", source_id=32, amount=mitra),
        dedup.Candidate(2385, "European Commission", "Erasmus Mundus Scholarship – Master MITRA", None,
                        main=False, tie="programme", source_id=32, amount=mitra),
        # 名稱不同、金額只差括號裡的條件（#6131/#29）：同一個獎學金
        dedup.Candidate(29, "InterMaths", "InterMaths EMJM Scholarships", None, tie="programme", source_id=45,
                        amount="每月 1,400 EUR（生活津貼）；總額 18,000 EUR（減免 100%）（學費補助，EMJM scholarship holders）"),
        dedup.Candidate(6131, "InterMaths", "InterMaths Consortium Scholarships", None, main=False,
                        tie="programme", source_id=45, amount="每月 1,400 EUR（生活津貼）；總額 18,000 EUR（減免 100%）（學費補助）"),
        # 兩張都沒金額、截止日相同（#6141/#49）
        dedup.Candidate(49, None, "Erasmus Mundus Scholarship – IDOH", None, tie="programme", source_id=75,
                        deadline="2027-01-15"),
        dedup.Candidate(6141, "IDOH", "Erasmus Mundus Scholarship – IDOHNext", None, main=False,
                        tie="programme", source_id=75, deadline="2027-01-15"),
    ])
    assert found == {2385: 17, 6131: 29, 6141: 49}


def test_programme_partial_grants_and_archived_cards_are_not_twins() -> None:
    # #2463 Partial grants：金額不同，是另一種補助
    # 封存的非主角卡不比：#3748 Erasmus+ 交換補助金額剛好等於主角，但不是同一個
    found = dedup.find_duplicates([
        dedup.Candidate(183, None, "GREENANO Erasmus Mundus Joint Master", None, tie="programme", source_id=96,
                        amount="每月 1,400 EUR（生活津貼）"),
        dedup.Candidate(2463, None, "GREENANO - Partial EMJM Grants", None, main=False, tie="programme",
                        source_id=96, amount="總額 減免 50%（學費補助）"),
        dedup.Candidate(3748, None, "Erasmus+ grant for student exchange", None, main=False, active=False,
                        tie="programme", source_id=96, amount="每月 1,400 EUR（生活津貼）"),
        # 另一個學程來源上的卡，不跟 183 比
        dedup.Candidate(9001, None, "Other programme grant", None, main=False, tie="programme", source_id=97,
                        amount="每月 1,400 EUR（生活津貼）"),
    ])
    assert found == {}


def test_portable_lead_card_points_to_the_official_card() -> None:
    # 學校網頁上看到的 Chevening、Eiffel 是線索卡；官網那張已經在名單上，就指過去
    found = dedup.find_duplicates([
        # 官網卡 id 比線索卡大時，代表仍是官網卡（線索卡之後列表不顯示）
        dedup.Candidate(9002, "UK Government", "Chevening Scholarship", None, tie="portable"),
        dedup.Candidate(3898, "Foreign and Commonwealth Office (FCO)", "Chevening Scholarships", None,
                        tie="portable", off_site=True),
        dedup.Candidate(6035, "Foreign, Commonwealth & Development Office", "Chevening Scholarship", None,
                        main=False, tie="portable", off_site=True),
        dedup.Candidate(414, "French Ministry for Europe and Foreign Affairs",
                        "France Excellence Eiffel scholarship program", None, tie="portable"),
        dedup.Candidate(2483, "French Ministry of Foreign Affairs", "Eiffel Scholarships", None, main=False,
                        tie="portable", off_site=True),
        # 封存的官網卡不當代表：Chevening SIDS 是另一個獎學金，名字也不能被「Chevening」包含進去
        dedup.Candidate(2549, "FCDO", "Chevening SIDS Scholarships", None, active=False, tie="portable"),
        # 沒有官網卡的線索卡（Aziz）維持原樣
        dedup.Candidate(5636, "Aziz Foundation", "Aziz Foundation scholarships", None, main=False,
                        tie="portable", off_site=True),
    ])
    assert found == {3898: 9002, 6035: 9002, 2483: 414}


def test_not_duplicate_cards_stay_separate() -> None:
    bath = "總額 10,000 GBP（學費補助）"
    found = dedup.find_duplicates([
        # Bath：同一頁四種獎學金，金額一樣，但綁學校不用金額比
        dedup.Candidate(5492, "University of Bath", "Bath Global Excellence Scholarship", None, tie="school",
                        source_id=1, amount=bath, group="bath.ac.uk"),
        dedup.Candidate(6133, "University of Bath", "Scholarship for Academic Excellence", None, main=False,
                        tie="school", source_id=1, amount=bath, group="bath.ac.uk"),
        dedup.Candidate(6134, "University of Bath", "Scholarship for Outstanding Individual", None, main=False,
                        tie="school", source_id=1, amount=bath, group="bath.ac.uk"),
        # Cate Haste：兩個不同科系的獎學金
        dedup.Candidate(6037, "University of Sussex", "Cate Haste Scholarship in History (2027)", None, main=False,
                        tie="school", source_id=2, group="sussex.ac.uk"),
        dedup.Candidate(6038, "University of Sussex", "Cate Haste Scholarship in Media and Film (2027)", None,
                        main=False, tie="school", source_id=2, group="sussex.ac.uk"),
        # Erasmus+：不同學程網站上的交換補助，不是同一個
        dedup.Candidate(2477, "EMMAH", "Erasmus+ scholarship", None, main=False, tie="programme", source_id=111,
                        amount="每月 170 EUR（生活津貼）"),
        dedup.Candidate(5681, "KU Leuven", "Erasmus+ scholarships", None, main=False, tie="programme", source_id=137),
        # Madrid／Bordeaux：同學程的兩個學期補助，不跟彼此比
        dedup.Candidate(5405, "PPKE", "Erasmus+ scholarship for studies (Madrid semester)", None, main=False,
                        tie="programme", source_id=188, amount="每月 520 EUR（生活津貼）"),
        dedup.Candidate(5406, "PPKE", "Erasmus+ scholarship for studies (Bordeaux semester)", None, main=False,
                        tie="programme", source_id=188, amount="每月 520 EUR（生活津貼）"),
        # Paris-Saclay：兩個不同學程網站上的線索卡，各自等官網；綁學校只在同網域組內比
        dedup.Candidate(2500, "Paris-Saclay University", "Paris-Saclay scholarships", None, main=False,
                        tie="school", off_site=True, group="master-quarmen.eu"),
        dedup.Candidate(2551, "Paris-Saclay University", "Paris-Saclay Scholarships", None, main=False,
                        tie="school", off_site=True, group="master-serp.com"),
        # 不同類型不合併：學程卡和學校卡網址相同也不算
        dedup.Candidate(7001, None, "Excellence Grant", "https://same.example/grant", tie="programme"),
        dedup.Candidate(7002, None, "Excellence Grant", "https://same.example/grant", tie="school", group="same.example"),
    ])
    assert found == {}
