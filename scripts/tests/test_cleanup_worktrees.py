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
