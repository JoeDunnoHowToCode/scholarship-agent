"""測試 ci.yml 的審查條件：什麼情況下 claude-review、gemini-review 會真的執行（#144）。

GitHub 把 skipped 的必過檢查當成通過，所以「該審卻被略過」等於沒審過也能合併。
做法：在本機模擬 GitHub 依 needs 與 if 決定每個工作跑不跑；`if` 直接讀 ci.yml，
查詢草稿狀態的 shell 步驟真的執行，只有 gh 指令（外部服務）換成假的。
"""

import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

CI_YAML = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
TEST_JOBS = ("backend", "frontend", "ui")
REVIEW_JOBS = ("claude-review", "gemini-review")
_STATUS_FUNCTIONS = ("always()", "cancelled()", "failure()", "success()")


def _lookup(path: str, context: dict[str, Any]) -> Any:
    """讀 github.event_name 這種路徑；GitHub 對不存在的欄位給空值，這裡用空字串。"""
    value: Any = context
    for key in path.split("."):
        value = value.get(key, "") if isinstance(value, dict) else ""
    return value


def _should_run(job: dict[str, Any], context: dict[str, Any]) -> bool:
    """照 GitHub 的規則算 if。條件沒有用到狀態函式時，GitHub 會自動加上 success()。"""
    condition = str(job.get("if", "success()"))
    needs_ok = all(need["result"] == "success" for need in context["needs"].values())
    if not any(function in condition for function in _STATUS_FUNCTIONS) and not needs_ok:
        return False
    tokens = re.findall(r"'[^']*'|[a-z]+\(\)|[A-Za-z_][\w.-]*|&&|\|\||==|!=|[!()]", condition)
    # 有認不得的語法就直接失敗，不要默默算出錯的答案
    assert "".join(tokens) == re.sub(r"\s", "", condition), f"測試看不懂這個條件：{condition}"
    literals = {"&&": "and", "||": "or", "!": "not", "true": "True", "false": "False"}
    functions = {"always()": True, "cancelled()": False, "success()": needs_ok, "failure()": not needs_ok}
    python = []
    for token in tokens:
        if token in functions:
            python.append(str(functions[token]))
        elif re.match(r"[A-Za-z_]", token) and token not in literals:
            python.append(repr(_lookup(token, context)))
        else:
            python.append(literals.get(token, token))
    return bool(eval(" ".join(python), {"__builtins__": {}}))  # 內容來自自己 repo 的 ci.yml


def _run_job(job: dict[str, Any], fake_gh: str, tmp_path: Path) -> dict[str, Any]:
    """真的執行工作裡的 shell 步驟（和 GitHub 一樣用 bash -e），回傳結果與 outputs。"""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    gh = bin_dir / "gh"
    gh.write_text(f"#!/bin/sh\n{fake_gh}\n", encoding="utf-8")
    gh.chmod(0o755)
    steps: dict[str, Any] = {}
    for number, step in enumerate(job["steps"]):
        output_file = tmp_path / f"output-{number}"
        output_file.touch()
        env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(output_file)}
        if subprocess.run(["bash", "-e", "-c", step["run"]], env=env, check=False).returncode != 0:
            return {"result": "failure", "outputs": {}}
        lines = output_file.read_text(encoding="utf-8").splitlines()
        steps[step.get("id", str(number))] = {"outputs": dict(line.split("=", 1) for line in lines)}
    outputs = {
        name: _lookup(re.sub(r"^\$\{\{\s*|\s*\}\}$", "", expression), {"steps": steps})
        for name, expression in job.get("outputs", {}).items()
    }
    return {"result": "success", "outputs": outputs}


def _reviews_that_run(
    tmp_path: Path,
    *,
    event_name: str = "pull_request",
    draft_at_trigger: bool = False,
    fake_gh: str = "echo false",
    failed_job: str | None = None,
) -> set[str]:
    """模擬一次 CI，回傳真的有執行的審查工作。fake_gh 是查詢草稿狀態時 gh 的行為。"""
    jobs = yaml.safe_load(CI_YAML.read_text(encoding="utf-8"))["jobs"]
    event = {"pull_request": {"draft": draft_at_trigger}} if event_name == "pull_request" else {}
    github = {"event_name": event_name, "event": event}
    results: dict[str, dict[str, Any]] = {}
    reviewed: set[str] = set()

    def run(name: str) -> None:
        if name in results:
            return
        needs = jobs[name].get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        for need in needs:
            run(need)
        context = {"github": github, "needs": {need: results[need] for need in needs}}
        if not _should_run(jobs[name], context):
            results[name] = {"result": "skipped", "outputs": {}}
        elif name == failed_job:
            results[name] = {"result": "failure", "outputs": {}}
        elif name in TEST_JOBS:
            results[name] = {"result": "success", "outputs": {}}
        elif name in REVIEW_JOBS:
            reviewed.add(name)
            results[name] = {"result": "success", "outputs": {}}
        else:
            results[name] = _run_job(jobs[name], fake_gh, tmp_path)

    for review in REVIEW_JOBS:
        run(review)
    return reviewed


def test_ready_pr_is_reviewed(tmp_path: Path) -> None:
    assert _reviews_that_run(tmp_path) == set(REVIEW_JOBS)


def test_draft_pr_is_not_reviewed(tmp_path: Path) -> None:
    assert _reviews_that_run(tmp_path, draft_at_trigger=True, fake_gh="echo true") == set()


@pytest.mark.parametrize("failed_job", TEST_JOBS)
def test_failed_tests_are_not_reviewed(tmp_path: Path, failed_job: str) -> None:
    assert _reviews_that_run(tmp_path, failed_job=failed_job) == set()


def test_push_to_main_is_not_reviewed(tmp_path: Path) -> None:
    assert _reviews_that_run(tmp_path, event_name="push") == set()


def test_draft_turned_ready_during_ci_is_reviewed(tmp_path: Path) -> None:
    """重現 PR #142：CI 開始時還是草稿，測試跑完前已改成可審查。"""
    assert _reviews_that_run(tmp_path, draft_at_trigger=True, fake_gh="echo false") == set(REVIEW_JOBS)


def test_failed_draft_query_is_reviewed(tmp_path: Path) -> None:
    """查不到草稿狀態時當成不是草稿：寧可多審一次，不能因此略過。"""
    assert _reviews_that_run(tmp_path, fake_gh="exit 1") == set(REVIEW_JOBS)
