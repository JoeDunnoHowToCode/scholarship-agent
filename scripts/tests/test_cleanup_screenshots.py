"""scripts/cleanup_screenshots.py 的單元與 CLI 測試（只使用 tmp_path，絕不碰真實 .screenshots/）。"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import cleanup_screenshots


def _make_dir_with_file(parent: Path, name: str, size: int = 1024) -> Path:
    folder = parent / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "shot.png").write_bytes(b"x" * size)
    return folder


def test_select_removable_enforces_digit_name_merged_and_age_rules(tmp_path: Path) -> None:
    now = datetime(2026, 12, 29, 0, 0, tzinfo=UTC)
    root = tmp_path / ".screenshots"
    _make_dir_with_file(root, "pr-10")  # 已合併 20 天：可刪
    _make_dir_with_file(root, "pr-11")  # 剛好 14 天：不超過門檻，跳過
    _make_dir_with_file(root, "pr-12")  # 合併 5 天：跳過
    _make_dir_with_file(root, "pr-0")  # 查無紀錄：跳過
    _make_dir_with_file(root, "pr-13")  # mergedAt 格式錯誤：跳過
    _make_dir_with_file(root, "pr-121-before")  # 非純數字：跳過
    _make_dir_with_file(root, "pr-preview-stage3")  # 非純數字：跳過
    (root / "notes.txt").write_text("keep", encoding="utf-8")

    merged_prs = {
        10: (now - timedelta(days=20)).isoformat().replace("+00:00", "Z"),
        11: (now - timedelta(days=14)).isoformat().replace("+00:00", "Z"),
        12: (now - timedelta(days=5)).isoformat().replace("+00:00", "Z"),
        13: "not-a-date",
    }

    plan = cleanup_screenshots.plan_cleanup(root, merged_prs, days=14, now=now)

    assert [item.path.name for item in plan.removable] == ["pr-10"]
    skipped_by_name = {path.name: reason for path, reason in plan.skipped}
    assert set(skipped_by_name.keys()) == {
        "pr-11",
        "pr-12",
        "pr-0",
        "pr-13",
        "pr-121-before",
        "pr-preview-stage3",
    }
    assert "14" in skipped_by_name["pr-11"]
    assert "14" in skipped_by_name["pr-12"]
    assert "查無" in skipped_by_name["pr-0"]
    assert "格式" in skipped_by_name["pr-13"]
    assert "非" in skipped_by_name["pr-121-before"]
    assert "非" in skipped_by_name["pr-preview-stage3"]


def test_main_dry_run_and_apply_preserve_uneligible_and_chat_scratch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    now = datetime(2026, 12, 29, 0, 0, tzinfo=UTC)
    root = tmp_path / ".screenshots"
    _make_dir_with_file(root, "pr-10", size=1024 * 1024)  # 1.00 MB，可刪
    _make_dir_with_file(root, "pr-11", size=1024)  # 尚未超過 14 天
    _make_dir_with_file(root, "pr-121-before", size=1024)  # 非純數字
    _make_dir_with_file(root, "pr-0", size=1024)  # 查無合併紀錄

    outside = tmp_path / "outside"
    _make_dir_with_file(outside, "target", size=512)
    symlink = root / "pr-15"
    symlink.symlink_to(outside / "target")

    chat_scratch = tmp_path / "chat-scratch"
    chat_scratch.mkdir()
    (chat_scratch / "keep.txt").write_text("keep", encoding="utf-8")

    merged_prs = {
        10: (now - timedelta(days=30)).isoformat().replace("+00:00", "Z"),
        11: (now - timedelta(days=3)).isoformat().replace("+00:00", "Z"),
        15: (now - timedelta(days=30)).isoformat().replace("+00:00", "Z"),
    }
    monkeypatch.setattr(cleanup_screenshots, "_fetch_merged_prs", lambda: merged_prs)
    monkeypatch.setattr(cleanup_screenshots, "_screenshots_root", lambda: root)
    monkeypatch.setattr(cleanup_screenshots, "_utc_now", lambda: now)

    # 預設乾跑：只列清單與可釋放 MB，不刪任何檔案
    code = cleanup_screenshots.main([])
    out = capsys.readouterr().out
    assert code == 0
    assert "pr-10" in out
    assert "1.00 MB" in out
    assert "乾跑" in out
    assert (root / "pr-10").exists()
    assert (root / "pr-11").exists()
    assert (root / "pr-121-before").exists()
    assert (root / "pr-0").exists()
    assert symlink.exists()
    assert (outside / "target" / "shot.png").exists()
    assert (chat_scratch / "keep.txt").exists()

    # 加 --apply：只刪 pr-10，其餘含 symlink 與外部目標皆保留
    code = cleanup_screenshots.main(["--apply"])
    out = capsys.readouterr().out
    assert code == 0
    assert "已刪除" in out
    assert not (root / "pr-10").exists()
    assert (root / "pr-11").exists()
    assert (root / "pr-121-before").exists()
    assert (root / "pr-0").exists()
    assert symlink.exists()
    assert (outside / "target" / "shot.png").exists()
    assert (chat_scratch / "keep.txt").exists()


def test_main_skips_all_and_returns_error_when_gh_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root = tmp_path / ".screenshots"
    _make_dir_with_file(root, "pr-10")

    def _boom() -> dict[int, str]:
        raise cleanup_screenshots.GhLookupError("gh 執行失敗（exit 1）")

    monkeypatch.setattr(cleanup_screenshots, "_fetch_merged_prs", _boom)
    monkeypatch.setattr(cleanup_screenshots, "_screenshots_root", lambda: root)

    code = cleanup_screenshots.main(["--apply"])
    captured = capsys.readouterr()
    assert code != 0
    assert "gh" in (captured.out + captured.err)
    assert "跳過" in (captured.out + captured.err)
    assert (root / "pr-10").exists()


def test_fetch_merged_prs_parses_json_and_uses_expected_gh_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    class _FakeResult:
        def __init__(self, stdout: str) -> None:
            self.stdout = stdout

    def _fake_run(cmd: list[str], **_kwargs: object) -> _FakeResult:
        calls.append(cmd)
        return _FakeResult(
            '[{"number": 42, "mergedAt": "2026-12-01T00:00:00Z"}, {"number": true, "mergedAt": "2026-12-01T00:00:00Z"}]'
        )

    monkeypatch.setattr(cleanup_screenshots.subprocess, "run", _fake_run)
    result = cleanup_screenshots._fetch_merged_prs()
    assert calls == [["gh", "pr", "list", "--state", "merged", "--limit", "1000", "--json", "number,mergedAt"]]
    assert result == {42: "2026-12-01T00:00:00Z"}
