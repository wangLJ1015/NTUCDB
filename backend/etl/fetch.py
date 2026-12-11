"""有禮貌的 HTTP 抓取：固定 User-Agent、請求之間的間隔、暫時性錯誤重試。

快取只用在公開的課程資料（台大課程網的查詢結果頁）。PTT 文章的內文不得落地
（AGENTS.md H-14），所以抓 PTT 時不傳 `cache_path`，內文只留在記憶體中。

`offline=True` 時只讀快取，快取沒有的頁面直接丟出 `FetchError`，不連網（藍圖 3.0.40：
`public` branch 重新匯入成績時，課程網的查詢只讀 `data/cache/nol/`）。
"""

from __future__ import annotations

import http.client
import time
import urllib.error
import urllib.request
from pathlib import Path

USER_AGENT = "NTUCDB-course-project/0.1 (NTU database course final project; low-rate crawler)"


class FetchError(RuntimeError):
    pass


class Fetcher:
    def __init__(
        self,
        *,
        delay: float = 1.5,
        retries: int = 3,
        timeout: float = 60,
        offline: bool = False,
    ) -> None:
        self.delay = delay
        self.offline = offline
        self.retries = retries
        self.timeout = timeout
        self._last = 0.0
        self.requests = 0

    def _wait(self) -> None:
        gap = time.monotonic() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last = time.monotonic()

    def get(
        self,
        url: str,
        *,
        cache_path: Path | None = None,
        headers: dict[str, str] | None = None,
    ) -> str:
        if cache_path is not None and cache_path.is_file():
            return cache_path.read_text(encoding="utf-8")
        if self.offline:
            raise FetchError(f"只讀快取，但快取中沒有這個頁面：{url}（{cache_path}）")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
        last_error: Exception | None = None
        for attempt in range(self.retries):
            self._wait()
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    body = response.read()
                    charset = response.headers.get_content_charset() or "utf-8"
                self.requests += 1
                text = body.decode(charset, errors="replace")
                if cache_path is not None:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(text, encoding="utf-8")
                return text
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    raise FetchError(f"404：{url}") from exc
                last_error = exc
            # 回應讀到一半中斷（IncompleteRead 等）也是暫時性錯誤
            except (
                urllib.error.URLError,
                TimeoutError,
                ConnectionError,
                http.client.HTTPException,
            ) as exc:
                last_error = exc
            time.sleep(self.delay * (2**attempt))
        raise FetchError(f"抓取失敗：{url}（{last_error}）")
