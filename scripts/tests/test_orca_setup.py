"""測試 orca.yaml 的 scripts.setup：Orca 建立 worktree 時清掉已合併的 worktree（#122）。

Orca 更新 main 時會關掉所有 git hook，.githooks/post-merge 不會跑，所以改由 setup 觸發清理。
測試照 Orca 的方式執行 setup：寫成「#!/usr/bin/env bash + set -e + 腳本」，在新 worktree 目錄下，
帶 ORCA_ROOT_PATH（main checkout）與 ORCA_WORKTREE_PATH（新 worktree）兩個環境變數。
"""

import os
import shutil
import subprocess
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
ORCA_YAML = REPO_ROOT / "orca.yaml"
CLEANUP_SCRIPT = REPO_ROOT / "scripts" / "cleanup_worktrees.py"


def _git_env(tmp_path: Path) -> dict[str, str]:
    # 隔離使用者的 ~/.gitconfig（全域 fetch.prune 等設定會影響結果）
    empty_config = tmp_path / "empty.gitconfig"
    empty_config.touch()
    env = os.environ.copy()
    env.update(
        {
            "GIT_CONFIG_GLOBAL": str(empty_config),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "Test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
            "GIT_TERMINAL_PROMPT": "0",
        }
    )
    return env


def _git(env: dict[str, str], cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True
    ).stdout.strip()


def _run_orca_setup(env: dict[str, str], root: Path, worktree: Path, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    """照 Orca 的做法執行 orca.yaml 的 setup：bash + set -e，在新 worktree 目錄下。"""
    assert ORCA_YAML.exists(), "repo 根目錄應有 orca.yaml"
    setup = yaml.safe_load(ORCA_YAML.read_text(encoding="utf-8"))["scripts"]["setup"]
    runner = tmp_path / "setup-runner.sh"
    runner.write_text(f"#!/usr/bin/env bash\nset -e\n{setup}\n", encoding="utf-8")
    return subprocess.run(
        ["bash", str(runner)],
        cwd=worktree,
        env={**env, "ORCA_ROOT_PATH": str(root), "ORCA_WORKTREE_PATH": str(worktree)},
        capture_output=True,
        text=True,
        check=False,
    )


def _make_main_checkout(tmp_path: Path, env: dict[str, str]) -> tuple[Path, Path]:
    """建立 bare origin 與 main checkout；清理腳本放進第一個 commit。"""
    origin = tmp_path / "origin.git"
    _git(env, tmp_path, "init", "--bare", "-b", "main", str(origin))
    main = tmp_path / "main"
    _git(env, tmp_path, "clone", str(origin), str(main))
    _git(env, main, "checkout", "-b", "main")
    (main / "scripts").mkdir()
    shutil.copy(CLEANUP_SCRIPT, main / "scripts" / "cleanup_worktrees.py")
    (main / "README.md").write_text("hello\n")
    _git(env, main, "add", "scripts/cleanup_worktrees.py", "README.md")
    _git(env, main, "commit", "-m", "init")
    _git(env, main, "push", "-u", "origin", "main")
    return origin, main


def test_setup_removes_squash_merged_worktree_and_keeps_new_one(tmp_path: Path) -> None:
    env = _git_env(tmp_path)
    origin, main = _make_main_checkout(tmp_path, env)

    # 舊任務：開 worktree、做 commit、推上 origin
    old_wt = tmp_path / "wt-old"
    _git(env, main, "worktree", "add", "-b", "old-task", str(old_wt))
    (old_wt / "feature.txt").write_text("new\n")
    _git(env, old_wt, "add", "feature.txt")
    _git(env, old_wt, "commit", "-m", "feature")
    _git(env, old_wt, "push", "-u", "origin", "old-task")

    # 模擬 GitHub：squash 合併進 main 並刪除遠端分支（本機 main 沒更新，跟 Orca 只抓 main 時一樣）
    other = tmp_path / "other"
    _git(env, tmp_path, "clone", str(origin), str(other))
    _git(env, other, "merge", "--squash", "origin/old-task")
    _git(env, other, "commit", "-m", "squash old-task")
    _git(env, other, "push", "origin", "main")
    _git(env, other, "push", "origin", "--delete", "old-task")

    # 模擬 Orca 開新任務：抓 main，從 origin/main 開新 worktree，再跑 setup
    _git(env, main, "fetch", "origin", "main")
    new_wt = tmp_path / "wt-new"
    _git(env, main, "worktree", "add", "-b", "new-task", str(new_wt), "origin/main")

    result = _run_orca_setup(env, main, new_wt, tmp_path)

    assert result.returncode == 0, result.stderr
    assert not old_wt.exists(), "已 squash 合併且遠端分支已刪的 worktree 應被移除"
    assert new_wt.exists(), "剛建立的新 worktree 不可被刪"


def test_setup_exits_zero_when_fetch_and_cleanup_fail(tmp_path: Path) -> None:
    env = _git_env(tmp_path)
    _origin, main = _make_main_checkout(tmp_path, env)
    new_wt = tmp_path / "wt-new"
    _git(env, main, "worktree", "add", "-b", "new-task", str(new_wt))
    # origin 指向不存在的位置（抓取一定失敗），並拿掉清理腳本（python 一定失敗）
    _git(env, main, "remote", "set-url", "origin", str(tmp_path / "missing.git"))
    (main / "scripts" / "cleanup_worktrees.py").unlink()

    result = _run_orca_setup(env, main, new_wt, tmp_path)

    assert result.returncode == 0, "setup 失敗會擋住 worktree 建立，必須以 0 結束"
    assert new_wt.exists()
