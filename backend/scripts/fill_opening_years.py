"""把已存申請期漏掉的開放日補上：官網只寫月日時，用截止日推算年份（issue #170）。"""

from sqlalchemy.orm import Session


def run(session: Session, argv: list[str]) -> int:
    raise NotImplementedError
