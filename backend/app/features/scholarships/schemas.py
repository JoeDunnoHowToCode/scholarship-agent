"""抽取用的 Pydantic schema（ADR-011、031、034、040）。

欄位的 description 會連同 schema 一起送給模型，等於是填表說明。
可能缺的欄位允許 null 或 unclear；關鍵欄位附逐字引用的 evidence，之後由驗證者核對原文。
"""

from typing import Any, Literal

from pydantic import BaseModel, Field, create_model

# other：不是學士、碩士、博士的課程，例如進階研究所文憑、短期課程（F1 B，ADR-107）
Degree = Literal["bachelor", "master", "phd", "other"]
# 國籍資格的範圍（ADR-043）：開放所有國籍、只限列出的國家、排除列出的國家、沒寫
NationalityScope = Literal["all", "listed", "excluded", "unclear"]
# 文件類型代號（docs/day-03.md「Claude 自行決定」第 13 點）
DocType = Literal[
    "cv",
    "motivation_letter",
    "recommendation_letter",
    "transcript",
    "degree_certificate",
    "language_test",
    "passport",
    "research_proposal",
    "portfolio",
    "admission_letter",
    "financial_proof",
    "application_form",
    "other",
]


class CategoryDraft(BaseModel):
    """一個名額類別，例如教育部的「北歐國家」（ADR-040）。"""

    name: str = Field(description="類別名稱；整個獎學金只有一種時，填獎學金名稱")
    quota: int | None = Field(description="名額，只填數字；原文沒寫就留空")
    degrees: list[Degree] = Field(
        description="這個類別可以讀的所有學位，包括要符合附加條件才能讀的（條件寫在 degree_conditions）"
    )
    countries: list[str] = Field(description="這個類別可以去的國家，用 ISO 3166-1 兩碼國碼（例如 FR、DE）")
    amount: str | None = Field(description="這個類別的補助金額，照原文寫")
    eligibility: str | None = Field(description="這個類別特有的資格條件")
    # ADR-046：名額和學位各有自己的引用，學位的附加條件另存一欄
    quota_evidence: str | None = Field(description="寫著這個類別名額的原文句子，逐字引用")
    degrees_evidence: str | None = Field(description="寫著這個類別可以讀哪些學位的原文句子，逐字引用")
    degree_conditions: str | None = Field(
        description="哪個學位要符合什麼條件才能讀，例如「碩士限藝術學群、建築規劃與設計學群」；所有學位都沒有條件就留空"
    )
    # ADR-112：地區名額（例如 Erasmus Mundus 的 Sub-Saharan Africa top-up）的國籍；預設值讓舊資料照舊
    nationality_groups: list[str] = Field(
        default=[], description="這個類別只給某些地區或國家的申請人時，填群組代號（同國籍的群組代號）；不限就留空清單"
    )


# 金額的期間與用途（ADR-070）
# first_year：只有第一年才有的減免或折扣（C4 C，ADR-107）
AmountPeriod = Literal["month", "year", "total", "once", "first_year", "unclear"]
AmountKind = Literal["living_allowance", "tuition_coverage", "travel", "other"]


class AmountDraft(BaseModel):
    """獎學金給你的一筆錢（ADR-070）；學費、申請費這類要你付的錢不列。"""

    value: float | None = Field(
        description="金額數字，照原文換成阿拉伯數字，例如「1 萬 6 千」填 16000、「1,400」填 1400；只寫百分比時留空"
    )
    # C1 B（ADR-107）：學費減 50% 存成 percent=50、value 留空；預設值讓舊資料照舊
    percent: float | None = Field(default=None, description="原文寫的是百分比時填數字，例如學費減免 50% 填 50；沒有就留空")
    currency: str = Field(description="ISO 4217 三碼幣別，例如 EUR、USD、TWD、GBP")
    period: AmountPeriod = Field(
        description=(
            "每月填 month、每年填 year、整個學程的總額填 total、一次給的錢（例如安家費）填 once；"
            "只有第一年才有的減免或折扣填 first_year；原文沒說填 unclear"
        )
    )
    kind: AmountKind = Field(
        description="用途：生活津貼 living_allowance、學費補助或減免 tuition_coverage、旅費 travel、其他 other"
    )
    applies_to: str | None = Field(description="適用對象，例如「一般生」「非歐盟學生」；所有人都一樣就留空")
    evidence: str | None = Field(description="寫著這個金額的原文句子，逐字引用")
    for_this: bool = Field(  # ADR-105
        default=True,
        description="這筆錢是不是這個獎學金給的；同一頁介紹的其他獎學金、補助或學校的其他優惠填 false",
    )


