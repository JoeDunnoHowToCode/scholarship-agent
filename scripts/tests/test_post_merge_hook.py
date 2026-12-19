"""測試 .githooks/post-merge：Orca 只抓 main 的更新方式，也要能清掉已 squash 合併的 worktree（#105）。"""

import os
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
HOOKS_DIR = REPO_ROOT / ".githooks"
CLEANUP_SCRIPT = REPO_ROOT / "scripts" / "cleanup_worktrees.py"


def _git_env(tmp_path: Path) -> dict[str, str]:
    # 隔離使用者的 ~/.gitconfig（使用者全域 fetch.prune=true 會讓測試誤判為通過）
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


def _make_main_checkout(tmp_path: Path, env: dict[str, str]) -> tuple[Path, Path]:
    """建立 bare origin 與一個 main checkout；腳本放進第一個 commit，讓 hook 用 show-toplevel 找得到。"""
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


def test_post_merge_removes_squash_merged_worktree_after_fetching_only_main(tmp_path: Path) -> None:
    env = _git_env(tmp_path)
    origin, main = _make_main_checkout(tmp_path, env)

    # 開一個 worktree 分支、做一個 commit 並推上 origin
    wt = tmp_path / "wt-feature"
    _git(env, main, "worktree", "add", "-b", "feature", str(wt))
    (wt / "feature.txt").write_text("new\n")
    _git(env, wt, "add", "feature.txt")
    _git(env, wt, "commit", "-m", "feature")
    _git(env, wt, "push", "-u", "origin", "feature")

    # 從另一個 clone 模擬 GitHub：squash 合併進 main，並刪除遠端分支
    other = tmp_path / "other"
    _git(env, tmp_path, "clone", str(origin), str(other))
    _git(env, other, "merge", "--squash", "origin/feature")
    _git(env, other, "commit", "-m", "squash feature")
    _git(env, other, "push", "origin", "main")
    _git(env, other, "push", "origin", "--delete", "feature")
    new_main_sha = _git(env, other, "rev-parse", "HEAD")

    # 到這步才掛上本 repo 的 hooks：.githooks 也有需要 gitleaks 的 pre-commit，提早掛會讓 CI 上的 commit 失敗
    _git(env, main, "config", "core.hooksPath", str(HOOKS_DIR))

    # 模擬 Orca：只抓 main，再 merge 指定 sha（會觸發 post-merge hook）
    _git(env, main, "fetch", "origin", "main")
    _git(env, main, "merge", "--ff-only", new_main_sha)

    assert not wt.exists(), "squash 合併且遠端分支已刪的 worktree 應被 post-merge hook 移除"


def test_post_merge_exits_zero_when_fetch_fails(tmp_path: Path) -> None:
    env = _git_env(tmp_path)
    _origin, main = _make_main_checkout(tmp_path, env)
    # 讓 origin 指向不存在的位置，fetch 一定失敗
    _git(env, main, "remote", "set-url", "origin", str(tmp_path / "missing.git"))

    result = subprocess.run(
        ["sh", str(HOOKS_DIR / "post-merge"), "0"],
        cwd=main,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
