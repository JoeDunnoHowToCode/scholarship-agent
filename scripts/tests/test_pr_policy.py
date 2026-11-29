"""pr_policy 的規則測試。每條規則的測試名稱以 test_r<編號>_ 開頭，可以用 -k r1 只跑一條。"""

from pr_policy import Issue, PullRequest, check

APPROVED = Issue(number=7, body="", labels=["approved"])


def test_r1_fails_when_pr_body_has_no_closing_keyword() -> None:
    pr = PullRequest(body="修好列表頁的排序")
    assert any(f.startswith("R1") for f in check(pr, None))


def test_r1_passes_when_pr_body_closes_an_issue() -> None:
    pr = PullRequest(body="修好列表頁的排序\n\nCloses #7")
    assert not any(f.startswith("R1") for f in check(pr, APPROVED))
