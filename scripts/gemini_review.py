"""Gemini PR 單次審查腳本（只用 Python 標準函式庫，對齊 scripts/pr_policy.py）。"""

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pr_policy import Comment, contains_quote, fetch_comments, owner_comments

# 經 Google /v1beta/models 實查確認的免費額度模型鏈（強到弱；撞 429/404/503 自動往下跳）
DEFAULT_MODELS: tuple[str, ...] = (
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3-flash-preview",
    "gemini-3.5-flash-lite",
)
_FALLBACK_HTTP_CODES = {404, 429, 503}

# 這些 lockfile 動輒數千行，送進 AI 會浪費 TPM 且沒有審查價值
_EXCLUDED_SUFFIXES = ("uv.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock")
_DIFF_HEADER = re.compile(r"(?=^diff --git )", re.MULTILINE)
_JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_PATH_TOKEN = re.compile(r"(?<![A-Za-z0-9_.-])(\.?[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)")


def filter_diff(raw_diff: str, max_chars: int = 120_000) -> str:
    """移除 lockfile 的 diff 區塊，並在總長度超過 max_chars 時截斷以防撞 250K TPM。"""
    chunks = [c for c in _DIFF_HEADER.split(raw_diff) if c]
    kept: list[str] = []
    for chunk in chunks:
        first_line = chunk.splitlines()[0] if chunk else ""
        # diff --git a/<path> b/<path>
        parts = first_line.split()
        target = parts[3][2:] if len(parts) >= 4 and parts[3].startswith("b/") else ""
        if target.endswith(_EXCLUDED_SUFFIXES):
            continue
        kept.append(chunk)
    combined = "".join(kept)
    if len(combined) > max_chars:
        return combined[:max_chars] + "\n... [truncated]\n"
    return combined


def extract_referenced_paths(changed_files: list[str], diff: str, repo_root: Path) -> list[str]:
    """從 diff 文字擷取提及且存在於 repo_root 內的外部檔案路徑（排除已在 changed_files 與越界路徑）。"""
    root_resolved = repo_root.resolve()
    changed_set = set(changed_files)
    found: list[str] = []
    seen: set[str] = set()

    for match in _PATH_TOKEN.finditer(diff):
        raw = match.group(1).lstrip("./") if match.group(1).startswith("./") else match.group(1)
        if not raw or raw in changed_set or raw in seen or raw.endswith(_EXCLUDED_SUFFIXES):
            continue
        candidate = (root_resolved / raw).resolve()
        if root_resolved not in candidate.parents or not candidate.is_file():
            continue
        rel = candidate.relative_to(root_resolved).as_posix()
        if rel in changed_set or rel in seen:
            continue
        seen.add(rel)
        found.append(rel)
    return found


