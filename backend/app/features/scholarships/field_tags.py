"""領域分類對照表（#134，ADR-165）：把 AI 抽取的英文領域（自由填寫，約 800 種寫法）換成固定的 23 個中文分類。

例：["AI", "Business Administration"] → ["人工智慧", "商管"]
分類不存進資料庫，每次用 fields 算；改了規則馬上生效，不用回填。

怎麼改：
- 有新寫法對不到：在 RULES 那一類加關鍵字
- 規則判斷錯某一個寫法：在 EXCEPTIONS 加一行，直接寫它的分類（空清單＝看過了，太籠統所以不分類）
- 改完跑 `uv run python -m app.features.scholarships.field_tags report` 看全部寫法的對照表與搜尋結果（只讀）
"""

import re
import sys
from collections import Counter

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.features.scholarships.models import Scholarship
from app.shared.db import SessionLocal

# 分類 → 英文關鍵字。整個字相符、不分大小寫、結尾可多一個 s；片段可以用正規表示式：
# \w* 是「後面接任何字母」（nano\w* 配到 nanotechnology）；(?!…) 是「後面不可以接…」；^…$ 是「整個寫法就是這個字」
RULES: dict[str, list[str]] = {
    "人工智慧": [
        "artificial intelligence", "ai", "machine learning", "deep learning", "computer vision", "machine intelligence",
        "natural language processing", "pattern recognition", "robotic", "autonomous systems",
    ],
    "資訊工程": [
        "computer science", "computer engineering", "computing", r"\w*informatics", "software", "cyber ?security", "cyberspace",
        "information technology", "information and communication technology", "information system", "information security",
        "information science", "network security", "internet of things", "programming", "image processing", "ict", "it", "gaming", "game",
    ],
    "資料科學與分析": ["(?:big )?data", r"\w*statistics", "analytics", "business intelligence"],
    "商管": [
        "business", "management", "mba", "marketing", "entrepreneurship", "logistics", "supply chain", "leadership",
        "human resource", "hrm", "tourism", "hospitality",
    ],
    "財金與會計": ["finance", "financial", "accounting", "banking", "fintech"],
    "經濟": ["economic", "economy"],
    "法律": ["law", "legal", "human right", "llm", "intellectual property"],
    "電機電子": [
        "electric", "electrical", "electronic", "electronical", "microelectronic", "semiconductor", r"\w*photonic", "optics",
        "telecommunication", "communications engineering", "microwave", "microsystem", "smart grid", "smart system", "power system",
        "automatic control", "control engineering", "control and optimization", "^control$", "embedded",
    ],
    "機械與航太": [
        "mechanical", "mechanics", "mechatronic", "aerospace", "aeronautical", "space engineering", "space technology", "automotive",
        "vehicle", "manufacturing", "automation", "acoustic", "acoustical", "vibration", "naval architecture", "marine engineering",
        "maritime engineering",
    ],
    "土木建築": [
        "civil(?! society)", "(?<!naval )architecture", "architectural", "urban", "construction", "building (?:engineering|information)",
        "^buildings$", "structural engineering", "(?:regional|spatial|land-use) planning", "^planning$", "smart cities", "infrastructure",
        "transport", "transportation",
    ],
    "化學與化工": [
        "chemistry", "chemical", r"\w*catalysis", "petrochemical", "electrochemistry", "chemoinformatics", "process engineering",
        "molecular synthesis", "cosmetic",
    ],
    "材料": ["(?<!raw )material", r"nano\w*", "polymer", "metallurgical", "textile", "membrane science"],
    "物理與天文": [
        "physics", "astronomy", r"astro\w*", "nuclear", "quantum", "cosmology", "exoplanet", "space science", "planetary",
        "physical sciences", "radiation", "reactor", "laser",
    ],
    "數學": ["mathematic", "mathematical", "scientific computing", "^modell?ing$", "stochastic", "^simulation$"],
    "生命科學與生技": [
        "biology", "biological", "biotechnolog(?:y|ie)", "life science", "bioscience", r"\w*biochemistry", "bio-?engineering",
        "microbiology", "biomedical", "biomedicine", "bioinformatics", "biophotonics", "biomembrane", "membrane biology",
        "cellular", "bio", "neuroscience", "brain", "cognitive science", "genetic", "genomic", "stem cell", "embryology", "physiology",
        "zoology", "botany", "biodiversity", "plant (?:biology|science)", "insect science", "immunology",
    ],
    "醫藥與公衛": [
        "medicine", "medical", "health", "healthcare", "pharmacy", "pharmaceutical", "pharmacokinetics", "drug", "nursing", "clinical",
        "biomedical", "biomedicine", "nanomedicine", "dentistry", "dermatology", "dermatological", "psychiatry", "immunology",
        "immunopathology", "infectious", "infectiology", r"vaccin\w*", "pathology", "disease", "nutrition", "veterinary", "anatomy",
        "vector control", "sexology", "sexuality", "computer aided diagnosis", "e-therapy", "well-?being", "sports? (?:and exercise )?science",
        "physical activity", "human movement",
    ],
    "環境永續與能源": [
        "environment", "environmental", r"sustainab\w*", "energy", "energies", "renewable", "climate", "marine", "maritime", "coastal",
        "water", r"\w*hydrology", "groundwater", "flood", "hydrogen", "ecology", "geo-ecology", "ecological", "ecosystem", "biodiversity",
        "nature", "natural[- ]resource", "conservation", "waste", "recycling", "circular economy", "bioeconomy", "global change",
        "earth", "geo(?:science|logy|logical|graphy|graphic|matics|informatics|spatial|resources|metallurgy|chemistry)", "gis",
        "remote sensing", "cartography", "surveying", "mining", "mineral", "raw material",
    ],
    "農林食品": [
        r"agricultur\w*", "food", "forest", "forestry", "crop", "cropping", "animal", "aquaculture", "plant", "seed", "soil",
        "veterinary", "oenology",
    ],
    "社會科學": [
        "social", "society", "sociology", "political", "politics", "policy", "policymaking", "governance", "egovernance",
        "public (?:administration|management)", "international (?:relation|cooperation)", "psychology",
        "(?:international|sustainable) development", "governance and development", "anthropology", "migration", "human geography",
        "(?:european|area|global|gender|disability|policy|strategic|eurasian) studies", "european integration", "globali[sz]ation",
        "humanitarian", "peace", "conflict", "criminology", "criminal", "defence", "diversity", "inclusion", "displacement",
        "children", "communities", "border crossing", "sexual right", "intercultural",
    ],
    "人文與藝術": [
        "history", "language", r"\w*linguistic", "lexicography", "english", "translation", "literature", "literary", "writing", "rhetoric",
        "book", "cultural", "culture", "heritage", "archaeology", "museum", "museology", "archival", "folklore", "philosophy", "ethics",
        "humanities", "classics", "theology", "religion", "religious", "ministry", "(?:german|japanese) studies", "art", "design",
        "music", "musical", "opera", "jazz", "sound", "composition", "dance", "ballet", "theatre", "drama", "acting", "directing",
        "performance", "performing", r"film\w*", "cinema", "animation", "illustration", "interior architecture", r"creativ\w*",
    ],
    "教育": ["education", "educational", "teaching", "pedagogy"],
    "傳播媒體": [
        "media", "journalism", "communications?(?!s| technolog| engineering)", "television", "audio-?visual", r"film\w*", "cinema",
    ],
    "工程（綜合）": [r"\w*engineering", "^(?:technology|tech|stem)$"],
}

