"""把本機快照增量上傳到 GCS，並核對每個檔案的雜湊（ADR-155）。

用法：uv run python scripts/sync_snapshots.py [--verify] [--snapshot-dir 路徑]
"""
