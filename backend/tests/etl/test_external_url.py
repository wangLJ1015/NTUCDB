"""G-10 網址標準化（data_dictionary.md EXTERNAL_ARTICLE）：每條規則各有測試。"""

import pytest

from app.external_url import InvalidArticleUrl, normalize_article_url

PTT = "https://www.ptt.cc/bbs/NTUcourse/M.1783760423.A.F3A.html"
DCARD = "https://www.dcard.tw/f/ntu/p/240123456"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # 規則 1：前後空白、scheme 改為 https、主機轉小寫
        ("  " + PTT + "  ", PTT),
        ("http://www.ptt.cc/bbs/NTUcourse/M.1783760423.A.F3A.html", PTT),
        ("https://WWW.PTT.CC/bbs/NTUcourse/M.1783760423.A.F3A.html", PTT),
        ("www.ptt.cc/bbs/NTUcourse/M.1783760423.A.F3A.html", PTT),
        # 規則 2：去掉 query、fragment 與結尾的 /
        (PTT + "?from=search", PTT),
        (PTT + "#push-10", PTT),
        (PTT + "/", PTT),
        # 規則 3：ptt.cc 補上 www.，看板與文章代號維持原大小寫
        ("https://ptt.cc/bbs/NTUcourse/M.1783760423.A.F3A.html", PTT),
    ],
)
def test_ptt_urls_are_normalized(raw: str, expected: str) -> None:
    result = normalize_article_url(raw)
    assert result.platform == "PTT"
    assert result.url == expected


def test_ptt_board_and_article_keep_their_case() -> None:
    url = "https://www.ptt.cc/bbs/ntucourse/M.1783760423.A.f3a.html"
    assert normalize_article_url(url).url == url


@pytest.mark.parametrize(
    "raw",
    [
        DCARD,
        "https://dcard.tw/f/ntu/p/240123456",
        "https://m.dcard.tw/f/ntu/p/240123456",
        "https://www.dcard.tw/f/NTU/p/240123456",  # 規則 4：看板轉小寫
        "https://www.dcard.tw/f/ntu/p/240123456-微積分心得",  # slug 去掉
        "https://www.dcard.tw/f/ntu/p/240123456/微積分心得",
        "https://www.dcard.tw/f/ntu/p/240123456?cid=abc#comment",
    ],
)
def test_dcard_urls_are_normalized(raw: str) -> None:
    result = normalize_article_url(raw)
    assert result.platform == "Dcard"
    assert result.url == DCARD


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "https://www.ptt.cc/bbs/NTUcourse/index.html",
        "https://www.ptt.cc/man/NTUcourse/M.1783760423.A.F3A.html",
        "https://www.dcard.tw/f/ntu",
        "https://www.dcard.tw/f/ntu/p/not-a-number",
        "https://www.facebook.com/groups/ntu/posts/1",
        "ftp://www.ptt.cc/bbs/NTUcourse/M.1783760423.A.F3A.html",
        "https://www.ptt.cc:8443/bbs/NTUcourse/M.1783760423.A.F3A.html",
    ],
)
def test_other_urls_are_rejected(raw: str) -> None:
    """規則 5：不符合兩種格式的網址拒絕收錄。"""
    with pytest.raises(InvalidArticleUrl):
        normalize_article_url(raw)