# 規則判斷錯的寫法（全部小寫）→ 直接指定分類；空清單＝看過了，太籠統或不是領域，所以不分類
EXCEPTIONS: dict[str, list[str]] = {
    # 「management」管的是自然資源、工程或公共事務，不是商管
    "waste management": ["環境永續與能源"],
    "flood risk management": ["環境永續與能源"],
    "integrated water management": ["環境永續與能源"],
    "environmental management": ["環境永續與能源"],
    "natural resource management": ["環境永續與能源"],
    "natural-resource management": ["環境永續與能源"],
    "natural resources management": ["環境永續與能源"],
    "sustainable management of natural resources": ["環境永續與能源"],
    "sustainable and innovative natural resource management": ["環境永續與能源"],
    "sustainable forest and nature management": ["環境永續與能源", "農林食品"],
    "coastal and marine engineering and management": ["土木建築", "環境永續與能源", "工程（綜合）"],
    "management and engineering of environment and energy": ["環境永續與能源", "工程（綜合）"],
    "risk assessment and management of civil infrastructures": ["土木建築"],
    "construction management": ["土木建築"],
    "public management": ["社會科學"],
    # 「data」「it」「regulation」是法律的題目
    "data law": ["法律"],
    "ip & data law": ["法律"],
    "intellectual property and data law": ["法律"],
    "it law": ["法律"],
    # 循環經濟、生物經濟是永續議題，不是經濟學
    "circular economy": ["環境永續與能源"],
    "bioeconomy": ["環境永續與能源", "生命科學與生技"],
    # 同一個字，別的意思
    "earthen architecture and construction": ["土木建築"],
    "urban and environmental sociology": ["社會科學"],
    "naval architecture": ["機械與航太", "工程（綜合）"],
    "nautical and maritime transport": ["機械與航太"],
    "maritime operations": ["機械與航太"],
    "maritime": ["機械與航太"],
    "marine engineering": ["機械與航太", "工程（綜合）"],
    "maritime engineering": ["機械與航太", "工程（綜合）"],
    "marine and maritime intelligent robotics": ["人工智慧", "機械與航太"],
    "advanced design of sustainable ships and offshore structures": ["機械與航太", "工程（綜合）"],
    "digital design and manufacturing": ["機械與航太"],
    "mechanics of sustainable materials and structures": ["機械與航太", "材料"],
    "medium and material-based art": ["人文與藝術"],
    "children's literature": ["人文與藝術"],
    "interpretation": ["人文與藝術"],
    "mission": ["人文與藝術"],
    "heritage conservation": ["人文與藝術"],
    "heritage of industry": ["人文與藝術"],
    "virtual environments": ["資訊工程"],
    "business psychology": ["商管", "社會科學"],
    "social and cultural psychology": ["社會科學"],
    "environmental psychology": ["社會科學"],
    "cultural geography": ["社會科學"],
    "human geography": ["社會科學"],
    "physiology and medicine of humans in space and extreme environments": ["生命科學與生技", "醫藥與公衛"],
    "plant health": ["農林食品"],
    "geoinformatics": ["資訊工程", "環境永續與能源"],
    "chemoinformatics": ["資訊工程", "化學與化工"],
    "teaching foreign languages in a multicultural environment": ["人文與藝術", "教育"],
    "teaching, designing and managing foreign language learning for a multicultural and inclusive environment": ["人文與藝術", "教育"],
    "data science of human multimodal communication": ["資料科學與分析", "人文與藝術"],
    "human multimodal communication": ["人文與藝術"],
    "multimodal technologies": ["人文與藝術"],
    "emergency care systems development and leadership": ["醫藥與公衛"],
    "intelligence": ["社會科學"],
    "security": ["社會科學"],
    "security/defence": ["社會科學"],
    "stem (science, technology, engineering and mathematics)": ["工程（綜合）"],
    # 太籠統，或不是領域
    "research": [],
    "research and innovation": [],
    "science": [],
    "natural sciences": [],
    "pure or applied sciences": [],
    "innovation": [],
    "theory": [],
    "transition": [],
    "production": [],
    "execution": [],
    "risks": [],
    "adaptation": [],
    "institutions": [],
    "digital tools": [],
    "regulation": [],
    "reliability": [],
    "safety": [],
    "sport": [],
    "sports": [],
    "sport studies": [],
    "sports administration": [],
    "sports integrity": [],
    "space-related academic programmes": ["物理與天文", "機械與航太"],
}

