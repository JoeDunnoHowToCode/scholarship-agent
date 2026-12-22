"""核對提示詞的考題（issue #149）：真實案例，新舊提示詞各跑一次，印出對照表。會呼叫 AI、會花錢，不碰資料庫。

用法：
  uv run python scripts/verify_cases.py             第 5 版和第 6 版都跑
  uv run python scripts/verify_cases.py verify-6    只跑指定的版本

案例在 verify_cases.json：expected 是該不該算有依據；note 寫明哪些值或引用不是備份裡原本的樣子。
最後一個版本只要有一題和預期不同，就以結束碼 1 結束。答錯時改提示詞，不要改預期答案。
"""

import json
import sys
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Protocol

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 讓 python scripts/… 找得到 app

from app.core import prompts
from app.core.llm.base import StructuredLLM
from app.core.llm.gemini import GeminiLLM
from app.features.scholarships import verify
from app.shared.settings import settings

CASES_FILE = Path(__file__).with_name("verify_cases.json")
MAX_NTD = 1.0  # 每個版本跑一次的上限
NTD_PER_USD = 32


class PaidLLM(StructuredLLM, Protocol):
    def cost_usd(self) -> float: ...


def ask(cases: Sequence[dict[str, Any]], version: str, llm: PaidLLM, max_ntd: float) -> list[verify.ClaimVerdict | None]:
    """一題問一次（和只有一項要核對的頁面一樣），題目之間不會互相影響。"""
    prompt = prompts.load(version)
    answers = []
    for case in cases:
        if llm.cost_usd() * NTD_PER_USD >= max_ntd:
            raise SystemExit(f"{version} 已到費用上限 NT${max_ntd}，停下")
        field = case["field"]
        answers.append(verify.judge(llm, {field: (case["value"], case["evidence"])}, prompt).get(field))
    return answers


def run(cases: Sequence[dict[str, Any]], llms: Mapping[str, PaidLLM], max_ntd: float = MAX_NTD) -> int:
    # 每個版本用自己的 LLM，同時跑，省一半時間
    with ThreadPoolExecutor() as pool:
        jobs = {version: pool.submit(ask, cases, version, llm, max_ntd) for version, llm in llms.items()}
        results = {version: job.result() for version, job in jobs.items()}

    def word(supported: bool) -> str:
        return "過" if supported else "擋"

    print(f"| id | 欄位 | 值 | 預期 | {' | '.join(results)} | 最後一版的理由 |")
    print("|" + " --- |" * (5 + len(results)))
    leaked = blocked = 0
    for index, case in enumerate(cases):
        answers = [answers[index] for answers in results.values()]
        passed = [answer is not None and answer.supported for answer in answers]
        marks = [word(p) + ("" if p == case["expected"] else " ✗") for p in passed]
        leaked += passed[-1] and not case["expected"]
        blocked += case["expected"] and not passed[-1]
        value = case["value"] if len(case["value"]) <= 40 else case["value"][:40] + "…"
        reason = answers[-1].reason if answers[-1] else "沒有回答"
        print(f"| {case['id']} | {case['field']} | {value} | {word(case['expected'])} | {' | '.join(marks)} | {reason} |")
    cost = sum(llm.cost_usd() for llm in llms.values()) * NTD_PER_USD
    print(f"\n{list(results)[-1]}：共 {len(cases)} 題，不該放行 {leaked} 題、不該擋下 {blocked} 題；這次費用 NT${cost:.2f}")
    return 1 if leaked or blocked else 0


if __name__ == "__main__":
    versions = sys.argv[1:] or ["verify-5", verify.PROMPT_VERSION]
    sys.exit(run(
        json.loads(CASES_FILE.read_text(encoding="utf-8")),
        {version: GeminiLLM(settings.llm_model, settings.google_api_key) for version in versions},
    ))