class RequirementDraft(BaseModel):
    """申請要交的一份文件。"""

    doc_type: DocType = Field(description="文件類型代號；對不上就填 other")
    details: str | None = Field(description="具體要求，例如字數、格式、語言、要不要認證")
    required: bool | None = Field(description="必要填 true，選填填 false，原文沒說就留空")
    count: int | None = Field(description="份數，例如推薦信 2 封；原文沒說就留空")
    category: str | None = Field(description="只有某個類別要交時填類別名稱；所有人都要交就留空")
    evidence: str | None = Field(description="要求這份文件的原文句子，逐字引用")


# 截止日適用哪些申請人（ADR-047）：國籍範圍沿用 ADR-043 的寫法；申請類型分獎學金、自費、不分
WindowScope = Literal["all", "listed", "excluded"]
Funding = Literal["scholarship", "self_funded", "any"]
# 日期的種類（ADR-105）：只有 scholarship 會變成申請期、送截止提醒
WindowKind = Literal["scholarship", "admission_only", "document", "payment", "other"]
Offered = Literal["yes", "no", "unclear"]
# 申請方式（ADR-119）：取代意思不清的 requires_admission（「要先錄取」）
HowToApply = Literal["separate", "after_offer", "with_admission", "automatic", "after_enrolment", "unclear"]
# 沒有這個獎學金的截止日時，原文怎麼說（ADR-119）：還沒公布、隨時可申請、日期在別的網頁、完全沒提
MissingDate = Literal["not_announced", "rolling", "elsewhere", "not_mentioned"]
# 國家群組（D1 C，ADR-109）：原文用群組寫國籍時，AI 填群組代號，程式展開成國碼（groups.py）
GROUPS_DESCRIPTION = (
    "原文用群組寫國籍時填群組代號：歐盟 EU、歐洲經濟區 EEA、Erasmus+ Programme countries（歐盟與參與國）"
    "ERASMUS_PROGRAMME、Erasmus+ Partner countries ERASMUS_PARTNER、非洲聯盟 AU、西巴爾幹 WESTERN_BALKANS；"
    "Erasmus+ 的世界地區：NEIGHBOURHOOD_EAST、NEIGHBOURHOOD_SOUTH（South-Mediterranean）、ASIA、CENTRAL_ASIA、"
    "MIDDLE_EAST、PACIFIC、SUB_SAHARAN_AFRICA、LATIN_AMERICA、CARIBBEAN；"
    "其他群組（例如學校自訂的 Tier 1）照原文寫群組名稱。群組裡的國家不要再列進國家清單；沒有群組就留空清單"
)


