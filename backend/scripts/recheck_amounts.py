"""用新的規則重算已存的 verification["amounts"]：官網寫免學費就是 100%（issue #150）。不呼叫 AI、不改金額本身。

用法：
  uv run python scripts/recheck_amounts.py                 只出報告（預設，不寫入）
  uv run python scripts/recheck_amounts.py --apply         先備份要改的列，再寫入
  uv run python scripts/recheck_amounts.py --restore 檔案   用備份檔還原

只看 percent 是 100、沒有金額、狀態是 supported 或 number_not_in_quote 的項目；這兩種狀態表示引用已在原文找到過，
所以不用再讀原文，拿引用本身重跑規則就好。
原本通過、重算後卻不通過（倒退）的只要有一筆，就以結束碼 1 結束，什麼都不寫。
"""
