"""PTT NTUcourse 版的文章列表與文章內容。

內文只在處理過程中留在記憶體（AGENTS.md H-14）：`fetch_article` 回傳的 `PttArticle.body`
用完即丟，不寫入快取、資料庫或任何檔案。資料庫只存網址、標題與發文時間（BR-25）。
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

from app.external_url import normalize_article_url
from etl.fetch import Fetcher

BOARD = "NTUcourse"
BASE = "https://www.ptt.cc"
INDEX_URL = f"{BASE}/bbs/{BOARD}/index{{page}}.html"

_LIST_ITEM_RE = re.compile(
    r'<div class="title">\s*<a href="(/bbs/[A-Za-z0-9_\-]+/M\.(\d+)\.A\.[0-9A-Za-z]{3}\.html)">'
    r"(.*?)</a>",
    re.S,
)
_PREV_PAGE_RE = re.compile(r'href="/bbs/[A-Za-z0-9_\-]+/index(\d+)\.html">[^<]*上頁')
_MAIN_RE = re.compile(r'<div id="main-content"[^>]*>(.*?)<div id="article-polling"', re.S)
_META_RE = re.compile(
    r'<span class="article-meta-tag">([^<]*)</span><span class="article-meta-value">([^<]*)</span>'
)
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class ListItem:
    url: str  # 標準化後的網址
    title: str
    posted_at: datetime  # 由文章代號 M.<unix 時間> 取得


@dataclass
class PttArticle:
    url: str
    title: str
    posted_at: datetime
    body: str  # 只在記憶體中使用，不得落地


def _unescape(text: str) -> str:
    return html.unescape(_TAG_RE.sub("", text)).replace("\xa0", " ").strip()


def parse_index(page: str) -> tuple[list[ListItem], int | None]:
    """列表頁 → (文章, 上一頁的頁碼)。被刪除的文章沒有連結，自然略過。"""
    items = []
    for path, stamp, title in _LIST_ITEM_RE.findall(page):
        items.append(
            ListItem(
                url=normalize_article_url(BASE + path).url,
                title=_unescape(title),
                posted_at=datetime.fromtimestamp(int(stamp), UTC),
            )
        )
    prev = _PREV_PAGE_RE.search(page)
    return items, int(prev.group(1)) if prev else None


def parse_article(page: str, item: ListItem) -> PttArticle:
    main = _MAIN_RE.search(page)
    content = main.group(1) if main else page
    meta = {tag.strip(): value.strip() for tag, value in _META_RE.findall(content)}
    content = re.sub(r'<div class="article-metaline[^"]*">.*?</div>', "", content, flags=re.S)
    content = re.sub(r'<div class="push">.*?</div>', "", content, flags=re.S)
    body = html.unescape(_TAG_RE.sub("", content)).replace("\xa0", " ")
    body = body.split("※ 發信站:")[0].split("※ 發信站：")[0]
    title = html.unescape(meta.get("標題", "")) or item.title
    return PttArticle(url=item.url, title=title.strip(), posted_at=item.posted_at, body=body)


class PttClient:
    def __init__(self, fetcher: Fetcher) -> None:
        self.fetcher = fetcher
        self._cookie = {"Cookie": "over18=1"}

    def iter_index(self, since: datetime) -> Iterator[ListItem]:
        """從最新一頁往回走，直到整頁的文章都早於 `since`。置底文會被略過。"""
        page_no: int | None = None
        seen: set[str] = set()
        while True:
            url = INDEX_URL.format(page="" if page_no is None else page_no)
            page = self.fetcher.get(url, headers=self._cookie)
            items, prev = parse_index(page)
            # 最新一頁底下的置底文（公告、整理）發文時間很早，依 since 排除即可。
            fresh = [item for item in items if item.posted_at >= since and item.url not in seen]
            for item in fresh:
                seen.add(item.url)
                yield item
            if prev is None or (items and all(item.posted_at < since for item in items)):
                break
            page_no = prev

    def fetch_article(self, item: ListItem) -> PttArticle:
        page = self.fetcher.get(item.url, headers=self._cookie)
        return parse_article(page, item)
