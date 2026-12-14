"""scripts/auto_sync_main.py 與 .agents/hooks.json 的端對端測試。"""

import io
import json
import subprocess
from pathlib import Path

import auto_sync_main


def _run_git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _init_origin_and_clones(tmp_path: Path) -> tuple[Path, Path, Path]:
    """建立真實 bare origin 與兩個獨立 clone（clone_a 為受測端、clone_b 模擬遠端更新）。"""
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    origin.mkdir()
    seed.mkdir()
    _run_git(origin, "init", "--bare", "--initial-branch=main")
    _run_git(seed, "init", "--initial-branch=main")
    (seed / "README.md").write_text("init\n", encoding="utf-8")
    _run_git(seed, "add", "README.md")
    _run_git(seed, "commit", "-m", "init")
    _run_git(seed, "remote", "add", "origin", str(origin))
    _run_git(seed, "push", "-u", "origin", "main")

    clone_a = tmp_path / "clone_a"
    clone_b = tmp_path / "clone_b"
    subprocess.run(["git", "clone", str(origin), str(clone_a)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(origin), str(clone_b)], check=True, capture_output=True)
    return origin, clone_a, clone_b


def _push_commit(clone: Path, filename: str, content: str, message: str) -> str:
    (clone / filename).write_text(content, encoding="utf-8")
    _run_git(clone, "add", filename)
    _run_git(clone, "commit", "-m", message)
    _run_git(clone, "push", "origin", "main")
    return _run_git(clone, "rev-parse", "HEAD")


def test_non_zero_invocation_returns_empty_without_sync(tmp_path: Path) -> None:
    result = auto_sync_main.handle_hook({"invocationNum": 1}, tmp_path)
    assert result == {}
    assert list(tmp_path.iterdir()) == []


def test_invalid_input_fails_open_with_empty_json(tmp_path: Path) -> None:
    for raw in ("", "{not-json"):
        stdout = io.StringIO()
        code = auto_sync_main.main(stdin=io.StringIO(raw), stdout=stdout, repo_root=tmp_path)
        assert code == 0
        assert json.loads(stdout.getvalue()) == {}


def test_safety_locks_skip_non_main_and_detached_head(tmp_path: Path) -> None:
    _, clone_a, clone_b = _init_origin_and_clones(tmp_path)
    _push_commit(clone_b, "new.txt", "v2\n", "remote update")
    initial_sha = _run_git(clone_a, "rev-parse", "HEAD")

    _run_git(clone_a, "checkout", "-b", "feat/demo")
    res_branch = auto_sync_main.sync_main(clone_a, cooldown_seconds=0)
    assert res_branch.status == "skipped"
    assert _run_git(clone_a, "rev-parse", "HEAD") == initial_sha

    _run_git(clone_a, "checkout", "--detach", initial_sha)
    res_detached = auto_sync_main.sync_main(clone_a, cooldown_seconds=0)
    assert res_detached.status == "skipped"
    assert _run_git(clone_a, "rev-parse", "HEAD") == initial_sha


def test_safety_locks_skip_dirty_untracked_in_progress_and_missing_origin(tmp_path: Path) -> None:
    _, clone_a, clone_b = _init_origin_and_clones(tmp_path)
    _push_commit(clone_b, "new.txt", "v2\n", "remote update")
    initial_sha = _run_git(clone_a, "rev-parse", "HEAD")

    # 1. 修改已追蹤檔案
    (clone_a / "README.md").write_text("dirty\n", encoding="utf-8")
    assert auto_sync_main.sync_main(clone_a, cooldown_seconds=0).status == "skipped"
    assert _run_git(clone_a, "rev-parse", "HEAD") == initial_sha
    _run_git(clone_a, "checkout", "--", "README.md")

    # 2. 有未追蹤檔案
    untracked = clone_a / "untracked.txt"
    untracked.write_text("temp\n", encoding="utf-8")
    assert auto_sync_main.sync_main(clone_a, cooldown_seconds=0).status == "skipped"
    assert _run_git(clone_a, "rev-parse", "HEAD") == initial_sha
    untracked.unlink()

    # 3. 進行中 merge / rebase
    merge_head = clone_a / ".git" / "MERGE_HEAD"
    merge_head.write_text(initial_sha + "\n", encoding="utf-8")
    assert auto_sync_main.sync_main(clone_a, cooldown_seconds=0).status == "skipped"
    assert _run_git(clone_a, "rev-parse", "HEAD") == initial_sha
    merge_head.unlink()

    # 4. 沒有 origin 遠端
    _run_git(clone_a, "remote", "remove", "origin")
    assert auto_sync_main.sync_main(clone_a, cooldown_seconds=0).status == "skipped"
    assert _run_git(clone_a, "rev-parse", "HEAD") == initial_sha


