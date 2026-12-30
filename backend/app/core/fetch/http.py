"""httpx 轉接頭（ADR-027、ADR-028）：robots.txt、限速、條件式請求、被擋偵測。"""

import ssl
import time
from urllib.parse import urlsplit

import httpx
from protego import Protego

from app.core.fetch.base import BlockedError, FetchResult, TemporaryFetchError
from app.core.fetch.etiquette import detect_block, is_challenge, robots_allows

# 官網擋通用工具名稱時改報的名字（ADR-169）：寫明是我們自己，不冒充瀏覽器或其他服務
OWN_NAME = "Mozilla/5.0 (compatible; scholarship-agent/1.0)"
# 只收別種寫法的網站（不含 www.）：上面那種寫法，cambridgetrust.org 會切斷連線（issue #176 實測）、
# tilburguniversity.edu 會回 403（issue #199 實測）
OWN_NAME_BY_SITE = {
    "cambridgetrust.org": "scholarship-agent/1.0",
    "tilburguniversity.edu": "scholarship-agent/1.0",
}
# 比對 robots.txt 只用這一段：整串裡的 Mozilla 會誤配到寫給別人的規則
OWN_TOKEN = "scholarship-agent"


def tls_context() -> ssl.SSLContext:
    """憑證驗證照做（信任鏈、網域名稱、有效期限），只關掉 Python 3.13 預設的嚴格格式檢查。

    教育部憑證鏈的根憑證 TWCA Global Root CA 少了 Subject Key Identifier 欄位，
    嚴格檢查會拒絕連線（ADR-030）。
    """
    context = httpx.create_ssl_context()
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return context


def own_name(site: str) -> str:
    """對這個網站要報的自己的名字。"""
    return OWN_NAME_BY_SITE.get(site.removeprefix("www."), OWN_NAME)


def robots_name(name: str) -> str:
    """拿這個名字去比對 robots.txt 時要用的寫法。"""
    return OWN_TOKEN if OWN_TOKEN in name else name


def robots_refused(status: int, body: str) -> bool:
    """robots.txt 回 403 或 5xx：可能是不認得來訪的名字（uu.se 對預設名稱回 502）。真人驗證不算，不繞過。"""
    return (status == 403 or status >= 500) and not is_challenge(body)


