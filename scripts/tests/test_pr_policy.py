"""pr_policy 的規則測試。每條規則的測試名稱以 test_r<編號>_ 開頭，可以用 -k r1 只跑一條。"""

from pathlib import Path

from pr_policy import Issue, PullRequest, check

AUTHORIZED = Issue(number=7, body="", labels=["from-plan"])
# 真的 PR 範本：範本改了，測試跟著用新的
PR_TEMPLATE = (Path(__file__).resolve().parents[2] / ".github/pull_request_template.md").read_text(encoding="utf-8")


def test_r1_fails_when_pr_body_has_no_closing_keyword() -> None:
    pr = PullRequest(body="修好列表頁的排序")
    assert any(f.startswith("R1") for f in check(pr, None))


def test_r1_passes_when_pr_body_closes_an_issue() -> None:
    pr = PullRequest(body="修好列表頁的排序\n\nCloses #7")
    assert not any(f.startswith("R1") for f in check(pr, AUTHORIZED))


def test_r2_fails_when_issue_has_no_approval_label() -> None:
    pr = PullRequest(body="Closes #7")
    issue = Issue(number=7, body="", labels=["needs-approval"])
    assert any(f.startswith("R2") for f in check(pr, issue))


def test_r2_fails_when_issue_only_has_the_retired_approved_label() -> None:
    # approved 標籤 2026-12-17 停用（ADR-161）：使用者在對話同意後，標籤要換成 from-plan
    pr = PullRequest(body="Closes #7")
    issue = Issue(number=7, body="", labels=["approved"])
    assert any(f.startswith("R2") for f in check(pr, issue))


def test_r2_passes_for_from_plan_issue() -> None:
    pr = PullRequest(body="Closes #7")
    issue = Issue(number=7, body="", labels=["from-plan"])
    assert not any(f.startswith("R2") for f in check(pr, issue))


def test_r3_fails_when_migration_changes_but_issue_declares_nothing() -> None:
    pr = PullRequest(body="Closes #7", changed_files=["backend/migrations/versions/0042_add_rank.py"])
    issue = Issue(number=7, body="## 目標\n加排名欄位\n\n## 需要核准的項目\n無\n", labels=["from-plan"])
    assert any(f.startswith("R3") for f in check(pr, issue))


def test_r3_fails_when_lockfile_changes_and_section_is_missing() -> None:
    pr = PullRequest(body="Closes #7", changed_files=["frontend/package-lock.json"])
    issue = Issue(number=7, body="## 目標\n加圖表\n", labels=["from-plan"])
    assert any(f.startswith("R3") for f in check(pr, issue))


def test_r3_passes_when_issue_declares_the_threshold_item() -> None:
    pr = PullRequest(body="Closes #7", changed_files=["backend/uv.lock"])
    issue = Issue(number=7, body="## 需要核准的項目\n新增套件 httpx-retry\n", labels=["from-plan"])
    assert not any(f.startswith("R3") for f in check(pr, issue))


def test_r4_fails_when_a_suppression_comment_is_added_without_reason() -> None:
    pr = PullRequest(body="Closes #7", changed_files=["backend/app/x.py"], added_lines=["y = f()  # type: ignore"])
    issue = Issue(number=7, body="## 目標\n修 x\n", labels=["from-plan"])
    assert any(f.startswith("R4") for f in check(pr, issue))


def test_r4_fails_when_ci_workflow_changes_without_reason() -> None:
    pr = PullRequest(body="Closes #7", changed_files=[".github/workflows/ci.yml"])
    issue = Issue(number=7, body="## 檢查變更\n無\n", labels=["from-plan"])
    assert any(f.startswith("R4") for f in check(pr, issue))


def test_r4_fails_when_a_test_is_skipped_without_reason() -> None:
    pr = PullRequest(body="Closes #7", added_lines=['@pytest.mark.skip(reason="flaky")'])
    issue = Issue(number=7, body="", labels=["from-plan"])
    assert any(f.startswith("R4") for f in check(pr, issue))