def test_fast_forward_updates_clean_main_and_stays_silent_when_up_to_date(tmp_path: Path) -> None:
    _, clone_a, clone_b = _init_origin_and_clones(tmp_path)
    old_short = _run_git(clone_a, "rev-parse", "--short=7", "HEAD")
    _push_commit(clone_b, "f1.txt", "1\n", "commit 1")
    latest_sha = _push_commit(clone_b, "f2.txt", "2\n", "commit 2")
    new_short = latest_sha[:7]

    response = auto_sync_main.handle_hook(
        {"invocationNum": 0},
        clone_a,
        cooldown_seconds=600,
        now=1000.0,
    )

    assert _run_git(clone_a, "rev-parse", "HEAD") == latest_sha
    assert _run_git(clone_a, "status", "--porcelain") == ""
    assert (clone_a / ".git" / ".auto-sync-main-ts").exists()
    assert set(response.keys()) == {"injectSteps"}
    steps = response["injectSteps"]
    assert isinstance(steps, list) and len(steps) == 1
    msg = steps[0]["systemMessage"]["systemMessage"]
    assert old_short in msg and new_short in msg and "2" in msg

    # 已在最新時（超過冷卻時間後再檢查）應靜默回傳 {}
    assert auto_sync_main.handle_hook({"invocationNum": 0}, clone_a, cooldown_seconds=600, now=2000.0) == {}
    assert auto_sync_main.sync_main(clone_a, cooldown_seconds=600, now=3000.0).status == "up_to_date"


def test_cooldown_skips_fetch_until_expired(tmp_path: Path) -> None:
    _, clone_a, clone_b = _init_origin_and_clones(tmp_path)
    first_sha = _run_git(clone_a, "rev-parse", "HEAD")

    assert auto_sync_main.sync_main(clone_a, cooldown_seconds=600, now=1000.0).status == "up_to_date"
    latest_sha = _push_commit(clone_b, "later.txt", "v2\n", "later commit")

    # 距離上次檢查 599 秒：應直接跳過不聯網
    during = auto_sync_main.sync_main(clone_a, cooldown_seconds=600, now=1599.0)
    assert during.status == "skipped"
    assert _run_git(clone_a, "rev-parse", "HEAD") == first_sha

    # 滿 600 秒：恢復檢查並快轉更新
    after = auto_sync_main.sync_main(clone_a, cooldown_seconds=600, now=1600.0)
    assert after.status == "updated"
    assert _run_git(clone_a, "rev-parse", "HEAD") == latest_sha


def test_diverged_main_warns_without_overwriting(tmp_path: Path) -> None:
    _, clone_a, clone_b = _init_origin_and_clones(tmp_path)
    (clone_a / "local.txt").write_text("local\n", encoding="utf-8")
    _run_git(clone_a, "add", "local.txt")
    _run_git(clone_a, "commit", "-m", "local ahead")
    local_sha = _run_git(clone_a, "rev-parse", "HEAD")
    _push_commit(clone_b, "remote.txt", "remote\n", "remote ahead")

    response = auto_sync_main.handle_hook({"invocationNum": 0}, clone_a, cooldown_seconds=0)

    assert _run_git(clone_a, "rev-parse", "HEAD") == local_sha
    assert set(response.keys()) == {"injectSteps"}
    msg = response["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "分歧" in msg and "領先 1" in msg and "落後 1" in msg


def test_fail_open_on_unreachable_remote(tmp_path: Path) -> None:
    _, clone_a, _ = _init_origin_and_clones(tmp_path)
    _run_git(clone_a, "remote", "set-url", "origin", str(tmp_path / "nonexistent.git"))

    res = auto_sync_main.sync_main(clone_a, cooldown_seconds=600, now=1000.0)
    assert res.status == "error"
    assert (clone_a / ".git" / ".auto-sync-main-ts").exists()
    assert auto_sync_main.handle_hook({"invocationNum": 0}, clone_a, cooldown_seconds=0, now=2000.0) == {}


def test_hooks_json_config_and_execution() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    hooks_path = repo_root / ".agents" / "hooks.json"
    assert hooks_path.exists()

    config = json.loads(hooks_path.read_text(encoding="utf-8"))
    handlers = config["auto-sync-main"]["PreInvocation"]
    assert isinstance(handlers, list) and len(handlers) == 1
    handler = handlers[0]
    assert handler["type"] == "command"
    assert handler["command"] == "python3 ../scripts/auto_sync_main.py"
    assert isinstance(handler["timeout"], int) and handler["timeout"] > 0

    proc = subprocess.run(
        handler["command"],
        shell=True,
        cwd=repo_root / ".agents",
        input='{"invocationNum": 1}',
        capture_output=True,
        text=True,
        timeout=handler["timeout"],
        check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout) == {}