def _git_grep_files(term: str, repo_root: Path) -> list[str]:
    """用 git grep -l 找出引用指定關鍵字的檔案（無命中時回傳空清單）。"""
    proc = subprocess.run(
        ["git", "grep", "-l", "-F", term],
        cwd=repo_root,
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def collect_context_bundle(
    changed_files: list[str],
    diff: str,
    repo_root: Path,
    *,
    grep_runner: Callable[[str, Path], list[str]] = _git_grep_files,
    max_chars: int = 30_000,
    per_file_chars: int = 4_000,
    max_grep_files: int = 5,
) -> str:
    """預抓 AGENTS.md、diff 註解提及檔與 git grep 引用檔，供單次 Gemini 審查做跨檔比對。"""
    changed_set = set(changed_files)
    candidates: list[str] = []
    seen: set[str] = set()

    def _add(rel: str) -> None:
        if not rel or rel in changed_set or rel in seen or rel.endswith(_EXCLUDED_SUFFIXES):
            return
        seen.add(rel)
        candidates.append(rel)

    if (repo_root / "AGENTS.md").is_file():
        _add("AGENTS.md")

    for ref in extract_referenced_paths(changed_files, diff, repo_root):
        _add(ref)

    grep_added = 0
    for f in changed_files:
        stem = Path(f).stem
        if len(stem) < 3 or stem in {"__init__", "index", "main", "utils", "types"}:
            continue
        for hit in grep_runner(stem, repo_root):
            if hit in changed_set or hit in seen or hit.endswith(_EXCLUDED_SUFFIXES):
                continue
            _add(hit)
            grep_added += 1
            if grep_added >= max_grep_files:
                break
        if grep_added >= max_grep_files:
            break

    blocks: list[str] = []
    used_chars = 0
    for rel in candidates:
        path = repo_root / rel
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if len(content) > per_file_chars:
            content = content[:per_file_chars] + "\n... [truncated]\n"
        block = f"### `{rel}`\n```\n{content}\n```\n"
        if used_chars + len(block) > max_chars:
            remaining = max_chars - used_chars
            if remaining > 80:
                blocks.append(block[:remaining] + "\n... [truncated]\n")
            break
        blocks.append(block)
        used_chars += len(block)

    return "\n".join(blocks)


def extract_json(raw: str) -> dict[str, Any]:
    """從 Gemini 回傳文字擷取 JSON 物件；支援純 JSON 或 ```json``` 區塊。"""
    text = raw.strip()
    if not text:
        raise ValueError("Gemini 回傳為空")
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        match = _JSON_FENCE.search(text)
        if not match:
            preview = text[:200].replace("\n", "\\n")
            raise ValueError(f"無法解析 Gemini JSON（前 200 字：{preview}）") from None
        try:
            parsed = json.loads(match.group(1))
        except json.JSONDecodeError as exc:
            preview = text[:200].replace("\n", "\\n")
            raise ValueError(f"無法解析 Gemini JSON：{exc}（前 200 字：{preview}）") from exc
    if not isinstance(parsed, dict):
        raise TypeError("Gemini 回傳的 JSON 根節點必須是物件")
    return parsed


@dataclass(frozen=True)
class Finding:
    category: str
    file: str
    line: int | None
    impact: int
    likelihood: int
    detail: str
    suggestion: str = ""

    @property
    def score(self) -> int:
        return self.impact * self.likelihood


@dataclass(frozen=True)
class ReviewResult:
    summary: str
    blocking: list[Finding]
    recorded: list[Finding]
    ignored_count: int
    verdict: Literal["PASS", "FAIL"]
    model: str
    changes: list[dict[str, Any]] = field(default_factory=list)  # AI 列的每項改動與 issue 原句


# 對應原本 Claude 審查的五類（ADR-167）：是真的問題就要修，3 分以上就擋，不等到一般門檻 6 分
MUST_FIX_CATEGORIES = frozenset({"scope", "missed-update", "new-convention", "correctness", "weakened-test"})
MUST_FIX_THRESHOLD = 3


def _find_unquoted_changes(payload: dict[str, Any], issue_texts: list[str]) -> list[Finding]:
    """AI 列出的主要改動裡，找不到 issue 原句的都列為 scope 問題；原句存不存在由程式確認，不信 AI 說的。"""
    changes = payload.get("changes")
    if not isinstance(changes, list) or not all(isinstance(c, dict) for c in changes):
        raise TypeError("changes 必須是物件的陣列")
    # AI 抄寫時常漏掉反引號，兩邊都拿掉再比；R7 會擋人，仍然要逐字
    plain_texts = [text.replace("`", "") for text in issue_texts]
    findings: list[Finding] = []
    for change in changes:
        quote = str(change.get("issue_quote") or "").strip()
        # 測試、文件與必要的實作細節，issue 不會逐字寫
        if change.get("kind") == "supporting" or contains_quote(quote.replace("`", ""), plain_texts):
            continue
        reason = f"AI 引用的「{quote}」不在 issue 裡" if quote else "AI 找不到對應的 issue 原句"
        findings.append(
            Finding(
                category="scope",
                file=str(change.get("file") or "?"),
                line=None,
                impact=2,
                likelihood=2,
                detail=f"「{change.get('summary') or '（沒有說明）'}」可能是 issue 沒寫的改動：{reason}",
                suggestion="確實是計畫外就列進 PR 的「計畫外的改動」並取得使用者同意，或移出這個 PR",
            )
        )
    return findings


def _validate_rating(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 3):
        raise ValueError(f"{name} 必須是 1 到 3 的整數，收到：{value!r}")
    return value


def is_docs_only(changed_files: list[str]) -> bool:
    """判斷是否所有改動檔案皆為 Markdown 文件（純文件 PR 不阻擋非安全類建議）。"""
    return bool(changed_files) and all(f.lower().endswith(".md") for f in changed_files)


def evaluate(
    payload: dict[str, Any],
    model: str,
    threshold: int = 6,
    *,
    docs_only: bool = False,
    issue_texts: list[str] | None = None,
) -> ReviewResult:
    """依 impact × likelihood 分類問題：必修五類 >= 3、其他類 >= threshold 為 blocking（FAIL）；其餘 >= 3 為 recorded，<= 2 忽略。"""
    summary = str(payload.get("summary") or "").strip()
    raw_findings = payload.get("findings")
    if not isinstance(raw_findings, list):
        raise TypeError("findings 必須是陣列")

    blocking: list[Finding] = []
    recorded: list[Finding] = []
    ignored_count = 0

    for item in raw_findings:
        if not isinstance(item, dict):
            raise TypeError("每個 finding 必須是物件")
        impact = _validate_rating(item.get("impact"), "impact")
        likelihood = _validate_rating(item.get("likelihood"), "likelihood")
        line_val = item.get("line")
        line = int(line_val) if isinstance(line_val, int) and not isinstance(line_val, bool) else None
        finding = Finding(
            category=str(item.get("category") or "unknown"),
            file=str(item.get("file") or "?"),
            line=line,
            impact=impact,
            likelihood=likelihood,
            detail=str(item.get("detail") or ""),
            suggestion=str(item.get("suggestion") or ""),
        )
        limit = MUST_FIX_THRESHOLD if finding.category in MUST_FIX_CATEGORIES else threshold
        if finding.score >= limit and (not docs_only or finding.category == "security"):
            blocking.append(finding)
        elif finding.score >= 3:
            recorded.append(finding)
        else:
            ignored_count += 1

    # 只記錄、不擋合併：還沒證明不會誤擋正常的 PR（ADR-168）
    if issue_texts:
        recorded += _find_unquoted_changes(payload, issue_texts)

    verdict: Literal["PASS", "FAIL"] = "FAIL" if blocking else "PASS"
    return ReviewResult(
        summary=summary,
        blocking=blocking,
        recorded=recorded,
        ignored_count=ignored_count,
        verdict=verdict,
        model=model,
        changes=payload["changes"] if issue_texts else [],
    )


def _format_finding(f: Finding) -> str:
    loc = f"`{f.file}:{f.line}`" if f.line is not None else f"`{f.file}`"
    line = f"- **[{f.score} 分｜{f.category}]** {loc}（Impact {f.impact} × Likelihood {f.likelihood}）：{f.detail}"
    if f.suggestion:
        line += f"\n  - 建議：{f.suggestion}"
    return line


def format_comment(result: ReviewResult, threshold: int = 6) -> str:
    """產出貼到 PR 的繁體中文審查留言。"""
    lines = [
        f"## Gemini 審查：{result.verdict}",
        f"> 使用模型：`{result.model}`｜阻擋門檻：必修五類 ≥ {MUST_FIX_THRESHOLD} 分，其他類 ≥ {threshold} 分",
        "",
        result.summary or "（無摘要）",
    ]
    if result.blocking:
        lines += ["", "### 必改項目（阻擋合併）"]
        lines += [_format_finding(f) for f in result.blocking]
    else:
        lines += ["", "未發現需要阻擋合併的問題。"]

    if result.recorded:
        lines += ["", "### 觀察紀錄（不擋合併）"]
        lines += [_format_finding(f) for f in result.recorded]

    if result.changes:
        lines += ["", "### 改動對照 issue（AI 列的，只供觀察）"]
        for c in result.changes:
            quote = " ".join(str(c.get("issue_quote") or "").split())
            source = f"「{quote}」" if quote else "沒有附原句"
            lines.append(f"- [{c.get('kind')}] {c.get('summary')}（`{c.get('file')}`）：{source}")

    return "\n".join(lines) + "\n"


REVIEW_CATEGORIES: tuple[str, ...] = (
    "security",
    "data-integrity",
    "correctness",
    "breaking-change",
    "verification-gap",
    "weakened-test",
    "missed-update",
    "scope",
    "new-convention",
)

_REVIEW_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "findings": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "category": {
                        "type": "STRING",
                        "enum": list(REVIEW_CATEGORIES),
                    },
                    "file": {"type": "STRING"},
                    "line": {"type": "INTEGER"},
                    "impact": {"type": "INTEGER"},
                    "likelihood": {"type": "INTEGER"},
                    "detail": {"type": "STRING"},
                    "suggestion": {"type": "STRING"},
                },
                "required": ["category", "file", "impact", "likelihood", "detail"],
            },
        },
        "changes": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "summary": {"type": "STRING"},
                    "file": {"type": "STRING"},
                    "kind": {"type": "STRING", "enum": ["main", "supporting"]},
                    "issue_quote": {"type": "STRING"},
                },
                "required": ["summary", "file", "kind", "issue_quote"],
            },
        },
    },
    "required": ["summary", "findings", "changes"],
}