class WindowDraft(BaseModel):
    """一個申請窗口：某一屆、某一群申請人的開放日與截止日（ADR-047）。"""

    label: str | None = Field(
        description="原文怎麼稱呼這個截止日或它的適用對象，例如 Partner countries、第一輪；沒有就留空"
    )
    intake: str | None = Field(description="入學年度，例如 2027/28")
    opens_year: int | None = Field(description="開放申請日的西元年；沒寫就留空")
    opens_month: int | None = Field(description="開放申請日的月份；沒寫就留空")
    opens_day: int | None = Field(description="開放申請日的日；沒寫就留空")
    # ADR-045：原文沒寫年份時年份必須留空，不能自己補
    closes_year: int | None = Field(description="截止日的西元年；原文沒寫年份就留空，不要推測")
    closes_month: int | None = Field(description="截止日的月份 1–12；沒寫就留空")
    closes_day: int | None = Field(description="截止日的日 1–31；沒寫就留空")
    closes_time: str | None = Field(description="截止時間，24 小時制 HH:MM；沒寫就留空")
    timezone: str | None = Field(
        description="時區，用 IANA 名稱，例如 Europe/Paris、Asia/Taipei；原文寫「Paris time」就填 Europe/Paris；沒寫就留空"
    )
    nationality_scope: WindowScope = Field(
        description="這個截止日適用哪些國籍：不分國籍填 all；只限某些國家填 listed；除了某些國家都適用填 excluded"
    )
    nationalities: list[str] = Field(
        description="listed 或 excluded 時的國家，用 ISO 3166-1 兩碼國碼（例如台灣 TW、南韓 KR）；all 時留空清單"
    )
    funding: Funding = Field(
        description="適用申請獎學金的人填 scholarship；適用自費生填 self_funded；不分填 any"
    )
    evidence: str | None = Field(description="寫著這個截止日的原文句子，逐字引用")
    nationality_groups: list[str] = Field(default=[], description=GROUPS_DESCRIPTION)  # ADR-109
    # ADR-105；預設值讓重抽前的舊資料維持原本的行為
    kind: WindowKind = Field(
        default="scholarship",
        description=(
            "這個日期是什麼：申請這個獎學金的期間（包括和入學申請一起申請獎學金）填 scholarship；"
            "只有入學申請、沒有這個獎學金填 admission_only；補件、上傳文件、成績或證明的期限填 document；"
            "繳費或付訂金的期限填 payment；面試、放榜、報到等其他時程填 other"
        ),
    )


class AmountList(BaseModel):
    """只補金額時（ADR-074）AI 回傳的格式：只有金額清單。"""

    amounts: list[AmountDraft] = Field(description="獎學金給你的每一筆錢；原文沒寫金額就留空清單")


class ProgramFacts(BaseModel):
    """整個獎學金共用的欄位。"""

    provider: str | None = Field(description="提供單位；原文沒寫就留空")
    countries: list[str] = Field(description="可以去留學的國家，用 ISO 3166-1 兩碼國碼（例如 FR、DE）")
    degrees: list[Degree] = Field(description="適用的學位")
    degrees_evidence: str | None = Field(description="支持學位的原文句子，逐字引用")
    fields: list[str] = Field(description="適用的領域，用英文；不限領域就留空清單")
    coverage: str | None = Field(description="補助內容，例如學費、生活費、機票")
    amounts: list[AmountDraft] = Field(
        description=(
            "獎學金給你的每一筆錢，每個金額一筆（生活津貼、學費補助或減免、旅費等）；"
            "學費、申請費這類要你付的錢不要列；原文沒寫金額就留空清單"
        )
    )
    nationality_scope: NationalityScope = Field(
        description=(
            "國籍資格：開放所有國籍填 all；只限某些國家填 listed；"
            "除了某些國家都可以填 excluded；原文沒寫填 unclear"
        )
    )
    nationalities: list[str] = Field(
        description=(
            "listed 或 excluded 時，列出的國家的 ISO 3166-1 兩碼國碼（例如台灣 TW、南韓 KR、北韓 KP）；"
            "其他情況留空清單"
        )
    )
    nationality_evidence: str | None = Field(description="描述國籍資格的原文句子，逐字引用")
    nationality_groups: list[str] = Field(default=[], description=GROUPS_DESCRIPTION)  # ADR-109
    nationality_conditions: str | None = Field(
        description="特定國籍申請人的附加條件，例如台灣申請人需另附的文件"
    )
    language_requirements: str | None = Field(description="語言要求，例如 IELTS 6.5")
    other_eligibility: str | None = Field(description="其他資格條件，例如學歷、工作年資、年齡")
    requires_admission: bool | None = Field(
        description="申請獎學金前是否必須先拿到學校的入學許可；原文沒說就留空"
    )
    total_quota: int | None = Field(description="原文寫的總名額，只填數字；沒寫就留空")
    windows: list[WindowDraft] = Field(
        description="所有申請窗口；同一屆對不同申請人（國籍、獎學金或自費、第幾輪）有不同截止日時，每個各寫一筆"
    )


