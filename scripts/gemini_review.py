"""Gemini PR 單次審查腳本（只用 Python 標準函式庫，對齊 scripts/pr_policy.py）。"""

from dataclasses import dataclass
import json
import re
from typing import Any, Literal

# 這些 lockfile 動輒數千行，送進 AI 會浪費 TPM 且沒有審查價值
_EXCLUDED_SUFFIXES = ("uv.lock", "package-lock.json", "pnpm-lock.yaml", "yarn.lock")
_DIFF_HEADER = re.compile(r"(?=^diff --git )", re.MULTILINE)
_JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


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


def extract_json(raw: str) -> dict[str, Any]:
    """從 Gemini 回傳文字擷取 JSON 物件；支援純 JSON 或 ```json``` 區塊。"""
    text = raw.strip()
    if not text:
        raise ValueError("Gemini 回傳為空")
    match = _JSON_FENCE.search(text)
    candidate = match.group(1) if match else text
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise ValueError(f"無法解析 Gemini JSON：{exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError("Gemini 回傳的 JSON 根節點必須是物件")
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


def _validate_rating(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= 3):
        raise ValueError(f"{name} 必須是 1 到 3 的整數，收到：{value!r}")
    return value


def evaluate(payload: dict[str, Any], model: str, threshold: int = 6) -> ReviewResult:
    """依 impact × likelihood 分類問題；>= threshold 為 blocking（FAIL），3..threshold-1 為 recorded，<= 2 忽略。"""
    summary = str(payload.get("summary") or "").strip()
    raw_findings = payload.get("findings")
    if not isinstance(raw_findings, list):
        raise ValueError("findings 必須是陣列")

    blocking: list[Finding] = []
    recorded: list[Finding] = []
    ignored_count = 0

    for item in raw_findings:
        if not isinstance(item, dict):
            raise ValueError("每個 finding 必須是物件")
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
        if finding.score >= threshold:
            blocking.append(finding)
        elif finding.score >= 3:
            recorded.append(finding)
        else:
            ignored_count += 1

    verdict: Literal["PASS", "FAIL"] = "FAIL" if blocking else "PASS"
    return ReviewResult(
        summary=summary,
        blocking=blocking,
        recorded=recorded,
        ignored_count=ignored_count,
        verdict=verdict,
        model=model,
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
        f"> 使用模型：`{result.model}`｜阻擋門檻：≥ {threshold} 分",
        "",
        result.summary or "（無摘要）",
    ]
    if result.blocking:
        lines += ["", f"### 必改項目（≥ {threshold} 分，阻擋合併）"]
        lines += [_format_finding(f) for f in result.blocking]
    else:
        lines += ["", f"未發現 ≥ {threshold} 分的 Critical 問題。"]

    if result.recorded:
        lines += ["", "### 觀察紀錄（3–5 分，不擋合併）"]
        lines += [_format_finding(f) for f in result.recorded]

    return "\n".join(lines) + "\n"
