"""站外文章網址的標準化（`docs/spec/data_dictionary.md` EXTERNAL_ARTICLE 的 G-10 規則）。

P4 的爬蟲與 P5 的後臺 API 都用這個函式，`EXTERNAL_ARTICLE.original_url` 只存它的結果，
再依 Unique 判斷是否已收錄。

1. 去掉前後空白；scheme 一律改為 https；主機名稱轉小寫。
2. 去掉 query string 與 fragment，去掉路徑結尾的 `/`。
3. PTT：主機一律為 www.ptt.cc，路徑保留 /bbs/<看板>/<文章代號>.html，大小寫不變。
4. Dcard：主機一律為 www.dcard.tw，路徑保留 /f/<看板>/p/<文章編號>，看板轉小寫，
   文章編號之後的 slug 去掉。
5. 不符合上述兩種格式的網址拒絕收錄（後臺回 422）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

PTT_HOSTS = {"www.ptt.cc", "ptt.cc"}
DCARD_HOSTS = {"www.dcard.tw", "dcard.tw", "m.dcard.tw"}

_PTT_PATH_RE = re.compile(r"^/bbs/([A-Za-z0-9_\-]+)/(M\.\d+\.A\.[0-9A-Za-z]{3})\.html$")
# 文章編號之後可能接 `-slug` 或 `/slug`。
_DCARD_PATH_RE = re.compile(r"^/f/([A-Za-z0-9_\-]+)/p/(\d+)(?:[-/].*)?$")
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*://")


class InvalidArticleUrl(ValueError):
    """不是可收錄的 PTT 或 Dcard 文章網址。"""


@dataclass(frozen=True)
class ArticleUrl:
    platform: str  # EXTERNAL_ARTICLE.platform：PTT 或 Dcard
    url: str  # 標準化後的網址


def normalize_article_url(raw: str) -> ArticleUrl:
    text = raw.strip()
    if not text:
        raise InvalidArticleUrl("網址是空的")
    if not _SCHEME_RE.match(text):
        text = "https://" + text
    parts = urlsplit(text)
    if parts.scheme.lower() not in {"http", "https"}:
        raise InvalidArticleUrl(f"不支援的 scheme：{parts.scheme}")
    if parts.port is not None or parts.username or parts.password:
        raise InvalidArticleUrl("網址不得包含連接埠或帳號")
    host = (parts.hostname or "").lower()
    path = parts.path.rstrip("/")

    if host in PTT_HOSTS:
        match = _PTT_PATH_RE.match(path)
        if not match:
            raise InvalidArticleUrl("PTT 網址必須是 /bbs/<看板>/<文章代號>.html")
        board, article = match.groups()
        return ArticleUrl("PTT", f"https://www.ptt.cc/bbs/{board}/{article}.html")

    if host in DCARD_HOSTS:
        match = _DCARD_PATH_RE.match(path)
        if not match:
            raise InvalidArticleUrl("Dcard 網址必須是 /f/<看板>/p/<文章編號>")
        board, post = match.groups()
        return ArticleUrl("Dcard", f"https://www.dcard.tw/f/{board.lower()}/p/{post}")

    raise InvalidArticleUrl(f"只收錄 PTT 與 Dcard 的文章：{host or '（沒有主機名稱）'}")
