# 讓測試能 import scripts/ 底下的 pr_policy.py
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
