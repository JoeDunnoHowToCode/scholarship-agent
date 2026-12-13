"""scripts/gemini_review.py 的單元測試。"""

import gemini_review


def test_filter_diff_excludes_lockfiles_and_truncates_large_diff() -> None:
    raw = (
        "diff --git a/backend/uv.lock b/backend/uv.lock\n"
        "+huge lock line\n"
        "diff --git a/frontend/package-lock.json b/frontend/package-lock.json\n"
        "+huge npm lock line\n"
        "diff --git a/backend/app/main.py b/backend/app/main.py\n"
        "+print('hello')\n"
    )
    filtered = gemini_review.filter_diff(raw, max_chars=500)
    assert "backend/uv.lock" not in filtered
    assert "frontend/package-lock.json" not in filtered
    assert "backend/app/main.py" in filtered
    assert "print('hello')" in filtered

    long_raw = "diff --git a/a.py b/a.py\n" + ("+x\n" * 200)
    truncated = gemini_review.filter_diff(long_raw, max_chars=80)
    assert len(truncated) <= 120
    assert "truncated" in truncated.lower()


def test_extract_json_parses_raw_and_fenced_and_rejects_invalid() -> None:
    import pytest

    assert gemini_review.extract_json('{"summary": "ok", "findings": []}') == {
        "summary": "ok",
        "findings": [],
    }
    fenced = 'Here is the review:\n```json\n{"summary": "ok", "findings": []}\n```\nDone.'
    assert gemini_review.extract_json(fenced) == {"summary": "ok", "findings": []}

    with pytest.raises(ValueError):
        gemini_review.extract_json("not json at all")
    with pytest.raises(ValueError):
        gemini_review.extract_json("")