class HttpFetcher:
    """符合 Fetcher 插座；先用 httpx 的預設 User-Agent，被 403 擋掉才改報自己的名字再試一次（ADR-028、169）。"""

    def __init__(self, min_interval_seconds: float) -> None:
        self._client = httpx.Client(follow_redirects=True, timeout=30, verify=tls_context())
        self._min_interval = min_interval_seconds
        # 同一次執行內快取每個網站的 robots.txt（RFC 9309 允許快取最多 24 小時）；
        # 有的網站依名字給不同內容，所以「網站＋名字」各存一份
        self._robots: dict[tuple[str, str], tuple[int, str]] = {}
        # 確定要用自己的名字的網站（ADR-169）：只記在這次執行，後面的頁面不用每頁先被擋一次
        self._own_name_sites: set[str] = set()
        # 每個網站上次請求的時間，用來限速
        self._last_request: dict[str, float] = {}

    @property
    def user_agent(self) -> str:
        return self._client.headers["user-agent"]

    def get(
        self, url: str, *, etag: str | None = None, last_modified: str | None = None
    ) -> FetchResult:
        # 條件式請求：把上次的 ETag／Last-Modified 帶給伺服器，沒更新它會回 304
        headers = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        site = urlsplit(url).netloc
        use_own = site in self._own_name_sites or self._robots_prefers_own_name(url)
        name = own_name(site) if use_own else self.user_agent
        response = self._page(url, name, headers)
        # 只有單純的 403 才換名字；真人驗證頁也可能回 403，那是要擋所有程式，不繞過
        if not use_own and response.status_code == 403 and not is_challenge(response.text):
            try:
                response = self._page(url, own_name(site), headers)
                if response.status_code < 400:
                    self._own_name_sites.add(site)
            except (httpx.RequestError, TemporaryFetchError):
                pass  # 連線被切斷或 robots.txt 讀不到：換名字沒用，照原本的 403 處理

        # httpx 會把 304 當成錯誤，所以先處理：沒更新就不用下載內容
        if response.status_code == 304:
            return FetchResult(str(response.url), 304, b"", "", etag, last_modified)
        content_type = response.headers.get("content-type", "")
        body = response.text if "html" in content_type else ""
        reason = detect_block(response.status_code, body)
        if reason:
            # 界線三：被擋就停（唯一的例外是上面換自己的名字，ADR-169）；伺服器說了多久後再來，就一起帶出去（ADR-116）
            raise BlockedError(reason, response.headers.get("retry-after"))
        response.raise_for_status()  # 其他 4xx、5xx 交給呼叫端當成錯誤處理
        return FetchResult(
            url=str(response.url),
            status=response.status_code,
            content=response.content,
            content_type=content_type,
            etag=response.headers.get("etag"),
            last_modified=response.headers.get("last-modified"),
        )

    def close(self) -> None:
        self._client.close()

    def _robots_prefers_own_name(self, url: str) -> bool:
        """robots.txt 擋掉預設名稱、但讓我們自己的名字讀，就回傳 True。"""
        if not robots_refused(*self._robots_for(url, self.user_agent)):
            return False
        site = urlsplit(url).netloc
        try:
            status, _ = self._robots_for(url, own_name(site))
        except httpx.RequestError:
            # 連不上視同 5xx（RFC 9309）；記下來，同一次執行不再每頁都試
            self._robots[(site, own_name(site))] = (503, "")
            return False
        return status != 403 and status < 500  # 真人驗證頁也是 403／503，一樣不算讀得到

    def _page(self, url: str, name: str, headers: dict[str, str]) -> httpx.Response:
        """用這個名字抓一頁：先讀並遵守這個名字的 robots.txt。"""
        robots_status, robots_txt = self._robots_for(url, name)
        if not robots_allows(robots_status, robots_txt, url, robots_name(name)):
            if robots_status >= 500:
                # 照 RFC 9309 這次不能抓；但這是對方伺服器暫時出錯，不是被擋，稍後再試（ADR-056）
                raise TemporaryFetchError(f"robots.txt 暫時無法讀取（{robots_status}）")
            raise BlockedError("robots.txt 禁止")
        return self._request(url, name, robots_txt, headers)

    def _robots_for(self, url: str, name: str) -> tuple[int, str]:
        parts = urlsplit(url)
        key = (parts.netloc, name)
        if key not in self._robots:
            robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
            # 換名字重讀時，先前讀到的 Crawl-delay 照樣遵守
            _, known = self._robots.get((parts.netloc, self.user_agent), (0, ""))
            response = self._request(robots_url, name, known, {})
            self._robots[key] = (response.status_code, response.text)
        return self._robots[key]

    def _request(
        self, url: str, name: str, robots_txt: str, headers: dict[str, str]
    ) -> httpx.Response:
        # 界線二：同一個網站兩次請求至少間隔 max(設定秒數, robots.txt 的 Crawl-delay)
        host = urlsplit(url).netloc
        interval = max(self._min_interval, self._crawl_delay(robots_txt, name))
        last = self._last_request.get(host)
        if last is not None:
            wait = last + interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
        try:
            return self._client.get(url, headers={**headers, "User-Agent": name})
        finally:
            self._last_request[host] = time.monotonic()

    def _crawl_delay(self, robots_txt: str, name: str) -> float:
        if not robots_txt:
            return 0.0
        delay = Protego.parse(robots_txt).crawl_delay(robots_name(name))
        return float(delay) if delay else 0.0
