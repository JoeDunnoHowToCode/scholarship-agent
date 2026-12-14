"""合併後安全清理殘留 git worktree（只用 Python 標準函式庫）。"""

import argparse
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_PROTECTED_BRANCHES = {"main", "master"}


@dataclass(frozen=True)
class Worktree:
    path: str
    branch: str | None
    is_main: bool
    is_dirty: bool
    upstream_gone: bool
    on_main_first_parent: bool = False


@dataclass(frozen=True)
class Plan:
    removable: list[Worktree]
    skipped: list[tuple[Worktree, str]]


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


def _overlaps_cwd(worktree_path: str, cwd: str) -> bool:
    wt = Path(worktree_path).resolve()
    cur = Path(cwd).resolve()
    return cur == wt or wt in cur.parents or cur in wt.parents


def select_removable(worktrees: list[Worktree], merged_branches: set[str], cwd: str) -> Plan:
    """只挑選「已合併（一般 merge 或 upstream gone）且乾淨、非主 repo、非 CWD、非保護分支」的 worktree。"""
    removable: list[Worktree] = []
    skipped: list[tuple[Worktree, str]] = []

    for wt in worktrees:
        if wt.is_main:
            continue
        if _overlaps_cwd(wt.path, cwd):
            skipped.append((wt, "目前 shell 正位於此目錄內"))
            continue
        if wt.branch is None:
            skipped.append((wt, "detached HEAD"))
            continue
        if wt.branch in _PROTECTED_BRANCHES:
            skipped.append((wt, f"保護分支 {wt.branch}"))
            continue
        if wt.on_main_first_parent and not wt.upstream_gone:
            skipped.append((wt, f"分支 {wt.branch} 位於 main 主幹歷史且無遠端刪除紀錄，疑似新建尚未開發"))
            continue
        is_merged = wt.branch in merged_branches or wt.upstream_gone
        if not is_merged:
            skipped.append((wt, f"分支 {wt.branch} 尚未合併"))
            continue
        if wt.is_dirty:
            skipped.append((wt, "有未提交或未追蹤變更"))
            continue
        removable.append(wt)

    return Plan(removable=removable, skipped=skipped)


# ---- 以下為實際操作本機 git 的 CLI 入口 ----


def _git(*args: str, cwd: str | None = None) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def _collect_worktrees() -> tuple[list[Worktree], set[str]]:
    porcelain = _git("worktree", "list", "--porcelain")
    raw_entries = parse_worktree_porcelain(porcelain)

    main_first_parents = {
        line.strip()
        for line in _git("rev-list", "--first-parent", "main").splitlines()
        if line.strip()
    }
    merged_out = _git("branch", "--merged", "main", "--format=%(refname:short)")
    merged_branches = {line.strip() for line in merged_out.splitlines() if line.strip()}

    gone_out = _git("for-each-ref", "--format=%(refname:short)\t%(upstream:track)", "refs/heads")
    gone_branches = {
        line.split("\t", 1)[0].strip()
        for line in gone_out.splitlines()
        if "\t" in line and "[gone]" in line.split("\t", 1)[1]
    }

    worktrees: list[Worktree] = []
    for idx, (path, branch) in enumerate(raw_entries):
        is_dirty = True
        if Path(path).exists():
            status = _git("-C", path, "status", "--porcelain")
            is_dirty = bool(status.strip())
        branch_sha = _git("rev-parse", f"refs/heads/{branch}").strip() if branch else ""
        worktrees.append(
            Worktree(
                path=path,
                branch=branch,
                is_main=(idx == 0),
                is_dirty=is_dirty,
                upstream_gone=(branch in gone_branches) if branch else False,
                on_main_first_parent=(branch_sha in main_first_parents) if branch else False,
            )
        )
    return worktrees, merged_branches


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="安全清理已合併且乾淨的 git worktree")
    parser.add_argument("--dry-run", action="store_true", help="只列出會移除與跳過的 worktree，不實際刪除")
    args = parser.parse_args(argv)

    current_branch = _git("rev-parse", "--abbrev-ref", "HEAD").strip()
    if not args.dry_run and current_branch not in _PROTECTED_BRANCHES:
        return 0

    worktrees, merged_branches = _collect_worktrees()
    plan = select_removable(worktrees, merged_branches, cwd=os.getcwd())

    for wt, reason in plan.skipped:
        print(f"[worktree-cleanup] 跳過 {wt.path}（{reason}）")

    for wt in plan.removable:
        if args.dry_run:
            print(f"[worktree-cleanup] (dry-run) 將移除 {wt.path}（分支 {wt.branch}）")
            continue
        try:
            # 刻意不加 --force，雙重保險避免刪除未提交內容
            _git("worktree", "remove", wt.path)
            print(f"[worktree-cleanup] 已移除 worktree：{wt.path}")
            if wt.branch:
                # 一律只用安全的 git branch -d，避免誤刪 upstream_gone 分支上尚未推送的本機 commit
                res = subprocess.run(["git", "branch", "-d", wt.branch], check=False, capture_output=True, text=True)
                if res.returncode != 0:
                    print(f"[worktree-cleanup] 提示：保留本機分支 {wt.branch}（若確認為 squash 合併可手動執行 git branch -D {wt.branch}）")
        except subprocess.CalledProcessError as exc:
            print(f"[worktree-cleanup] 警告：移除 {wt.path} 失敗（{exc.stderr.strip()}）", file=sys.stderr)

    if not args.dry_run and plan.removable:
        subprocess.run(["git", "worktree", "prune"], check=False, capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