def extract_response_text(api_response: dict[str, Any]) -> str:
    """從 Gemini generateContent 回應取出最終回答文字，跳過 thinking model 的 thought 段落。"""
    parts = api_response["candidates"][0]["content"]["parts"]
    return "".join(str(p.get("text") or "") for p in parts if not p.get("thought"))


def _call_gemini_rest(model: str, prompt: str, api_key: str) -> str:
    """用標準函式庫單次呼叫 Gemini REST API，強制要求符合 responseSchema 的 JSON 輸出。"""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseSchema": _REVIEW_RESPONSE_SCHEMA,
            },
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return extract_response_text(data)


def call_with_fallback(
    prompt: str,
    api_key: str,
    models: tuple[str, ...] = DEFAULT_MODELS,
    caller: Callable[[str, str, str], str] = _call_gemini_rest,
) -> tuple[str, dict[str, Any]]:
    """依序嘗試模型鏈；遇到 429/404/503 自動切換下一個，全部失敗則丟出 RuntimeError。"""
    errors: list[str] = []
    for model in models:
        try:
            raw = caller(model, prompt, api_key)
            return model, extract_json(raw)
        except urllib.error.HTTPError as exc:
            if exc.code in _FALLBACK_HTTP_CODES:
                print(f"::warning::模型 {model} 回傳 HTTP {exc.code}，自動切換下一個模型", file=sys.stderr)
                errors.append(f"{model}: HTTP {exc.code}")
                continue
            raise
        except (TimeoutError, urllib.error.URLError) as exc:
            print(f"::warning::模型 {model} 逾時或連線異常（{exc}），自動切換下一個模型", file=sys.stderr)
            errors.append(f"{model}: {exc}")
            continue
    raise RuntimeError(f"所有備援模型皆無法完成審查：{'; '.join(errors)}")


