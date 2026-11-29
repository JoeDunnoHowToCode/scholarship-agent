"""PR 規則檢查（不用 AI）：見 docs/agent-workflow-plan.md 的「pr-policy 規則」。

check() 是純函式：輸入 PR 與它連到的 issue，回傳沒通過的規則清單（空清單代表全部通過）。
讀 GitHub 的部分放在檔案最後的 main()，和規則分開，規則才能用 pytest 測。
"""

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class PullRequest:
    body: str
    changed_files: list[str] = field(default_factory=list)
    added_lines: list[str] = field(default_factory=list)  # diff 裡新增的每一行（不含開頭的 +）


@dataclass(frozen=True)
class Issue:
    number: int
    body: str
    labels: list[str] = field(default_factory=list)


# GitHub 認得的關鍵字：Closes #7、Fixes #7、Resolves #7（大小寫、單複數都可以）
_CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.IGNORECASE)


def linked_issue_number(pr_body: str) -> int | None:
    """從 PR 內文找出它要關閉的 issue 編號；沒有就回傳 None。"""
    match = _CLOSING.search(pr_body)
    return int(match.group(1)) if match else None


# 有這兩個標籤之一，代表使用者授權過：approved＝使用者核准 agent 自己發現的 issue；
# from-plan＝issue 來自使用者核准過的計畫
AUTHORIZED_LABELS = {"approved", "from-plan"}


def check(pr: PullRequest, issue: Issue | None) -> list[str]:
    """回傳沒通過的規則，每項是「規則代號：原因」。"""
    failures: list[str] = []
    if linked_issue_number(pr.body) is None:
        failures.append("R1：PR 內文沒有連到 issue（要寫 Closes #編號）")
    if issue is not None and not AUTHORIZED_LABELS & set(issue.labels):
        failures.append(f"R2：issue #{issue.number} 沒有 approved 或 from-plan 標籤")
    return failures