def test_r4_passes_when_issue_explains_the_check_change() -> None:
    pr = PullRequest(body="Closes #7", changed_files=[".importlinter"], added_lines=["    app.features.search"])
    issue = Issue(number=7, body="## 檢查變更\nsearch 拆成新 feature，分層規則要加它\n", labels=["from-plan"])
    assert not any(f.startswith("R4") for f in check(pr, issue))


def test_r4_fails_when_pyproject_loosens_a_check_without_reason() -> None:
    # 真的在 pyproject.toml 放寬 mypy：修 issue #7 的誤判時，這個仍然要擋
    loosening = "ignore_missing_imports = true"
    pr = PullRequest(
        body="Closes #7",
        changed_files=["backend/pyproject.toml"],
        added_lines=[loosening],
        pyproject_added_lines=[loosening],
    )
    assert any(f.startswith("R4") for f in check(pr, AUTHORIZED))


def test_r4_passes_when_ignore_is_in_code_not_in_pyproject() -> None:
    # issue #7：加套件（改 pyproject）時，程式碼裡正常的 errors="ignore" 不算放寬檢查
    dependency = '    "httpx>=0.28",'
    pr = PullRequest(
        body="Closes #7",
        changed_files=["backend/pyproject.toml", "backend/app/x.py"],
        added_lines=[dependency, 'text.encode("ascii", errors="ignore")'],
        pyproject_added_lines=[dependency],
    )
    assert not any(f.startswith("R4") for f in check(pr, AUTHORIZED))


def test_r4_passes_for_ordinary_code() -> None:
    pr = PullRequest(body="Closes #7", changed_files=["backend/app/x.py"], added_lines=["y = f()"])
    assert not any(f.startswith("R4") for f in check(pr, AUTHORIZED))


def test_r5_fails_when_ui_changes_without_screenshot_section() -> None:
    pr = PullRequest(body="Closes #7", changed_files=["frontend/src/pages/ScholarshipList.tsx"])
    assert any(f.startswith("R5") for f in check(pr, AUTHORIZED))


def test_r5_fails_when_screenshot_section_does_not_say_where() -> None:
    pr = PullRequest(body="Closes #7\n\n## 截圖\n有截圖\n", changed_files=["frontend/src/index.css"])
    assert any(f.startswith("R5") for f in check(pr, AUTHORIZED))


def test_r5_passes_with_orca_gallery_and_all_three_fields() -> None:
    body = (
        "Closes #7\n\n## 截圖\n"
        "- 在哪裡看：回覆內 Orca 內嵌對照頁（`::orca-visual`，標題「PR #12 截圖」）\n"
        "- 檔案位置：/Users/joe/Develop/scholarship-agent/.screenshots/pr-12/\n"
        "- 內容：列表頁改版前後、桌機與手機淺色深色\n"
    )
    pr = PullRequest(body=body, changed_files=["frontend/src/components/Card.tsx"])
    assert not any(f.startswith("R5") for f in check(pr, AUTHORIZED))


def test_r5_passes_with_chat_images_and_all_three_fields() -> None:
    body = (
        "Closes #7\n\n## 截圖\n"
        "- 在哪裡看：對話貼圖（2 張重點截圖）\n"
        "- 檔案位置：/Users/joe/Develop/scholarship-agent/.screenshots/pr-12/\n"
        "- 內容：列表頁改版前後\n"
    )
    pr = PullRequest(body=body, changed_files=["frontend/src/index.css"])
    assert not any(f.startswith("R5") for f in check(pr, AUTHORIZED))


def test_r5_fails_for_old_open_path_only_format() -> None:
    body = (
        "Closes #7\n\n## 截圖\n"
        "- 在哪裡看：Claude Code 桌面 App，session「list-sort」，已傳送 2 張\n"
        "- 檔案位置：/Users/joe/Develop/scholarship-agent/.screenshots/pr-12/\n"
        "- 怎麼打開：open /Users/joe/Develop/scholarship-agent/.screenshots/pr-12/\n"
    )
    pr = PullRequest(body=body, changed_files=["frontend/src/components/Card.tsx"])
    assert any(f.startswith("R5") for f in check(pr, AUTHORIZED))