class OtherScholarship(BaseModel):
    """同一頁介紹的另一個獎學金（A1 C，ADR-108）：之後另外抽一次，存成自己的一筆。"""

    name: str = Field(description="這個獎學金在原文的名稱")
    evidence: str | None = Field(description="介紹它的原文句子，逐字引用")


class ScholarshipDraft(ProgramFacts):
    """一個獎學金的完整抽取結果：一般網頁整份抽，或長文件合併後的結果。"""

    name: str = Field(description="獎學金或學程的原文名稱")
    name_zh: str | None = Field(description="中文名稱；原文不是中文就翻譯")
    categories: list[CategoryDraft] = Field(description="名額類別；只有一種也要填一個")
    requirements: list[RequirementDraft] = Field(description="申請要交的文件")
    offered: Offered = Field(  # ADR-105；預設值讓重抽前的舊資料維持原本的行為
        default="unclear",
        description="這一屆或下一屆有沒有提供這個獎學金：原文寫明有填 yes；寫明這次不提供、已停辦填 no；沒寫填 unclear",
    )
    offered_evidence: str | None = Field(default=None, description="寫著有沒有提供的原文句子，逐字引用")
    # B1 B（ADR-107）：只存最新一屆；下一屆還沒公布日期、但原文說了何時公布時記下來
    next_cycle_note: str | None = Field(
        default=None, description="下一屆還沒公布日期、但原文說了何時公布時，照原文寫這句話的意思；沒有就留空"
    )
    next_cycle_evidence: str | None = Field(default=None, description="寫著下一屆何時公布的原文句子，逐字引用")
    # A2 C（ADR-107）：頁面沒有提供任何獎學金時填 true，程式停用這個來源
    not_scholarship: bool = Field(
        default=False,
        description=(
            "只有原文明寫這個學校或學程不提供任何獎學金或補助才填 true；只說這一屆沒有（offered=no）、"
            "網頁壞掉或內容無關、只是沒提到獎學金，都填 false"
        ),
    )
    not_scholarship_evidence: str | None = Field(
        default=None, description="寫著沒有提供獎學金的原文句子，逐字引用；not_scholarship 是 false 時留空"
    )
    # ADR-140：很多種獎學金的總表頁（11-25 #10467 Imperial），核對過就停用來源
    listing_page: bool = Field(
        default=False,
        description=(
            "這一頁主要是列出很多種不同獎學金的總表（每種只有名稱、一兩句說明或連結，細節在各自的網頁）才填 true；"
            "一頁詳細寫了同一個提供者的幾種獎學金、一個獎學金分很多國家或梯次，都填 false"
        ),
    )
    listing_page_evidence: str | None = Field(
        default=None, description="看得出是總表的原文（例如標題或列出的獎學金名稱），逐字引用；listing_page 是 false 時留空"
    )
    # ADR-119；預設值讓重抽前的舊資料維持原本的行為
    how_to_apply: HowToApply = Field(
        default="unclear",
        description=(
            "怎麼申請這個獎學金：要另外申請、不用先錄取填 separate；先拿到入學許可再另外申請填 after_offer；"
            "和入學申請一起送（同一份申請，或勾選申請獎學金）填 with_admission；不用申請、符合條件就自動給填 automatic"
            "（錄取者自動列入評選、還要競爭的填 with_admission）；"
            "入學後才申請（例如依第一年成績）填 after_enrolment；原文沒說填 unclear"
        ),
    )
    how_to_apply_evidence: str | None = Field(default=None, description="寫著怎麼申請的原文句子，逐字引用")
    missing_date: MissingDate | None = Field(
        default=None,
        description=(
            "windows 裡沒有這個獎學金的截止日時，原文怎麼說：下一屆日期還沒公布填 not_announced；"
            "隨時可以申請、額滿為止填 rolling；原文說日期寫在別的網頁或文件填 elsewhere；完全沒提填 not_mentioned；"
            "有截止日就留空"
        ),
    )
    missing_date_evidence: str | None = Field(default=None, description="支持 missing_date 的原文句子，逐字引用")
    other_scholarships: list[OtherScholarship] = Field(  # ADR-108
        default=[],
        description=(
            "同一頁還介紹了哪些獎學金或補助，而且頁面自己寫了它的金額或申請期（不是這筆資料的主角）；"
            "只列出名字、簡介或連結的外部資助管道（政府獎學金、基金會、貸款等）不要列，"
            "這個獎學金的一部分也不要列；沒有就留空清單"
        ),
    )