# ---- 以下為 GitHub Actions 執行入口（透過 gh CLI 讀 PR / issue / diff） ----


def _run_gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def issue_texts(issue: dict[str, Any], comments: list[Comment], owner: str) -> list[str]:
    """可以拿來核對原句的文字：issue 標題、內文、repo 擁有者的留言。repo 是公開的，別人的留言不能進提示詞。"""
    texts = [str(issue.get("title") or ""), str(issue.get("body") or ""), *owner_comments(comments, owner)]
    return [text for text in texts if text.strip()]


def _build_prompt(
    repo: str,
    pr_number: str,
    pr_view: str,
    issue: list[str],
    diff: str,
    rules: str,
    context_bundle: str = "",
) -> str:
    categories_str = "|".join(REVIEW_CATEGORIES)
    context_section = (
        f"## 相關專案上下文（AGENTS.md 與引用檔，用於檢查 missed-update 與新規矩）\n{context_bundle}\n\n"
        if context_bundle
        else ""
    )
    return (
        f"你是 {repo} 的程式審查者，請以繁體中文審查 PR #{pr_number}。\n\n"
        f"## 審查準則\n{rules}\n\n"
        f"## PR 資訊\n{pr_view}\n\n"
        f"## 對應 Issue\n{chr(10).join(issue) or '（無對應 issue）'}\n\n"
        f"{context_section}"
        f"## PR Diff（已排除 lockfile）\n```diff\n{diff}\n```\n\n"
        "審查前請先做兩件事：\n"
        "1. 逐條核對 Issue 的「目標」與「驗收項目」是否和 PR 實作方向一致，並對照相關專案上下文檢查有無漏改（missed-update）。\n"
        "2. 凡改動刪除、覆寫、權限判斷或過濾條件，主動構造 1 個正常使用卻可能被誤傷的反例。\n\n"
        "findings 只放需要修改的問題：稱讚、確認做對了、或寫不出要改什麼的，都不是 finding，寫進 summary 就好；"
        "沒有問題時 findings 給空陣列。\n\n"
        "另外在 changes 列出這個 PR 的每項主要改動，由程式核對有沒有超出 issue：\n"
        "- 對照 diff 自己列，不要只抄 PR 內文；PR 說是「順便」「額外」「計畫外」的一定要單獨列一項。\n"
        "- kind：改變產品行為、資料、規則或介面的是 main；測試、文件，以及少了它 issue 的目標就做不到的實作細節是 supporting。\n"
        "- issue_quote：從「對應 Issue」逐字複製一段連續、直接要求這項改動的句子，標點與符號都照抄，不可改寫或拼接；"
        "找不到就填空字串，不要拿只是主題相近的句子充數。\n\n"
        "請只回傳符合以下 JSON 結構的物件（不要多餘文字）：\n"
        '{"summary": "繁體中文一句到三句總結", "findings": ['
        f'{{"category": "{categories_str}", '
        '"file": "相對路徑", "line": 12, "impact": 1, "likelihood": 1, '
        '"detail": "具體原因", "suggestion": "修正建議"}], '
        '"changes": [{"summary": "一句話說明改動", "file": "相對路徑", "kind": "main|supporting", '
        '"issue_quote": "issue 的原句或空字串"}]}'
    )


