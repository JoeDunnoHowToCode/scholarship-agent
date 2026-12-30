"""官網擋通用工具名稱時，改報自己的名字再試一次（ADR-169）。網路換成假的網站，不連真的官網。"""

from collections.abc import Callable

import httpx
import pytest

from app.core.fetch.base import BlockedError
from app.core.fetch.http import HttpFetcher

OWN = "Mozilla/5.0 (compatible; scholarship-agent/1.0)"
URL = "https://test-site.example/page"
Site = Callable[[httpx.Request], httpx.Response]


def fetcher_for(site: Site) -> tuple[HttpFetcher, list[tuple[str, str]]]:
    """接到假網站的抓取器，和它送出的每個請求（路徑, 報的名字）；預設名稱記成 default。"""
    log: list[tuple[str, str]] = []
    fetcher = HttpFetcher(0)
    default = fetcher.user_agent

    def handle(request: httpx.Request) -> httpx.Response:
        name = request.headers["user-agent"]
        log.append((request.url.path, "default" if name == default else name))
        return site(request)

    fetcher._client = httpx.Client(transport=httpx.MockTransport(handle))
    return fetcher, log


def is_own(request: httpx.Request) -> bool:
    return "scholarship-agent" in request.headers["user-agent"]


def test_a_403_page_is_retried_once_with_our_own_name_and_the_same_etag() -> None:
    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if not is_own(request):
            return httpx.Response(403)
        return httpx.Response(304 if request.headers.get("if-none-match") == '"v1"' else 200)

    fetcher, _ = fetcher_for(site)
    assert fetcher.get(URL, etag='"v1"').status == 304  # 換名字後，沒更新照樣不用重新下載


def test_a_403_page_under_both_names_is_blocked_after_two_tries() -> None:
    fetcher, log = fetcher_for(lambda r: httpx.Response(404 if r.url.path == "/robots.txt" else 403))
    with pytest.raises(BlockedError, match="403"):
        fetcher.get(URL)
    assert [name for path, name in log if path == "/page"] == ["default", OWN]


def test_a_robots_txt_that_forbids_our_own_name_is_obeyed() -> None:
    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            # 有的網站依來訪的名字給不同的 robots.txt，所以換名字後要重讀
            rules = "User-agent: scholarship-agent\nDisallow: /" if is_own(request) else "User-agent: *\nAllow: /"
            return httpx.Response(200, text=rules)
        return httpx.Response(200 if is_own(request) else 403)

    fetcher, log = fetcher_for(site)
    with pytest.raises(BlockedError, match="robots.txt 禁止"):
        fetcher.get(URL)
    assert ("/page", OWN) not in log


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (429, "Too Many Requests", "429"),  # 太頻繁：要等，不是換名字
        (403, "<title>Just a moment...</title>", "403"),  # 真人驗證頁（Cloudflare 用 403 回）：不繞過
    ],
)
def test_too_many_requests_and_human_checks_never_switch_names(status: int, body: str, reason: str) -> None:
    def site(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(status, html=body)

    fetcher, log = fetcher_for(site)
    with pytest.raises(BlockedError, match=reason):
        fetcher.get(URL)
    assert {name for _, name in log} == {"default"}


def test_a_connection_cut_under_our_own_name_still_counts_as_the_original_403() -> None:
    # 有的網站直接切斷自訂名稱的連線；當成網路錯誤的話，背景工作會一直重試
    def site(request: httpx.Request) -> httpx.Response:
        if is_own(request):
            raise httpx.RemoteProtocolError("Server disconnected")
        return httpx.Response(404 if request.url.path == "/robots.txt" else 403)

    fetcher, _ = fetcher_for(site)
    with pytest.raises(BlockedError, match="403"):
        fetcher.get(URL)


@pytest.mark.parametrize("status", [403, 502])  # 502：uu.se 對預設名稱的回應
def test_when_robots_refuses_the_default_name_the_page_is_fetched_with_our_own(status: int) -> None:
    fetcher, log = fetcher_for(lambda r: httpx.Response(200 if is_own(r) else status))
    assert fetcher.get(URL).status == 200
    assert [name for path, name in log if path == "/page"] == [OWN]


@pytest.mark.parametrize("own_is_cut", [False, True])
def test_when_robots_refuses_both_names_the_default_name_is_kept(own_is_cut: bool) -> None:
    # robots.txt 回 403 照 RFC 9309 視為允許：頁面用預設名稱本來就抓得到的網站，不能因為換名字而壞掉
    def site(request: httpx.Request) -> httpx.Response:
        if own_is_cut and is_own(request):
            raise httpx.RemoteProtocolError("Server disconnected")
        return httpx.Response(403 if request.url.path == "/robots.txt" else 200)

    fetcher, log = fetcher_for(site)
    assert [fetcher.get(URL).status, fetcher.get(URL).status] == [200, 200]
    assert log.count(("/robots.txt", OWN)) == 1  # 知道沒用之後，不再每頁都試


def test_a_run_remembers_which_sites_need_our_own_name() -> None:
    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200 if is_own(request) else 403)

    fetcher, log = fetcher_for(site)
    fetcher.get(URL)
    fetcher.get("https://test-site.example/second")
    fetcher.get("https://test-other.example/other")
    # 第二頁直接用自己的名字；別的網站照樣先用預設名稱
    assert [entry for entry in log if entry[0] in ("/second", "/other")] == [
        ("/second", OWN), ("/other", "default"), ("/other", OWN),
    ]


@pytest.mark.parametrize(
    ("host", "long_form_is_cut"),
    [
        ("cambridgetrust.org", True), ("www.cambridgetrust.org", True),  # 切斷連線（issue #176 實測）
        ("tilburguniversity.edu", False), ("www.tilburguniversity.edu", False),  # 回 403（issue #199 實測）
    ],
)
def test_sites_that_refuse_the_long_form_get_the_short_form_of_our_name(host: str, long_form_is_cut: bool) -> None:
    # 這些網站不收 Mozilla/5.0 (compatible; …)，只收短的寫法
    def site(request: httpx.Request) -> httpx.Response:
        if long_form_is_cut and request.headers["user-agent"].startswith("Mozilla"):
            raise httpx.RemoteProtocolError("Server disconnected")
        return httpx.Response(200 if request.headers["user-agent"] == "scholarship-agent/1.0" else 403)

    fetcher, log = fetcher_for(site)
    assert fetcher.get(f"https://{host}/page").status == 200
    assert log[-1] == ("/page", "scholarship-agent/1.0")


def test_a_human_check_on_robots_under_our_own_name_does_not_count_as_readable() -> None:
    def site(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(403, html="<title>Just a moment...</title>" if is_own(request) else "Forbidden")
        return httpx.Response(200)

    fetcher, log = fetcher_for(site)
    fetcher.get(URL)
    assert ("/page", OWN) not in log
