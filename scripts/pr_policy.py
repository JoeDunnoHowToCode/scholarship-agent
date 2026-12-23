"""PR 規則檢查（不用 AI）：見 docs/agent-workflow-plan.md 的「pr-policy 規則」。

check() 是純函式：輸入 PR 與它連到的 issue，回傳沒通過的規則清單（空清單代表全部通過）。
讀 GitHub 的部分放在檔案最後的 main()，和規則分開，規則才能用 pytest 測。
"""

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field


@dataclass(frozen=True)
class PullRequest:
    body: str
    title: str = ""
    changed_files: list[str] = field(default_factory=list)
    added_lines: list[str] = field(default_factory=list)  # diff 裡新增的每一行（不含開頭的 +）
    pyproject_added_lines: list[str] = field(default_factory=list)  # 只有 pyproject.toml 新增的行（R4 用）


@dataclass(frozen=True)
class Comment:
    author: str
    body: str


@dataclass(frozen=True)
class Issue:
    number: int
    body: str
    labels: list[str] = field(default_factory=list)
    author: str = ""
    owner: str = ""  # repo 擁有者；repo 是公開的，只有擁有者寫的字才算同意（R7）
    comments: list[Comment] = field(default_factory=list)


# GitHub 認得的關鍵字：Closes #7、Fixes #7、Resolves #7（大小寫、單複數都可以）
_CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", re.IGNORECASE)


def linked_issue_number(pr_body: str) -> int | None:
    """從 PR 內文找出它要關閉的 issue 編號；沒有就回傳 None。"""
    match = _CLOSING.search(pr_body)
    return int(match.group(1)) if match else None


# 有這個標籤，代表使用者已同意、可以動工（ADR-161）：issue 來自核准過的計畫，
# 或是 agent 自己發現、使用者在對話裡同意後才換上的（同意的原話記在 issue）
AUTHORIZED_LABEL = "from-plan"

# 門檻 1（資料庫結構）與門檻 6（新增套件）會改到的檔案：改到就要在 issue 宣告
THRESHOLD_PATHS = ("backend/migrations/versions/", "backend/uv.lock", "frontend/package-lock.json")

# 段落裡只寫這些，當作沒寫
_EMPTY = {"", "無", "-", "n/a", "none"}


# 門檻 9＋12（降低檢查標準）：新增這些字樣，代表某個檢查被關掉或略過
SUPPRESSIONS = re.compile(r"#\s*type:\s*ignore|#\s*noqa|pytest\.mark\.skip|@ts-ignore|eslint-disable")
# 改到這些檢查設定檔也算
CHECK_CONFIG_PATHS = (".github/workflows/", ".importlinter", ".dependency-cruiser", "frontend/.dependency-cruiser")
# pyproject.toml 同時放套件和 ruff / mypy 設定；只有新增「放寬」類的設定行才算
_LOOSENING = re.compile(r"ignore|disable_error_code|strict\s*=\s*false", re.IGNORECASE)


# 門檻 11（UI 改變）：改到這些就要在 PR 內文附「## 截圖」段落，
# 照固定三欄位（在哪裡看、檔案位置、內容）寫清楚（issue #153）
UI_PATHS = ("frontend/src/pages/", "frontend/src/components/")
SCREENSHOT_FIELDS = ("在哪裡看", "檔案位置", "內容")
# 「在哪裡看」要說明是 Orca 內嵌對照頁或對話貼圖，不能只寫 open /path/
_SCREENSHOT_CHANNEL = re.compile(r"orca.*對照頁|對話貼圖", re.IGNORECASE)
# PR 範本的註解裡有欄位範例，讀欄位前要先拿掉，才不會把範例當成已填（issue #160）
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)

# PR 標題必須符合「<英文type>: <繁體中文說明>」（例如 feat: 新增... 或 fix(ui): 修正...）
_CONVENTIONAL_TITLE = re.compile(
    r"^(?:feat|fix|docs|style|refactor|test|chore|ci|build|perf)(?:\([a-z0-9._-]+\))?:\s+.*[\u4e00-\u9fff].*$"
)


def section(body: str, title: str) -> str:
    """取出 markdown 裡「## title」底下的文字，到下一個「## 」為止；沒有這段就回傳空字串。"""
    match = re.search(rf"^##\s*{re.escape(title)}\s*$(.*?)(?=^##\s|\Z)", body, re.MULTILINE | re.DOTALL)
    return match.group(1).strip() if match else ""


def _declared(body: str, title: str) -> bool:
    return section(body, title).lower() not in _EMPTY