class OutlineCategory(BaseModel):
    """第一輪讀完全文後，每個類別的基本條件（跨章節的規則在這裡就能套上）。"""

    name: str = Field(description="類別名稱，和 category_names 一致")
    quota: int | None = Field(description="名額，只填數字")
    degrees: list[Degree] = Field(
        description="這個類別可以讀的所有學位，套用全文所有相關規則；包括要符合附加條件才能讀的"
    )
    countries: list[str] = Field(description="這個類別可以去的國家，用 ISO 3166-1 兩碼國碼（例如 FR、DE）；不限就留空清單")
    quota_evidence: str | None = Field(default=None, description="寫著名額的原文句子，逐字引用")
    degrees_evidence: str | None = Field(
        default=None, description="寫著可以讀哪些學位的原文句子，逐字引用"
    )
    degree_conditions: str | None = Field(
        default=None, description="哪個學位要符合什麼條件才能讀，例如「碩士限藝術學群」；沒有條件就留空"
    )


class Outline(BaseModel):
    """長文件第一輪：讀全文，只列名稱與類別清單（輸出短）。"""

    name: str = Field(description="獎學金的原文名稱")
    name_zh: str | None = Field(description="中文名稱；原文不是中文就翻譯")
    provider: str | None = Field(description="提供單位")
    category_names: list[str] = Field(description="所有名額類別的名稱，照原文寫；只有一種就留空清單")
    total_quota: int | None = Field(default=None, description="原文寫的總名額；沒寫就留空")
    category_details: list[OutlineCategory] = Field(
        default_factory=list, description="每個類別的名額、學位、國家，順序和 category_names 一致"
    )
    offered: Offered = Field(  # ADR-105；預設值讓重抽前的舊資料維持原本的行為
        default="unclear",
        description="這一屆或下一屆有沒有提供這個獎學金：原文寫明有填 yes；寫明這次不提供、已停辦填 no；沒寫填 unclear",
    )
    offered_evidence: str | None = Field(default=None, description="寫著有沒有提供的原文句子，逐字引用")
    # B1 B（ADR-107）：只存最新一屆；下一屆還沒公布日期、但原文說了何時公布時記下來
    next_cycle_note: str | None = Field(
        default=None, description="下一屆還沒公布日期、但原文說了何時公布時，照原文寫這句話的意思；沒有就留空"
    )
    next_cycle_evidence: str | None = Field(default=None, description="寫著下一屆何時公布的原文句子，逐字引用")
    # A2 C（ADR-107）：頁面沒有提供任何獎學金時填 true，程式停用這個來源
    not_scholarship: bool = Field(
        default=False,
        description=(
            "只有原文明寫這個學校或學程不提供任何獎學金或補助才填 true；只說這一屆沒有（offered=no）、"
            "網頁壞掉或內容無關、只是沒提到獎學金，都填 false"
        ),
    )
    not_scholarship_evidence: str | None = Field(
        default=None, description="寫著沒有提供獎學金的原文句子，逐字引用；not_scholarship 是 false 時留空"
    )
    # ADR-140：是不是總表要看整頁，第一輪讀全文時判斷
    listing_page: bool = Field(
        default=False,
        description=(
            "這一頁主要是列出很多種不同獎學金的總表（每種只有名稱、一兩句說明或連結，細節在各自的網頁）才填 true；"
            "一頁詳細寫了同一個提供者的幾種獎學金、一個獎學金分很多國家或梯次，都填 false"
        ),
    )
    listing_page_evidence: str | None = Field(
        default=None, description="看得出是總表的原文（例如標題或列出的獎學金名稱），逐字引用；listing_page 是 false 時留空"
    )


