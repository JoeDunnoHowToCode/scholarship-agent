"""轉錄稿對照原始文字的單元測試（ADR-037）。"""

from app.features.documents import checks


def test_quote_in_source_ignores_whitespace_width_and_checks_ellipsis_order() -> None:
    # pdfplumber 會在句子中間斷行，全形「（」和半形「(」也要當成一樣
    source = "教育部（以下簡稱本部）為厚植國家實力，\n培育各領域人才。申請人須具備 ＴＯＥＦＬ 80 分。"
    assert checks.quote_in_source("教育部(以下簡稱本部)為厚植國家實力，培育各領域人才", source)
    # 引用中間用刪節號省略：每一截都要依序出現在原文
    assert checks.quote_in_source("教育部…培育各領域人才", source)
    assert checks.quote_in_source("教育部...TOEFL 80", source)
    assert not checks.quote_in_source("培育各領域人才…教育部", source)
    # 原文沒有的話、只有刪節號的空引用，都算不通過
    assert not checks.quote_in_source("申請人須具備 IELTS 6.5", source)
    assert not checks.quote_in_source("…", source)


def test_quote_in_source_ignores_case_and_final_punctuation() -> None:
    # issue #149：AI 抄引用時常改大小寫、在句尾補句點，內容一樣就算找得到
    source = "Applications must be submitted no later than: 15 January 2027 (23:59 CET)\nAwards: £1,000,000 in total"
    assert checks.quote_in_source("applications must be submitted no later than: 15 January 2027 (23:59 CET).", source)
    # 數字、日期、用字改過的仍然不算
    assert not checks.quote_in_source("Applications must be submitted no later than: 16 January 2027.", source)
    assert not checks.quote_in_source("Applications must be received no later than: 15 January 2027.", source)


def test_quote_in_source_does_not_cut_a_number_short_when_dropping_final_punctuation() -> None:
    # 拿掉句尾句點後，「January 1」不能對到「January 15」，「£1,000」不能對到「£1,000,000」
    assert not checks.quote_in_source("Deadline: January 1.", "Deadline: January 15")
    assert not checks.quote_in_source("Awards: £1,000.", "Awards: £1,000,000 in total")
    # 後面還有完整相同的數字時，要繼續往後找
    assert checks.quote_in_source("January 1.", "Interviews January 15, results January 1 (noon)")


def test_quote_in_source_treats_a_period_before_the_ellipsis_as_part_of_it() -> None:
    # issue #149：句點後面接刪節號會變成連續四個點，不能多切出一個原文沒有的「.」
    source = "Applicants must hold a degree (180 ECTS). See the FAQ. The deadline is 15 January 2027."
    assert checks.quote_in_source("Applicants must hold a degree.... The deadline is 15 January 2027.", source)
    assert checks.quote_in_source("Applicants must hold a degree. … The deadline is 15 January 2027", source)
    assert not checks.quote_in_source("The deadline is 15 January 2027.... Applicants must hold a degree", source)


def test_unverified_numbers_lists_numbers_missing_from_raw_text() -> None:
    # 轉錄稿的「16,000」對得到原文的「16000」，「1400」也對得到「1,400」
    # 「9」和「25.5」原文裡找不到，列出來（重複的只列一次，依出現順序）
    transcript = "核發 16,000 美元，名額 1400 名，115 年 3 月 9 日截止，共 9 年，另有 25.5 萬元。"
    raw = "核發 16000 美元，名額 1,400 名，\n115 年 3 月 1 日截止"
    assert checks.unverified_numbers(transcript, raw) == ["9", "25.5"]


# 教育部簡章的日程表在 pdfplumber 原文裡，左右兩欄的字交錯在一起
TABLE_RAW = """申請人須於開放報名期限內完成：
【開放網路報名起訖時間】
1. 網路填寫報名資料，列印報名表
115 年 1 月 16 日(五)上午 8:30 起至
親筆簽名後上傳至報名系統
115 年 2 月 13 日(五)中午 12:00 截止
2. 下載繳費單並繳交報名費，將報
【入學許可主動補件期間】
115 年 3 月 9 日(一)上午 8:30 起至"""


def test_quote_in_table_text_accepts_fragments_in_order_nearby() -> None:
    # Gemini 轉錄的表格是連續的一句，原文被另一欄切開；每一截（至少 6 個字）依序、就近出現就算找得到
    quote = "【開放網路報名起訖時間】115 年 1 月 16 日(五)上午 8:30 起至115 年 2 月 13 日(五)中午 12:00 截止"
    assert not checks.quote_in_source(quote, TABLE_RAW)
    assert checks.quote_in_table_text(quote, TABLE_RAW)


def test_quote_in_table_text_rejects_a_changed_date() -> None:
    # 把截止日改成 3 月 13 日：拼得出「115年3月」和「13日(五)中午12:00截止」，但順序不對
    quote = "【開放網路報名起訖時間】115 年 1 月 16 日(五)上午 8:30 起至115 年 3 月 13 日(五)中午 12:00 截止"
    assert not checks.quote_in_table_text(quote, TABLE_RAW)


def test_quote_in_table_text_rejects_a_changed_last_digit() -> None:
    # 第 8 天發現：引用只有最後一個數字和原文不同（16 日寫成 15 日、2027 寫成 2026），
    # 最後不到 6 個字的那一小段在附近隨便找到一個「5」「6」就算找到，驗證者會判定「有依據」
    assert not checks.quote_in_table_text(
        "Deadline: January 15", "Deadline: January 16, 2027. Interviews: January 16-25, 2027."
    )
    assert not checks.quote_in_table_text(
        "Deadline: 15 January 2026", "Deadline: 15 January 2027. Interviews start 16 February."
    )