# R7（ADR-168）：PR 範本的「## 計畫外的改動」，每項要寫「使用者同意：「原句」」
EXTRA_SECTION = "計畫外的改動"
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_LIST_MARKER = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
_CONSENT = re.compile(r"使用者同意\s*[:：]\s*「(.+)」")  # 貪婪比對：原句裡面可以再有「」

_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)
_EXTRA_MENTION = re.compile(r"計[畫劃]外")


def _extra_changes(pr_body: str) -> list[str]:
    """「計畫外的改動」列的每一項；沒縮排的一行是新的一項，縮排的行接在上一項後面。寫「無」回傳空清單。"""
    items: list[str] = []
    for line in section(_HTML_COMMENT.sub("", pr_body), EXTRA_SECTION).splitlines():
        if not line.strip():
            continue
        if items and line[0].isspace():
            items[-1] += "\n" + line.strip()
        else:
            items.append(_LIST_MARKER.sub("", line.strip()))
    return [item for item in items if item.rstrip("。").lower() not in _EMPTY]


# 引用太短就證明不了什麼：「做」在「## 做法」裡就找得到
MIN_QUOTE_CHARS = 4


def contains_quote(quote: str, texts: list[str]) -> bool:
    """引用是否逐字出現在任一段文字裡；空白與換行的差異不算。"""
    needle = "".join(quote.split())
    return len(needle) >= MIN_QUOTE_CHARS and any(needle in "".join(text.split()) for text in texts)


def owner_comments(comments: list[Comment], owner: str) -> list[str]:
    """只留下 repo 擁有者寫的留言。"""
    return [c.body for c in comments if owner and c.author == owner]


def _check_extra_changes(pr: PullRequest, issue: Issue | None) -> list[str]:
    approvals: list[str] = []
    if issue is not None:
        approvals = owner_comments([Comment(issue.author, issue.body), *issue.comments], issue.owner)
    failures: list[str] = []
    items = _extra_changes(pr.body)
    # section() 只讀第一段，重複的標題會讓後面列的改動沒人檢查
    headings = re.findall(rf"^##\s*{EXTRA_SECTION}\s*$", _HTML_COMMENT.sub("", pr.body), re.MULTILINE)
    if len(headings) > 1:
        failures.append(f"R7：「## {EXTRA_SECTION}」出現 {len(headings)} 次，請合併成一段")
    # 這一欄沒列，內文卻提到計畫外。先拿掉註解、程式碼與欄位標題，才不會抓到範本或規則說明
    prose = _CODE.sub("", _HTML_COMMENT.sub("", pr.body))
    prose = re.sub(rf"^##\s*{EXTRA_SECTION}\s*$", "", prose, flags=re.MULTILINE)
    if not items and _EXTRA_MENTION.search(prose):
        failures.append(
            f"R7：內文提到「計畫外」，但「## {EXTRA_SECTION}」沒有列出來"
            "（有就列進去並附同意；只是在說明這條規則就用 ` 包起來）"
        )
    for item in items:
        consent = _CONSENT.search(item)
        if consent and not contains_quote(consent.group(1), approvals):
            failures.append(
                f"R7：「{consent.group(1)}」不在 issue 內文或 repo 擁有者的留言裡"
                f"（要逐字，至少 {MIN_QUOTE_CHARS} 個字；太短就連前後文一起引用）"
            )
        elif not consent:
            failures.append(f"R7：計畫外的改動「{item[:40]}」沒有附「使用者同意：「原句」」")
    return failures


def screenshot_field(text: str, name: str) -> str:
    """從「## 截圖」段落找出「- <欄位>：值」那行的值；沒寫或空行回傳空字串。"""
    # 允許 - 或 * 開頭、全形或半形冒號，值寫在同一行
    match = re.search(rf"^[ \t]*[-*][ \t]*{re.escape(name)}[ \t]*[：:][ \t]*(.*)$", text, re.MULTILINE)
    return match.group(1).strip() if match else ""


def _screenshot_failures(body: str) -> list[str]:
    """檢查 R5 的固定三欄位：都要有非空值，且「在哪裡看」要寫明 Orca 對照頁或對話貼圖。"""
    shots = section(_HTML_COMMENT.sub("", body), "截圖")
    problems: list[str] = []
    for name in SCREENSHOT_FIELDS:
        value = screenshot_field(shots, name)
        if value.lower() in _EMPTY:
            problems.append(f"「{name}」")
    where = screenshot_field(shots, "在哪裡看")
    if where and not _SCREENSHOT_CHANNEL.search(where):
        problems.append("「在哪裡看」未說明是 Orca 對照頁或對話貼圖")
    return problems