def test_r5_fails_when_any_fixed_field_is_missing_or_empty() -> None:
    fields = {
        "在哪裡看": "Orca 內嵌對照頁",
        "檔案位置": "/Users/joe/Develop/scholarship-agent/.screenshots/pr-12/",
        "內容": "列表頁改版前後",
    }
    for missing in fields:
        lines = [f"- {name}：{value}" for name, value in fields.items() if name != missing]
        body = "Closes #7\n\n## 截圖\n" + "\n".join(lines) + "\n"
        pr = PullRequest(body=body, changed_files=["frontend/src/components/Card.tsx"])
        assert any(f.startswith("R5") for f in check(pr, AUTHORIZED)), f"缺 {missing} 應失敗"
    for empty in fields:
        lines = [f"- {name}：{' ' if name == empty else value}" for name, value in fields.items()]
        body = "Closes #7\n\n## 截圖\n" + "\n".join(lines) + "\n"
        pr = PullRequest(body=body, changed_files=["frontend/src/components/Card.tsx"])
        assert any(f.startswith("R5") for f in check(pr, AUTHORIZED)), f"{empty} 空白應失敗"


def test_r5_fails_when_where_does_not_mention_gallery_or_chat_images() -> None:
    body = (
        "Closes #7\n\n## 截圖\n"
        "- 在哪裡看：open /Users/joe/Develop/scholarship-agent/.screenshots/pr-12/\n"
        "- 檔案位置：/Users/joe/Develop/scholarship-agent/.screenshots/pr-12/\n"
        "- 內容：列表頁改版前後\n"
    )
    pr = PullRequest(body=body, changed_files=["frontend/src/components/Card.tsx"])
    assert any(f.startswith("R5") for f in check(pr, AUTHORIZED))


def test_r5_fails_when_pr_template_is_left_unfilled() -> None:
    # 範本註解裡的範例文字不算有填（issue #160）
    pr = PullRequest(body=PR_TEMPLATE, changed_files=["frontend/src/index.css"])
    assert any(f.startswith("R5") for f in check(pr, AUTHORIZED))


def test_r5_passes_when_fields_are_filled_and_template_comments_remain() -> None:
    body = PR_TEMPLATE + (
        "\n- 在哪裡看：對話貼圖（2 張）\n"
        "- 檔案位置：/Users/joe/Develop/scholarship-agent/.screenshots/pr-12/\n"
        "- 內容：列表頁改版前後\n"
    )
    pr = PullRequest(body=body, changed_files=["frontend/src/index.css"])
    assert not any(f.startswith("R5") for f in check(pr, AUTHORIZED))


def test_r5_ignores_backend_only_changes() -> None:
    pr = PullRequest(body="Closes #7", changed_files=["backend/app/main.py"])
    assert not any(f.startswith("R5") for f in check(pr, AUTHORIZED))


def test_added_lines_come_from_plus_lines_of_the_patch() -> None:
    from pr_policy import added_lines

    patch = "@@ -1,2 +1,3 @@\n import os\n-x = 1\n+x = 2  # noqa\n+y = 3"
    assert added_lines(patch) == ["x = 2  # noqa", "y = 3"]


def test_r6_fails_when_pr_title_lacks_conventional_prefix() -> None:
    for title in ("", "Fix bug", "文件：RAG 決策"):
        pr = PullRequest(body="Closes #7", title=title)
        assert any(f.startswith("R6") for f in check(pr, AUTHORIZED))


def test_r6_fails_when_pr_title_description_is_english_only() -> None:
    for title in ("feat: add update bell", "docs: update AGENTS.md"):
        pr = PullRequest(body="Closes #7", title=title)
        assert any(f.startswith("R6") for f in check(pr, AUTHORIZED))


def test_r6_passes_for_english_prefix_with_chinese_description() -> None:
    for title in (
        "feat: 新增更新鈴鐺",
        "fix(pr-policy): 修正 R6 標題檢查",
    ):
        pr = PullRequest(body="Closes #7", title=title)
        assert not any(f.startswith("R6") for f in check(pr, AUTHORIZED))


