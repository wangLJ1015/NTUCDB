"""以 Gemini 從 PTT 評價文抽取四項分數與標籤（BR-27：文中有分數就抽取，沒有就依內文估算）。

文章內文只放在這次請求中送出，不寫入任何檔案（H-14）。快取只存抽取結果（分數、標籤、
提到幾門課）與模型名稱，讓 ETL 重跑時不必再呼叫 Gemini。
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_MODEL = "gemini-3.5-flash-lite"
API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_BODY_CHARS = 12_000

# 固定的標籤字彙：讓同一個概念只有一種寫法，X05 的標籤共現分析才有意義。
# 標註表與判讀準則（docs/report/annotation/guide.md）使用同一份清單。
TAG_VOCABULARY = (
    "涼課",
    "甜課",
    "硬課",
    "作業多",
    "作業少",
    "考試難",
    "考試簡單",
    "報告多",
    "分組報告",
    "會點名",
    "不點名",
    "教學清楚",
    "老師用心",
    "內容實用",
    "內容有趣",
    "給分嚴格",
    "英文授課",
    "有錄影",
)
MAX_TAGS = 5

SCORE_GUIDE = """\
四項分數都是 1 到 5 的整數：
- quality（品質）：整體教學品質與推薦程度。5＝非常推薦、教得很好；1＝完全不推薦。
- coolness（涼度）：修課負擔，分數越高負擔越輕。5＝幾乎不用花時間；1＝負擔非常重。
- sweetness（甜度）：給分寬鬆程度。5＝很容易拿到高分（例如大多 A 以上）；1＝給分很嚴格、容易被當。
- substance（扎實度）：學到的東西多寡與內容深度。5＝非常扎實、收穫很多；1＝幾乎學不到東西。
文中若有明確的評分（例如星等「甜度 ★★★★☆」、分數「涼度 4/5」、十分制），換算成 1 到 5；
沒有就依內文的描述估算。"""

PROMPT = """\
你會讀到一篇台大 PTT NTUcourse 版的課程評價文。請依下列準則判讀，只輸出 JSON。

{score_guide}

tags：從下列清單中選出最符合內文的 0 到 {max_tags} 個標籤，不得使用清單以外的字：
{vocabulary}

course_count：這篇文章分別評價了幾門不同的課（同一門課的不同面向只算一門）。

標題：{title}

