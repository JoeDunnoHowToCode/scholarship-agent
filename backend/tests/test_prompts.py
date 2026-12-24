"""提示詞放在檔案裡（ADR-088）：搬過去之後，送給 AI 的文字必須一字不差。"""

import difflib
import hashlib
import re
from itertools import pairwise

import pytest

from app.core import prompts
from app.features.documents import transcribe
from app.features.matching import score
from app.features.scholarships import extract, verify
from app.features.search import ask, index
from app.features.sources import pick

# 每個提示詞填入固定的範例值後，算出來的雜湊。這些雜湊是搬家前（11-08）用程式裡的字串常數算的：
# 只要檔案裡的文字和原本差一個字，雜湊就不同，測試就會失敗
SAMPLE = {
    "text": "<text>", "name": "<name>", "categories": "<categories>", "claims": "<claims>",
    "scholarship": "<scholarship>", "applicant": "<applicant>", "tables": "<tables>", "chunks": "<chunks>",
    "today": "<today>", "question": "<question>", "context": "<context>", "url": "<url>",
    "max_picks": "<max_picks>", "links": "<links>",
}
PINNED = {
    # 版本號: (要填的變數, 搬家前的雜湊)
    "extract-12": (["text"], "8e7e922092530e4b426171c140210c9404fcf5adaf246e6869e6cf7e852a8467"),
    "outline-8": (["text"], "e20da5a4d5c5b4693fb9fb272dfe9dea06f8d0e9dc84431206b9612653ac6d26"),
    "section-12": (["name", "categories", "text"], "ca11ce63d69eeca4f91e59624f89f4d68b5e853f0edb6347ddd0aa32aad682e1"),
    "amounts-1": (["text"], "d528395a24c14fe6d1c0fd4b11236ead72917dcdb0c8f452d969f27c33b15382"),
    "verify-5": (["claims"], "c796eaa0ae4bcfbc3f6d8cca8efd1ddba81c4e1e3246696d3b93377693280bcf"),
    "score-4": (["scholarship", "applicant"], "6263a6eec57d97a0b58501bc22b9bff19266f050676eaa41c60ea51582ee19da"),
    "table-1": (["tables"], "2e417baa52ecda87d4cfeef08821ff68739907c30e1eba206d922f65452dc283"),
    "topics-1": (["chunks"], "2aa825d256ad85387face8ad1c16e5d50a9611e1ea432dd3fc861db8bbc94049"),
    "route-2": (["today", "question"], "6ec9360170c81f842ea04d325c3928e02f9d9649118d7fb0130ee6d8941c8af6"),
    "answer-2": (["question", "context"], "a193b84bc9922fdc55a3d478d6c1d5c229f0eb2fa15374f611698a783fbc045f"),
    "links-1": (["name", "url", "max_picks", "links"], "217539386476274e52a4ee3fb32cb7a49f3db8c71d85f7bf9800fdda2c125a90"),
    "transcribe-1": ([], "016a4879a5be8be4a133ba78c3cb5d24343ee66791377070baa5f81503380154"),  # 直接送出，不填變數
}


@pytest.mark.parametrize("version", list(PINNED))
def test_prompt_file_renders_exactly_as_before(version: str) -> None:
    keys, pinned = PINNED[version]
    template = prompts.load(version)
    rendered = template.format(**{key: SAMPLE[key] for key in keys}) if keys else template
    assert hashlib.sha256(rendered.encode()).hexdigest() == pinned


def test_modules_use_the_file_matching_their_version() -> None:
    # 程式裡的版本號（快取鍵）和實際送出的提示詞必須是同一份：版本號換了，文字一定跟著換
    pairs = [
        (extract.PROMPT_VERSION, extract.EXTRACT_PROMPT),
        (extract.OUTLINE_VERSION, extract.OUTLINE_PROMPT),
        (extract.SECTION_VERSION, extract.SECTION_PROMPT),
        (extract.AMOUNTS_VERSION, extract.AMOUNTS_PROMPT),
        (verify.PROMPT_VERSION, verify.PROMPT),
        (score.PROMPT_VERSION, score.PROMPT),
        (index.TABLE_VERSION, index.TABLE_PROMPT),
        (index.TOPIC_VERSION, index.TOPIC_PROMPT),
        (ask.ROUTE_VERSION, ask.ROUTE_PROMPT),
        (ask.ANSWER_VERSION, ask.ANSWER_PROMPT),
        (pick.PROMPT_VERSION, pick.PROMPT),
        (transcribe.PROMPT_VERSION, transcribe.PROMPT),
    ]
    for version, text in pairs:
        assert text == prompts.load(version), version


