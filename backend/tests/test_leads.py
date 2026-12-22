"""人工找官網的名單檔（issue #138）：commit 進來的 data/leads/*.csv 格式要正確。"""

from collections import Counter

from app.features.scholarships import leads
from app.features.sources.models import SourceKind


def test_every_row_in_the_lists_is_complete_and_added_urls_are_unique() -> None:
    rows = [lead for path in sorted(leads.LEADS_DIR.glob("*.csv")) for lead in leads.read(path)]
    assert rows
    for lead in rows:
        assert lead.result in leads.RESULTS, lead
        assert lead.page_url and lead.name and lead.reason, lead
        if lead.result == "added":
            assert lead.official_url.startswith("http") and lead.country, lead
            assert lead.kind in list(SourceKind), lead
    # 同一個官網只加一次；另一列要寫成 linked
    urls = Counter(lead.official_url for lead in rows if lead.result == "added")
    assert [url for url, count in urls.items() if count > 1] == []
