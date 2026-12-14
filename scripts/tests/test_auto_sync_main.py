"""scripts/auto_sync_main.py 與 .agents/hooks.json 的端對端測試。"""

import io
import json
from pathlib import Path

import auto_sync_main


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