def prompt_versions() -> dict[str, list[int]]:
    """每種提示詞有哪些版號，由小到大，例如 {"extract": [12, 13, 14]}。"""
    versions: dict[str, list[int]] = {}
    for path in prompts.PROMPTS_DIR.glob("*/*.md"):
        versions.setdefault(path.parent.name, []).append(int(path.stem))
    return {name: sorted(numbers) for name, numbers in versions.items()}


def test_prompt_versions_have_no_gaps() -> None:
    # 舊版要留著（ADR-088）：中間缺號代表有一版被刪掉了（#142 刪過 extract/14.md）
    for name, numbers in prompt_versions().items():
        missing = set(range(numbers[0], numbers[-1] + 1)) - set(numbers)
        assert not missing, f"{name} 缺少版號 {sorted(missing)}"


def shared_ratio(old: tuple[str, int], new: tuple[str, int]) -> float:
    """兩份提示詞相同的行數，除以比較短那一份的行數（1.0 代表短的那份整份都在長的裡面）。

    用短的那份當分母，檔案大幅加長或縮短時分數才不會跟著掉；
    空行和只有變數的行（例如 {text}）每種提示詞都有，不能算相同。
    """
    # 直接讀檔，不用 prompts.load：它會記住載入過的版本，影響 identify 的測試
    before, after = (
        [
            line
            for line in (prompts.PROMPTS_DIR / name / f"{number}.md").read_text(encoding="utf-8").splitlines()
            if line.strip() and not re.fullmatch(r"\{\w+\}", line.strip())
        ]
        for name, number in (old, new)
    )
    blocks = difflib.SequenceMatcher(None, before, after).get_matching_blocks()
    return sum(block.size for block in blocks) / min(len(before), len(after))


# 2026-12-23 實測：正常改版最低 0.50（verify 5→6、agent-university 1→2），#142 放錯的那次是 0。
# extract 和 section 共用很多規則，這兩種互相放錯時分數也很高，這個檢查抓不到
MIN_SHARED = 0.4


def test_each_prompt_version_resembles_the_previous_one() -> None:
    for name, numbers in prompt_versions().items():
        for old, new in pairwise(numbers):
            ratio = shared_ratio((name, old), (name, new))
            assert ratio >= MIN_SHARED, f"{name}-{new} 和 {name}-{old} 只有 {ratio:.2f} 相同，內容可能放錯檔"


def test_misplaced_prompt_is_caught() -> None:
    # #142 真的發生過：把 extract/13.md 的內容放進 outline/14.md，等於拿它和 outline/13.md 比
    assert shared_ratio(("outline", 13), ("extract", 13)) < MIN_SHARED


def test_verify_uses_version_7_and_version_6_stays_for_comparison() -> None:
    # issue #162：第 7 版加問金額與截止日是不是這一筆的；第 6 版留著，scripts/verify_cases.py 才能並排比較
    assert verify.PROMPT_VERSION == "verify-7"
    sent = verify.PROMPT.format(claims="- nationality：值 = all；引用 = 「EU and non-EU」", name="Main Award")
    assert prompts.identify(sent) == "verify-7"  # 費用紀錄認得出新版
    assert prompts.load("verify-6") != verify.PROMPT


def test_unknown_version_raises() -> None:
    with pytest.raises(FileNotFoundError):
        prompts.load("extract-999")


def test_identify_finds_the_version_from_the_sent_text() -> None:
    # 費用紀錄要記「哪個提示詞的哪一版」：從實際送出的文字（已經填好變數）認出來，呼叫的地方不用改
    sent = pick.PROMPT.format(name="MULTICOM", url="https://example.eu", max_picks=3, links="- Apply | /apply")
    assert prompts.identify(sent) == "links-1"
    # 結構化輸出重試時會在後面附上錯誤說明，還是認得出來
    assert prompts.identify(sent + "\n\n上一次的回答不符合格式") == "links-1"
    # 沒有變數的提示詞（PDF 轉錄）照樣認得
    assert prompts.identify(transcribe.PROMPT) == "transcribe-1"
    # 不是任何提示詞
    assert prompts.identify("hello") is None
