"""合併後安全清理殘留 git worktree（只用 Python 標準函式庫）。"""


def parse_worktree_porcelain(output: str) -> list[tuple[str, str | None]]:
    """解析 `git worktree list --porcelain` 輸出為 `(path, branch_name)` 清單；detached HEAD 的 branch 為 None。"""
    entries: list[tuple[str, str | None]] = []
    current_path: str | None = None
    current_branch: str | None = None

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line:
            if current_path is not None:
                entries.append((current_path, current_branch))
                current_path = None
                current_branch = None
            continue
        if line.startswith("worktree "):
            current_path = line.removeprefix("worktree ").strip()
            current_branch = None
        elif line.startswith("branch "):
            ref = line.removeprefix("branch ").strip()
            current_branch = ref.removeprefix("refs/heads/")

    if current_path is not None:
        entries.append((current_path, current_branch))
    return entries