內文：
{body}
"""

RESPONSE_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "quality": {"type": "INTEGER"},
        "coolness": {"type": "INTEGER"},
        "sweetness": {"type": "INTEGER"},
        "substance": {"type": "INTEGER"},
        "tags": {"type": "ARRAY", "items": {"type": "STRING", "enum": list(TAG_VOCABULARY)}},
        "course_count": {"type": "INTEGER"},
    },
    "required": ["quality", "coolness", "sweetness", "substance", "tags", "course_count"],
}


class GeminiError(RuntimeError):
    pass


class QuotaExhausted(GeminiError):
    """配額用盡：停止這一輪，下次重跑時從還沒處理的文章繼續。"""


@dataclass(frozen=True)
class Extraction:
    quality: int
    coolness: int
    sweetness: int
    substance: int
    tags: tuple[str, ...]
    course_count: int
    model: str

    @property
    def scores(self) -> tuple[int, int, int, int]:
        return (self.quality, self.coolness, self.sweetness, self.substance)


def build_prompt(title: str, body: str) -> str:
    return PROMPT.format(
        score_guide=SCORE_GUIDE,
        max_tags=MAX_TAGS,
        vocabulary="、".join(TAG_VOCABULARY),
        title=title,
        body=body[:MAX_BODY_CHARS],
    )


SCORE_FIELDS = ("quality", "coolness", "sweetness", "substance")


def _int_field(payload: dict, name: str) -> int:
    if name not in payload:
        raise GeminiError(f"輸出缺少欄位 {name}")
    value = payload[name]
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        # 錯誤訊息只留欄位名稱與型態，不帶模型的輸出（可能抄了文章內文，H-14）
        raise GeminiError(f"欄位 {name} 的型態不對：{type(value).__name__}") from None


def parse_extraction(payload: dict, model: str) -> Extraction:
    """驗證 Gemini 的輸出；分數超出 1–5 或缺欄位時報錯，不自行修正。

    錯誤訊息只含欄位名稱與型態，不含模型輸出的任何內容，也不串接原例外（藍圖 3.0.24 J17-2）。
    """
    if not isinstance(payload, dict):
        raise GeminiError(f"輸出不是 JSON 物件：{type(payload).__name__}")
    scores = [_int_field(payload, name) for name in SCORE_FIELDS]
    course_count = _int_field(payload, "course_count")
    if "tags" not in payload:
        raise GeminiError("輸出缺少欄位 tags")
    raw_tags = payload["tags"]
    if not isinstance(raw_tags, list):
        raise GeminiError(f"欄位 tags 的型態不對：{type(raw_tags).__name__}")
    out_of_range = [
        name for name, score in zip(SCORE_FIELDS, scores, strict=True) if not 1 <= score <= 5
    ]
    if out_of_range:
        raise GeminiError(f"分數超出 1–5：{'、'.join(out_of_range)}")
    tags: list[str] = []
    for tag in raw_tags:
        if isinstance(tag, str) and tag in TAG_VOCABULARY and tag not in tags:
            tags.append(tag)
    return Extraction(*scores, tuple(sorted(tags[:MAX_TAGS])), max(course_count, 1), model)


class GeminiClient:
    def __init__(
        self,
        api_key: str,
        cache_dir: Path,
        *,
        model: str = DEFAULT_MODEL,
        min_interval: float = 4.5,
        timeout: float = 90,
    ) -> None:
        self.api_key = api_key
        self.cache_dir = cache_dir
        self.model = model
        self.min_interval = min_interval
        self.timeout = timeout
        self._last = 0.0
        self.calls = 0

    def _cache_path(self, url: str) -> Path:
        return self.cache_dir / f"{hashlib.sha1(url.encode()).hexdigest()}.json"

    def cached(self, url: str) -> Extraction | None:
        path = self._cache_path(url)
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        data["tags"] = tuple(data["tags"])
        return Extraction(**data)

    def extract(self, url: str, title: str, body: str) -> Extraction:
        hit = self.cached(url)
        if hit is not None:
            return hit
        payload = self._call(build_prompt(title, body))
        extraction = parse_extraction(payload, self.model)
        path = self._cache_path(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(extraction)
        data["tags"] = list(extraction.tags)
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return extraction

    def _call(self, prompt: str) -> dict:
        body = json.dumps(
            {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0,
                    "responseMimeType": "application/json",
                    "responseSchema": RESPONSE_SCHEMA,
                },
            }
        ).encode()
        request = urllib.request.Request(
            API_URL.format(model=self.model),
            data=body,
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        for attempt in range(5):
            gap = time.monotonic() - self._last
            if gap < self.min_interval:
                time.sleep(self.min_interval - gap)
            self._last = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    result = json.load(response)
                self.calls += 1
                text = result["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")
                # 服務商的回應只用來判斷配額，不放進錯誤訊息（藍圖 3.0.24 J17-2）
                if exc.code == 429:
                    if "PerDay" in detail or "per day" in detail.lower():
                        raise QuotaExhausted("Gemini 每日配額已用盡") from None
                    time.sleep(min(60, 10 * (attempt + 1)))
                    continue
                if exc.code >= 500:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise GeminiError(f"Gemini 回應 HTTP {exc.code}") from None
            except (
                urllib.error.URLError,
                TimeoutError,
                KeyError,
                IndexError,
                json.JSONDecodeError,
            ):
                time.sleep(5 * (attempt + 1))
        raise GeminiError("Gemini 連續失敗 5 次")