# 分類 → 搜尋時認得的說法（中文與縮寫）。長的英文（例如 computer science）不列：照舊當關鍵字比對領域就找得到
SEARCH_WORDS: dict[str, list[str]] = {
    "人工智慧": ["AI", "ML", "NLP", "人工智慧", "人工智能", "機器學習", "深度學習", "電腦視覺", "機器人"],
    "資訊工程": ["CS", "IT", "ICT", "資工", "資訊", "電腦", "電腦科學", "計算機", "軟體", "資安", "網路安全", "程式"],
    "資料科學與分析": ["DS", "資料科學", "資料分析", "數據", "統計", "大數據", "分析"],
    "商管": ["MBA", "商管", "商業", "商學", "商科", "商務", "管理", "企管", "企業管理", "國際企業", "行銷", "創業", "物流", "供應鏈", "人資", "電子商務", "觀光", "旅遊"],
    "財金與會計": ["財金", "財務", "金融", "會計", "銀行"],
    "經濟": ["經濟"],
    "法律": ["LLM", "法律", "法學", "國際法", "商業法", "人權", "智慧財產"],
    "電機電子": ["EE", "電機", "電子", "通訊", "光電", "半導體", "電力"],
    "機械與航太": ["機械", "航太", "航空", "汽車", "製造", "自動化", "造船"],
    "土木建築": ["土木", "建築", "都市", "交通", "營建"],
    "化學與化工": ["化學", "化工"],
    "材料": ["材料", "奈米"],
    "物理與天文": ["物理", "天文", "量子", "核能"],
    "數學": ["數學"],
    "生命科學與生技": ["生物", "生技", "生科", "生命科學", "神經科學", "基因"],
    "醫藥與公衛": ["醫學", "醫藥", "公衛", "公共衛生", "藥學", "護理", "健康", "牙醫", "獸醫", "營養"],
    "環境永續與能源": ["環境", "永續", "能源", "氣候", "海洋", "地球科學", "地質", "地理", "水資源"],
    "農林食品": ["農業", "食品", "林業", "森林"],
    "社會科學": [
        "社會科學", "社會", "政治", "國際關係", "心理", "公共政策", "公共行政", "人類學", "社工", "犯罪",
    ],
    "人文與藝術": [
        "人文", "歷史", "語言", "文化", "藝術", "設計", "文學", "哲學", "音樂", "美術", "電影", "考古", "宗教", "神學", "舞蹈", "戲劇",
    ],
    "教育": ["教育"],
    "傳播媒體": ["傳播", "新聞", "媒體"],
    "工程（綜合）": ["工程"],
}