def check(pr: PullRequest, issue: Issue | None) -> list[str]:
    """回傳沒通過的規則，每項是「規則代號：原因」。"""
    failures: list[str] = []
    if linked_issue_number(pr.body) is None:
        failures.append("R1：PR 內文沒有連到 issue（要寫 Closes #編號）")
    if issue is not None and AUTHORIZED_LABEL not in issue.labels:
        failures.append(f"R2：issue #{issue.number} 沒有 from-plan 標籤（使用者在對話同意後才能換上）")
    touched = [f for f in pr.changed_files if f.startswith(THRESHOLD_PATHS)]
    if issue is not None and touched and not _declared(issue.body, "需要核准的項目"):
        failures.append(f"R3：改到 {', '.join(touched)}，但 issue 的「需要核准的項目」沒寫")
    if issue is not None and _weakens_checks(pr) and not _declared(issue.body, "檢查變更"):
        failures.append("R4：PR 放寬或略過了檢查，但 issue 的「檢查變更」沒寫理由")
    ui_changed = any(f.startswith(UI_PATHS) or f.endswith(".css") for f in pr.changed_files)
    if ui_changed:
        problems = _screenshot_failures(pr.body)
        if problems:
            failures.append(f"R5：改到 UI，但 PR 內文的「## 截圖」{'、'.join(problems)}（固定欄位：在哪裡看、檔案位置、內容）")
    if not _CONVENTIONAL_TITLE.match(pr.title.strip()):
        failures.append("R6：PR 標題須符合「<英文type>: <繁體中文說明>」（例如 feat: 新增...）")
    failures += _check_extra_changes(pr, issue)
    return failures


def _weakens_checks(pr: PullRequest) -> bool:
    if any(SUPPRESSIONS.search(line) for line in pr.added_lines):
        return True
    if any(f.startswith(CHECK_CONFIG_PATHS) for f in pr.changed_files):
        return True
    # 只看 pyproject.toml 自己新增的行；其他檔案的 errors="ignore" 之類是正常程式碼（issue #7）
    return any(_LOOSENING.search(line) for line in pr.pyproject_added_lines)


def added_lines(patch: str) -> list[str]:
    """從 GitHub 給的 diff（patch）取出新增的行：以 + 開頭、但不是檔頭的 +++。"""
    return [line[1:] for line in patch.splitlines() if line.startswith("+") and not line.startswith("+++")]


# ---- 以下是讀 GitHub 的部分（在 GitHub Actions 裡跑），規則都在上面 ----


def _gh(path: str) -> object:
    """用 gh CLI 呼叫 GitHub API；GitHub Actions 的機器已經裝好 gh，用 GH_TOKEN 驗證。"""
    out = subprocess.run(["gh", "api", "--paginate", "--slurp", path], check=True, capture_output=True, text=True)
    pages = json.loads(out.stdout)
    # --slurp 把每一頁包成清單；清單型的回應要攤平，單一物件就取第一頁
    return [item for page in pages for item in page] if isinstance(pages[0], list) else pages[0]


def fetch_comments(repo: str, issue_number: int) -> list[Comment]:
    """讀 issue 的所有留言（誰寫的、寫什麼）。"""
    data = _gh(f"repos/{repo}/issues/{issue_number}/comments")
    assert isinstance(data, list)
    return [Comment(author=(c.get("user") or {}).get("login", ""), body=c.get("body") or "") for c in data]


def main() -> int:
    repo = os.environ["GITHUB_REPOSITORY"]
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
        pr_event = json.load(f)["pull_request"]
    files = _gh(f"repos/{repo}/pulls/{pr_event['number']}/files")
    assert isinstance(files, list)
    pr = PullRequest(
        body=pr_event.get("body") or "",
        title=pr_event.get("title") or "",
        changed_files=[f["filename"] for f in files],
        added_lines=[line for f in files for line in added_lines(f.get("patch", ""))],
        pyproject_added_lines=[
            line for f in files if f["filename"].endswith("pyproject.toml") for line in added_lines(f.get("patch", ""))
        ],
    )
    issue = None
    number = linked_issue_number(pr.body)
    if number is not None:
        data = _gh(f"repos/{repo}/issues/{number}")
        assert isinstance(data, dict)
        issue = Issue(
            number=number,
            body=data.get("body") or "",
            labels=[label["name"] for label in data["labels"]],
            author=(data.get("user") or {}).get("login", ""),
            owner=repo.split("/")[0],
            comments=fetch_comments(repo, number),
        )
    failures = check(pr, issue)
    for failure in failures:
        print(f"::error::{failure}")  # GitHub 會把 ::error:: 開頭的行標成紅色錯誤
    if not failures:
        print("pr-policy：R1–R7 全部通過")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