class CategoryFact(BaseModel):
    """長文件第二輪：一條適用於某些類別的規則。"""

    applies_to: list[str] = Field(
        description="這條規則適用的類別名稱，必須照抄類別清單裡的名稱；適用所有類別就填 [\"all\"]"
    )
    quota: int | None = Field(
        description="這一個類別的名額，只填數字；applies_to 有好幾個類別時一律留空（那是總數，不是每類的名額）"
    )
    degrees: list[Degree] = Field(description="可以讀的學位；沒提到就留空清單")
    countries: list[str] = Field(description="可以去的國家，用 ISO 3166-1 兩碼國碼（例如 FR、DE）；沒提到就留空清單")
    amount: str | None = Field(description="補助金額，照原文寫")
    eligibility: str | None = Field(description="資格條件")
    degree_conditions: str | None = Field(
        default=None, description="哪個學位要符合什麼條件才能讀，例如「碩士限藝術學群」；沒有條件就留空"
    )
    evidence: str | None = Field(description="這條規則的原文句子，逐字引用")


class SectionFacts(ProgramFacts):
    """長文件第二輪：從一節抽出的事實；這一節沒提到的欄位留空。"""

    category_facts: list[CategoryFact] = Field(description="這一節提到的類別規則")
    requirements: list[RequirementDraft] = Field(description="這一節提到的申請文件")


def section_schema(category_names: list[str]) -> type[SectionFacts]:
    """第二輪的 schema 依第一輪的類別名稱動態產生（ADR-045 格式限制）。

    applies_to 與文件的 category 變成選單（JSON schema 的 enum），模型只能從清單挑，
    寫不出清單以外的名稱。
    """
    # 執行時才知道選項，型別檢查器看不懂，所以標成 Any
    names: Any = Literal[(*category_names, "all")]
    targets: Any = Literal[tuple(category_names)] if category_names else Literal["all"]
    fact: Any = create_model(
        "CategoryFactChoice",
        __base__=CategoryFact,
        applies_to=(list[names], Field(description="這條規則適用的類別；適用所有類別填 all")),
    )
    requirement: Any = create_model(
        "RequirementChoice",
        __base__=RequirementDraft,
        category=(
            targets | None,
            Field(description="只有某個類別要交時選類別名稱；所有人都要交就留空"),
        ),
    )
    return create_model(
        "SectionFactsChoice",
        __base__=SectionFacts,
        category_facts=(list[fact], Field(description="這一節提到的類別規則")),
        requirements=(list[requirement], Field(description="這一節提到的申請文件")),
    )


class SummarySentence(BaseModel):
    """獎學金說明的一句（ADR-100 說明那條）。"""

    text: str = Field(description="一句繁體中文說明")
    evidence: str | None = Field(description="支持這句話的原文句子，逐字複製，不要改寫或翻譯")


class SummaryDraft(BaseModel):
    """AI 寫的獎學金說明：2–3 句，每句附原文引用。"""

    sentences: list[SummarySentence] = Field(description="2–3 句說明：誰提供、給誰、補助什麼")
