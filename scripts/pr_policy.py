"""PR 規則檢查（不用 AI）：見 docs/agent-workflow-plan.md 的「pr-policy 規則」。

check() 是純函式：輸入 PR 與它連到的 issue，回傳沒通過的規則清單（空清單代表全部通過）。
讀 GitHub 的部分放在檔案最後的 main()，和規則分開，規則才能用 pytest 測。
"""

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


def check(pr: PullRequest, issue: Issue | None) -> list[str]:
    """回傳沒通過的規則，每項是「規則代號：原因」。"""
    return []
