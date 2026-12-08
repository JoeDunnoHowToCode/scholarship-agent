"""新舊兩版網頁的文字差在哪裡（docs/change-update-plan.md 段 1）。

只回答「哪些文字是新的、哪些不見了」，不判斷和獎學金有沒有關係；判斷交給後面的步驟。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Lines:
    """變動的行：新版才有的（added）、舊版才有的（removed）。兩邊都空就是沒有真正的變動。"""

    added: list[str]
    removed: list[str]

    def __bool__(self) -> bool:
        return bool(self.added or self.removed)


def changed_lines(old_text: str, new_text: str) -> Lines:
    """還沒實作：先把每一行都當成變動（等於現在「雜湊變了就算變」的做法）。"""
    return Lines(added=new_text.splitlines(), removed=old_text.splitlines())
