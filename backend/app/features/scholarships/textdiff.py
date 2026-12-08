"""新舊兩版網頁的文字差在哪裡（docs/change-update-plan.md 段 1）。

只回答「哪些文字是新的、哪些不見了」，不判斷和獎學金有沒有關係；判斷交給後面的步驟。
"""

from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

from app.features.scholarships.relevance import PER_LOAD

# 一段文字至少這麼多字，一邊不見、一邊出現才當成「搬家」（docs/change-update-plan.md「Claude 自行決定」第 8 點）
MIN_MOVED_WORDS = 5


@dataclass(frozen=True)
class Lines:
    """變動的行：新版才有的（added）、舊版才有的（removed）。兩邊都空就是沒有真正的變動。"""

    added: list[str]
    removed: list[str]

    def __bool__(self) -> bool:
        return bool(self.added or self.removed)


def changed_lines(old_text: str, new_text: str) -> Lines:
    """比對新舊兩版的文字，回傳真正變動的片段。

    以「字」為單位比，不以「行」：網站換版型時，同一句話常被拆成兩行或合成一行，
    以行比會把整句都當成變動。整段搬到別的位置（同一段文字一邊不見、一邊出現）也不算變動。
    """
    # 先拿掉每次載入都換的東西（email 代碼、UUID、時間戳；和 ADR-079 的指紋用同一份規則）
    # split() 不給參數：任何空白、換行都當分隔
    old_words, new_words = PER_LOAD.sub("", old_text).split(), PER_LOAD.sub("", new_text).split()
    # autojunk=False：預設會把很常出現的字（例如 the）當雜訊略過，長網頁會因此比錯位置
    matcher = SequenceMatcher(None, old_words, new_words, autojunk=False)
    added: list[str] = []
    removed: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():  # 依序列出相同、替換、刪除、插入的區段
        if tag in ("replace", "delete"):
            removed.append(" ".join(old_words[i1:i2]))
        if tag in ("replace", "insert"):
            added.append(" ".join(new_words[j1:j2]))
    # 搬家：同一段文字在一處被刪、在另一處被加，兩邊各拿掉一次。
    # 只算夠長的段落：兩個類別的截止日互換時，被刪和被加的都只是「12」「26」這種短片段，那是真的變動
    moved = Counter(piece for piece in added if len(piece.split()) >= MIN_MOVED_WORDS) & Counter(removed)
    return Lines(added=_without(added, moved), removed=_without(removed, moved))


def _without(pieces: list[str], moved: Counter[str]) -> list[str]:
    """pieces 去掉搬家的片段；同一段搬了幾次就拿掉幾次。"""
    left = Counter(moved)
    kept: list[str] = []
    for piece in pieces:
        if left[piece] > 0:
            left[piece] -= 1
        else:
            kept.append(piece)
    return kept
