"""「是不是這一筆獎學金」的考題（issue #162）：真實題目，用正式的核對函式與提示詞。會呼叫 AI、會花錢；資料庫只讀。

用法：
  uv run python scripts/award_cases.py [--first N] [--snapshot-dir 路徑] [--max-ntd 2]

題目在 award_cases.json：expected 是該不該過；note 寫錯在哪裡。前後文從資料庫登記的快照原文取，題目檔只放引用。
錯的至少抓到 16 題、對的最多誤擋 1 題才算過，否則以結束碼 1 結束。答錯時改提示詞，不要改預期答案。
"""

import argparse
import json
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.core.llm.gemini import GeminiLLM, LLMError
from app.features.scholarships import verify
from app.features.scholarships.extract import snapshot_text
from app.features.scholarships.schemas import (
    AmountDraft,
    ScholarshipDraft,
    SummarySentence,
    WindowDraft,
)
from app.features.scholarships.summary import CHECK_VERSION, check_sentences
from app.features.sources import fetch
from app.shared.db import SessionLocal
from app.shared.settings import settings
from scripts.verify_cases import NTD_PER_USD, PaidLLM

CASES_FILE = Path(__file__).with_name("award_cases.json")
NEED_CAUGHT = 16
MAX_BLOCKED = 1
WORKERS = 2  # 同時問幾題


def ask(case: dict[str, Any], page: str, llm: PaidLLM) -> tuple[bool, str]:
    """一題問一次；和正式流程走同一個函式，組出來的問題才會一樣。回傳（過了沒, 理由）。"""
    if case["field"] == "summary":
        status = check_sentences(llm, [SummarySentence(**case["item"])], page, case["name"])[0]
        return status == "supported", status
    # model_construct：題目只放判斷歸屬用得到的欄位，不檢查其他必填欄位
    values: dict[str, Any] = {"name": case["name"], "how_to_apply": case.get("how_to_apply", "unclear"),
                              "amounts": [], "windows": []}
    draft = ScholarshipDraft.model_construct(**values)
    if case["field"] == "amount":
        draft.amounts = [AmountDraft(**case["item"])]
    else:
        window: dict[str, Any] = case["item"]
        draft.windows = [WindowDraft.model_construct(**window)]
    to_ask = verify.award_claims(draft, ["supported"] * len(draft.amounts), range(len(draft.windows)))
    answers = list(verify.judge(llm, to_ask, name=case["name"], source=page).values())
    return (answers[0].supported, answers[0].reason) if answers else (False, "沒有回答")


def run(cases: Sequence[dict[str, Any]], pages: Sequence[str], llms: Sequence[PaidLLM], need: int, max_ntd: float) -> int:
    def share(worker: int) -> dict[int, tuple[bool, str]]:
        """每個 LLM 分到隔幾題拿一題；費用上限平均分。"""
        found = {}
        for index in range(worker, len(cases), len(llms)):
            if llms[worker].cost_usd() * NTD_PER_USD >= max_ntd / len(llms):
                raise SystemExit(f"已到費用上限 NT${max_ntd}，停下")
            found[index] = ask(cases[index], pages[index], llms[worker])
        return found

    with ThreadPoolExecutor() as pool:
        answers = {index: answer for part in pool.map(share, range(len(llms))) for index, answer in part.items()}
    print("| id | 欄位 | 內容 | 預期 | 結果 | 理由 |\n" + "|" + " --- |" * 6)
    for index, case in enumerate(cases):
        passed, reason = answers[index]
        content = case["item"].get("text") or case["item"]["evidence"]
        mark = ("過" if passed else "擋") + ("" if passed == case["expected"] else " ✗")
        print(f"| {case['id']} | {case['field']} | {' '.join(content.split())[:50]} | "
              f"{'過' if case['expected'] else '擋'} | {mark} | {reason} |")
    wrong = [i for i, c in enumerate(cases) if not c["expected"]]
    right = [i for i, c in enumerate(cases) if c["expected"]]
    caught, blocked = sum(not answers[i][0] for i in wrong), sum(not answers[i][0] for i in right)
    cost = sum(llm.cost_usd() for llm in llms) * NTD_PER_USD
    print(f"\n{verify.PROMPT_VERSION}、{CHECK_VERSION}：錯的抓到 {caught}／{len(wrong)}、"
          f"對的誤擋 {blocked}／{len(right)}；這次費用 NT${cost:.2f}")
    return 0 if caught >= need and blocked <= MAX_BLOCKED else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="核對「是不是這一筆獎學金」的考題")
    parser.add_argument("--first", type=int, help="只跑前 N 題（先試費用）")
    parser.add_argument("--snapshot-dir", type=Path, help="快照資料夾；在 worktree 裡要指到主 checkout 的")
    parser.add_argument("--max-ntd", type=float, default=2.0, help="這次的費用上限（新台幣）")
    args = parser.parse_args()
    if args.snapshot_dir:
        fetch.SNAPSHOT_DIR = args.snapshot_dir
    cases = json.loads(CASES_FILE.read_text(encoding="utf-8"))[: args.first]
    with SessionLocal() as session:
        session.execute(text("set transaction read only"))
        pages = [snapshot_text(session, c["source"], c["snapshots"]) for c in cases]
    llms = [GeminiLLM(settings.llm_model, settings.google_api_key) for _ in range(WORKERS)]
    try:
        return run(cases, pages, llms, NEED_CAUGHT, args.max_ntd)
    except LLMError as error:
        sys.exit(f"AI 呼叫失敗，停下、不重試：{str(error)[:300]}")  # 例如 429 已達花費上限


if __name__ == "__main__":
    sys.exit(main())