def main() -> int:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("::error::未設定 GEMINI_API_KEY secret，請到 repo Settings → Secrets → Actions 新增", file=sys.stderr)
        return 1

    repo = os.environ["GITHUB_REPOSITORY"]
    pr_number = os.environ["PR_NUMBER"]
    threshold = int(os.environ.get("REVIEW_THRESHOLD", "6"))
    rules_path = Path(os.environ.get("REVIEW_RULES_PATH", ".github/REVIEW_RULES.md"))
    rules = rules_path.read_text(encoding="utf-8") if rules_path.exists() else ""

    pr_view = _run_gh("pr", "view", pr_number, "--json", "title,body,files")
    pr_meta = json.loads(pr_view)
    pr_body = str(pr_meta.get("body") or "")
    changed_files = [str(f.get("path") or "") for f in pr_meta.get("files") or [] if f.get("path")]

    issue_match = re.search(r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)", pr_body, re.IGNORECASE)
    issue: list[str] = []
    if issue_match:
        number = issue_match.group(1)
        issue_data = json.loads(_run_gh("issue", "view", number, "--json", "title,body"))
        issue = issue_texts(issue_data, fetch_comments(repo, int(number)), owner=repo.split("/")[0])

    raw_diff = _run_gh("pr", "diff", pr_number)
    diff = filter_diff(raw_diff)
    context_bundle = collect_context_bundle(changed_files, diff, Path.cwd())
    prompt = _build_prompt(repo, pr_number, pr_view, issue, diff, rules, context_bundle)

    try:
        used_model, payload = call_with_fallback(prompt, api_key)
        result = evaluate(
            payload,
            model=used_model,
            threshold=threshold,
            docs_only=is_docs_only(changed_files),
            issue_texts=issue,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"::error::Gemini 審查失敗：{exc}", file=sys.stderr)
        return 1

    comment_md = format_comment(result, threshold=threshold)
    Path("review.md").write_text(comment_md, encoding="utf-8")
    subprocess.run(["gh", "pr", "comment", pr_number, "--body-file", "review.md"], check=True)
    return 0 if result.verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