# 先編譯好：前後都要是字的邊界，ai 才不會配到 sustainable
_PATTERNS = {tag: re.compile("|".join(rf"(?<!\w)(?:{word})s?(?!\w)" for word in words), re.IGNORECASE) for tag, words in RULES.items()}


def normalize(writing: str) -> str:
    """同一個寫法只差大小寫或前後空白時，算同一個。"""
    return writing.strip().lower()


def _tags_of(writing: str) -> list[str]:
    """一個寫法的分類：先看例外表，沒有才用規則。"""
    key = normalize(writing)
    if key in EXCEPTIONS:
        return EXCEPTIONS[key]
    return [tag for tag, pattern in _PATTERNS.items() if pattern.search(key)]


def tags_for(fields: list[str]) -> list[str]:
    """一筆獎學金的領域 → 分類，依分類清單的順序、不重複。"""
    found = {tag for field in fields for tag in _tags_of(field)}
    return [tag for tag in RULES if tag in found]


def is_unmapped(writing: str) -> bool:
    """規則和例外表都認不得，要人工補（例外表寫空清單的是看過了、決定不分類，不算）。"""
    return normalize(writing) not in EXCEPTIONS and not _tags_of(writing)


def count_writings(session: Session) -> list[tuple[str, int]]:
    """資料庫裡每個領域寫法出現在幾筆獎學金，多的在前；同一筆重複寫只算一次。"""
    counts = Counter(writing for fields in session.scalars(select(Scholarship.fields)) for writing in {normalize(f) for f in fields})
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))


# 報告裡要看的搜尋字
REPORT_QUERIES = ["AI", "資工", "商管", "法律", "德國 碩士"]


def report(session: Session, before_url: str | None = None) -> str:
    """只讀資料庫，給人檢查用（Markdown）：每個搜尋字的筆數與前 10 名，加上全部寫法的對照表。
    before_url：改規則前的伺服器網址（訪客身份），有給就把同一個搜尋字的舊結果列在前面比較。"""
    from app.features.scholarships.api import (
        list_scholarships,  # api 會匯入這個檔案，所以用到才匯入，避免互相匯入
    )

    lines = []
    for q in REPORT_QUERIES:
        results = {"現在": [(row.id, row.name) for row in list_scholarships(session, q=q).rows]}
        if before_url:
            old = httpx.get(f"{before_url}/api/scholarships", params={"q": q}, timeout=30).raise_for_status().json()["rows"]
            results = {"改前": [(row["id"], row["name"]) for row in old], **results}
        for label, rows in results.items():
            lines += [f"### 搜「{q}」{label}：{len(rows)} 筆", *(f"{n}. {i} {name}" for n, (i, name) in enumerate(rows[:10], 1)), ""]
    writings = count_writings(session)
    unmapped = [writing for writing, _ in writings if is_unmapped(writing)]
    lines += [f"### 全部寫法：{len(writings)} 種，還沒分類 {len(unmapped)} 種", "", "| 寫法 | 筆數 | 分類 |", "| --- | --- | --- |"]
    for writing, count in writings:
        lines.append(f"| {writing} | {count} | {'、'.join(tags_for([writing])) or ('（還沒分類）' if is_unmapped(writing) else '（不分類）')} |")
    return "\n".join(lines)


def main() -> int:
    if sys.argv[1:2] != ["report"]:
        print("用法：python -m app.features.scholarships.field_tags report [改前的伺服器網址]")
        return 2
    with SessionLocal() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))  # 資料庫直接擋掉任何寫入
        print(report(session, *sys.argv[2:3]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
