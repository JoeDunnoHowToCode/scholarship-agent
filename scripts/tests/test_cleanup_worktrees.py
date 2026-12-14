"""scripts/cleanup_worktrees.py 的單元測試。"""

import cleanup_worktrees


def test_parse_worktree_porcelain_handles_main_linked_and_detached() -> None:
    porcelain = (
        "worktree /repo\n"
        "HEAD 1111111\n"
        "branch refs/heads/main\n"
        "\n"
        "worktree /repo-feat-a\n"
        "HEAD 2222222\n"
        "branch refs/heads/feat/a\n"
        "\n"
        "worktree /repo-detached\n"
        "HEAD 3333333\n"
        "detached\n"
    )
    parsed = cleanup_worktrees.parse_worktree_porcelain(porcelain)
    assert parsed == [
        ("/repo", "main"),
        ("/repo-feat-a", "feat/a"),
        ("/repo-detached", None),
    ]


def test_select_removable_enforces_all_safety_rules() -> None:
    wt = cleanup_worktrees.Worktree
    worktrees = [
        wt(path="/repo", branch="main", is_main=True, is_dirty=False, upstream_gone=False),
        wt(path="/repo-merged", branch="feat/merged", is_main=False, is_dirty=False, upstream_gone=False),
        wt(path="/repo-squashed", branch="feat/squashed", is_main=False, is_dirty=False, upstream_gone=True),
        wt(path="/repo-dirty", branch="feat/dirty", is_main=False, is_dirty=True, upstream_gone=True),
        wt(path="/repo-cwd", branch="feat/cwd", is_main=False, is_dirty=False, upstream_gone=True),
        wt(path="/repo-unmerged", branch="feat/wip", is_main=False, is_dirty=False, upstream_gone=False),
        wt(path="/repo-detached", branch=None, is_main=False, is_dirty=False, upstream_gone=False),
    ]
    plan = cleanup_worktrees.select_removable(
        worktrees=worktrees,
        merged_branches={"main", "feat/merged"},
        cwd="/repo-cwd/subdir",
    )
    assert [w.path for w in plan.removable] == ["/repo-merged", "/repo-squashed"]
    skipped_paths = {w.path for w, _ in plan.skipped}
    assert skipped_paths == {"/repo-dirty", "/repo-cwd", "/repo-unmerged", "/repo-detached"}


def test_select_removable_skips_fresh_branch_on_main_first_parent() -> None:
    wt = cleanup_worktrees.Worktree
    fresh_from_old_main = wt(
        path="/repo-fresh-old",
        branch="feat/just-created-from-old-main",
        is_main=False,
        is_dirty=False,
        upstream_gone=False,
        on_main_first_parent=True,
    )
    plan = cleanup_worktrees.select_removable(
        worktrees=[fresh_from_old_main],
        merged_branches={"main", "feat/just-created-from-old-main"},
        cwd="/repo",
    )
    assert plan.removable == []
    assert [w.path for w, _ in plan.skipped] == ["/repo-fresh-old"]