# R7：計畫外的改動要有使用者同意的原句，而且那句真的在 issue 裡（#158）
OWNER = "repo-owner"


def _extra(section_text: str, before: str = "") -> PullRequest:
    return PullRequest(body=f"Closes #7\n\n{before}\n\n## 計畫外的改動\n{section_text}\n\n## 驗證\n通過\n")


def _r7(pr: PullRequest, issue: Issue) -> list[str]:
    return [f for f in check(pr, issue) if f.startswith("R7")]


def test_r7_fails_when_an_extra_change_has_no_approval() -> None:
    pr = _extra("- 截止日多送國家群組\n")
    assert _r7(pr, AUTHORIZED)


def test_r7_passes_when_there_is_no_extra_change() -> None:
    assert _r7(_extra("<!-- 沒有就寫「無」 -->\n無"), AUTHORIZED) == []


def _issue(body: str = "", comments: list[tuple[str, str]] | None = None, author: str = OWNER) -> Issue:
    from pr_policy import Comment

    return Issue(
        number=7,
        body=body,
        labels=["from-plan"],
        author=author,
        owner=OWNER,
        comments=[Comment(author=who, body=text) for who, text in comments or []],
    )


APPROVED_EXTRA = "- 截止日多送國家群組\n  使用者同意：「做，154 同意」"


def test_r7_passes_when_the_approval_is_in_the_issue_or_an_owner_comment() -> None:
    assert _r7(_extra(APPROVED_EXTRA), _issue(body="使用者原話：「做，154\n同意」")) == []
    assert _r7(_extra(APPROVED_EXTRA), _issue(comments=[(OWNER, "做，154 同意")])) == []


def test_r7_fails_when_the_quoted_approval_does_not_exist() -> None:
    assert _r7(_extra(APPROVED_EXTRA), _issue(body="## 目標\n修正核對規則"))


def test_r7_ignores_text_written_by_strangers() -> None:
    # repo 是公開的，任何人都能留言或開 issue
    assert _r7(_extra(APPROVED_EXTRA), _issue(comments=[("stranger", "做，154 同意")]))
    assert _r7(_extra(APPROVED_EXTRA), _issue(body="做，154 同意", author="stranger"))


def test_r7_rejects_a_quote_too_short_to_prove_anything() -> None:
    # 「做」在「## 做法」裡就找得到，不能算同意
    assert _r7(_extra("- 多改一項；使用者同意：「做」"), _issue(body="## 做法\n改規則"))


def test_r7_fails_when_an_extra_change_is_only_mentioned_elsewhere() -> None:
    mention = "- **計畫外補的一項**：截止日送去核對的值帶上國家群組"
    assert _r7(_extra("無", before=mention), AUTHORIZED)
    # 舊 PR 沒有這個欄位也一樣（#154 就是這種寫法）
    assert _r7(PullRequest(body=f"Closes #7\n\n{mention}"), AUTHORIZED)


def test_r7_fails_when_the_section_appears_more_than_once() -> None:
    # 只看第一段的話，第一段寫「無」、第二段才列出來就會通過
    pr = _extra("無\n\n## 計畫外的改動\n- 截止日多送國家群組\n")
    assert any("2 次" in f for f in _r7(pr, AUTHORIZED))


def test_r7_allows_open_prs_without_the_section_and_mentions_in_code() -> None:
    assert _r7(PullRequest(body="Closes #7\n\n修好排序"), AUTHORIZED) == []
    # 討論這條規則本身時，用 `…` 或程式碼區塊包起來就不算
    assert _r7(_extra("無", before="新增 `計畫外的改動` 欄位\n```\n計畫外\n```"), AUTHORIZED) == []


def test_r7_allows_details_elsewhere_once_the_change_is_declared_and_approved() -> None:
    pr = _extra(APPROVED_EXTRA, before="計畫外補的一項：截止日")
    assert _r7(pr, _issue(body="做，154 同意")) == []
