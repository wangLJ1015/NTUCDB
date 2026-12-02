"""背景工作（api_spec.md 第 9 節）：AI 摘要批次（W-27，T-07）與站內評價標籤抽取（W-28）。

- 讀取只透過查詢檔（S01、U05），各只有一個查詢；與寫回之間的一致性由樂觀鎖保證
  （transactions.md 第 6 節）。
- Gemini 呼叫在交易之外；單門課失敗不影響其他課，配額用盡時停止本輪。
- 背景工作在後端行程內的單一執行緒中依序執行；摘要批次每小時一次，或由 API-59 排入。
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Protocol

from etl.gemini import TAG_VOCABULARY

from app.db import Database
from app.queries import QueryNotImplemented
from app.writes.summary import write_ai_tags, write_summary

logger = logging.getLogger(__name__)

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_TAGS = 5


class AiError(RuntimeError):
    pass


class AiQuotaExhausted(AiError):
    pass


class AiClient(Protocol):
    def summarize(self, course: dict[str, Any]) -> str: ...

    def extract_tags(self, content: str) -> list[str]: ...


SUMMARY_PROMPT = """\
你是台大課程評價網站的編輯。以下是一門課的資料（JSON）：課名、系所、學分、四項平均分數
（1–5 分；涼度越高負擔越輕）、站內與站外評價數、常見標籤、最近的評價摘錄與歷年成績分布。
請用繁體中文寫一段 150 到 250 字的摘要，客觀整理修課者的共同看法、負擔與給分情況。
只根據資料內容，不要編造；評價很少時要說明樣本有限。不要提到任何作者。

{data}
"""

TAG_PROMPT = """\
以下是一篇台大課程的站內評價。從下列清單中選出最符合內文的 0 到 {max_tags} 個標籤，
不得使用清單以外的字，只輸出 JSON：{{"tags": [...]}}。
清單：{vocabulary}

內文：
{content}
"""


class GeminiAiClient:
    def __init__(self, api_key: str, model: str, *, timeout: float = 60) -> None:
        self._api_key = api_key
        self._model = model
        self._timeout = timeout

    def _generate(self, prompt: str, *, json_schema: dict[str, Any] | None = None) -> str:
        config: dict[str, Any] = {"temperature": 0.2}
        if json_schema is not None:
            config["responseMimeType"] = "application/json"
            config["responseSchema"] = json_schema
        body = json.dumps(
            {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": config}
        ).encode("utf-8")
        request = urllib.request.Request(
            API_URL.format(model=self._model),
            data=body,
            headers={"Content-Type": "application/json", "x-goog-api-key": self._api_key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise AiQuotaExhausted("Gemini 配額用盡") from None
            raise AiError(f"Gemini 回應 HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise AiError(f"Gemini 呼叫失敗：{exc}") from None
        try:
            return payload["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError):
            raise AiError("Gemini 的回應格式不對") from None

    def summarize(self, course: dict[str, Any]) -> str:
        data = json.dumps(course, ensure_ascii=False, default=str)
        text = self._generate(SUMMARY_PROMPT.format(data=data)).strip()
        if not text:
            raise AiError("Gemini 回傳空白摘要")
        return text

    def extract_tags(self, content: str) -> list[str]:
        prompt = TAG_PROMPT.format(
            max_tags=MAX_TAGS, vocabulary="、".join(TAG_VOCABULARY), content=content[:5000]
        )
        schema = {
            "type": "OBJECT",
            "properties": {
                "tags": {"type": "ARRAY", "items": {"type": "STRING", "enum": list(TAG_VOCABULARY)}}
            },
            "required": ["tags"],
        }
        try:
            raw = json.loads(self._generate(prompt, json_schema=schema))["tags"]
        except (json.JSONDecodeError, KeyError, TypeError):
            raise AiError("Gemini 的標籤輸出格式不對") from None
        return clean_ai_tags(raw)


def clean_ai_tags(raw: list[Any]) -> list[str]:
    tags: list[str] = []
    for tag in raw:
        if isinstance(tag, str) and tag in TAG_VOCABULARY and tag not in tags:
            tags.append(tag)
    return sorted(tags[:MAX_TAGS])


def summary_input(row: dict[str, Any]) -> dict[str, Any]:
    """送給 AI 的資料只取 S01 的欄位；S01 保證不含任何作者資訊（要求 5）。"""
    return {
        "course_name": row["course_name"],
        "dept_name": row["dept_name"],
        "credits": row["credits"],
        "avg": {
            "quality": row["avg_quality"],
            "coolness": row["avg_coolness"],
            "sweetness": row["avg_sweetness"],
            "substance": row["avg_substance"],
            "overall": row["avg_score"],
        },
        "internal_count": row["internal_count"],
        "external_count": row["external_count"],
        "top_tags": row["top_tags"],
        "recent_remarks": row["recent_remarks"],
        "grade_summary": row["grade_summary"],
    }


@dataclass
class SummaryOutcome:
    course_code: str
    written: bool
    cleared: bool


def summarize_rows(
    db: Database, ai: AiClient | None, rows: list[dict[str, Any]]
) -> list[SummaryOutcome]:
    """W-27：對 S01 讀到的每門課生成摘要並以樂觀鎖寫回。"""
    outcomes: list[SummaryOutcome] = []
    for row in rows:
        code = row["course_code"]
        has_data = (row["internal_count"] or 0) + (row["external_count"] or 0) > 0 or bool(
            row["grade_summary"]
        )
        summary: str | None = None
        if has_data:
            if ai is None:
                logger.info("沒有設定 AI，略過 %s 的摘要", code)
                continue
            try:
                summary = ai.summarize(summary_input(row))
            except AiQuotaExhausted:
                logger.warning("Gemini 配額用盡，停止本輪摘要批次")
                break
            except Exception:
                logger.exception("課程 %s 的摘要生成失敗", code)
                continue
        written = db.write(
            lambda tx, code=code, summary=summary, row=row: write_summary(
                tx, code, summary, row["data_as_of"], row["summary_version"]
            )
        )
        if not written:
            logger.info("課程 %s 的摘要在讀取後已改變，丟棄這次結果（T-07）", code)
        outcomes.append(SummaryOutcome(code, written, written and summary is None))
    return outcomes


def read_summary_rows(
    db: Database, course_code: str | None, limit: int, max_remarks: int
) -> list[dict[str, Any]]:
    return db.read(
        lambda repo: repo.run(
            "S01", {"course_code": course_code, "limit": limit, "max_remarks": max_remarks}
        )
    )


def run_summary_batch(
    db: Database, ai: AiClient | None, *, limit: int, max_remarks: int
) -> list[SummaryOutcome]:
    try:
        rows = read_summary_rows(db, None, limit, max_remarks)
    except QueryNotImplemented:
        logger.info("S01 尚未完成，略過摘要批次")
        return []
    return summarize_rows(db, ai, rows)


def run_course_summary(
    db: Database, ai: AiClient | None, course_code: str, *, max_remarks: int
) -> list[SummaryOutcome]:
    try:
        rows = read_summary_rows(db, course_code, 1, max_remarks)
    except QueryNotImplemented:
        logger.info("S01 尚未完成，略過 %s 的摘要", course_code)
        return []
    return summarize_rows(db, ai, rows)


class TagRetryList:
    """標籤抽取失敗的評價（藍圖 3.0.12 P5-8）：下一輪摘要批次開始前先重試。

    放在後端行程的記憶體，後端重新啟動時清空（已知限制，api_spec.md 第 9 節）。
    """

    def __init__(self) -> None:
        self._ids: set[int] = set()
        self._lock = threading.Lock()

    def add(self, remark_id: int) -> None:
        with self._lock:
            self._ids.add(remark_id)

    def discard(self, remark_id: int) -> None:
        with self._lock:
            self._ids.discard(remark_id)

    def snapshot(self) -> list[int]:
        with self._lock:
            return sorted(self._ids)


def _extract(db: Database, ai: AiClient, remark_id: int, retry: TagRetryList | None) -> str:
    """回傳 written、discarded、failed、quota 或 skipped（U05 尚未完成）。"""

    def failed(status: str) -> str:
        logger.exception("評價 %s 的標籤抽取失敗，下一輪批次重試", remark_id)
        if retry is not None:
            retry.add(remark_id)
        return status

    try:
        rows = db.read(
            lambda repo: repo.run(
                "U05", {"remark_id": remark_id, "viewer_id": None, "viewer_is_admin": True}
            )
        )
    except QueryNotImplemented:
        logger.info("U05 尚未完成，略過標籤抽取")
        return "skipped"
    except Exception:
        return failed("failed")
    if not rows or rows[0]["kind"] != "internal" or rows[0]["status"] != "Published":
        if retry is not None:
            retry.discard(remark_id)
        return "discarded"
    row = rows[0]
    try:
        tags = ai.extract_tags(row["content"] or "")
        written = db.write(lambda tx: write_ai_tags(tx, remark_id, row["updated_at"], tags))
    except AiQuotaExhausted:
        return failed("quota")
    except Exception:
        return failed("failed")
    if retry is not None:
        retry.discard(remark_id)  # 寫入成功，或版本已改變而丟棄結果
    return "written" if written else "discarded"


def extract_remark_tags(
    db: Database, ai: AiClient | None, remark_id: int, retry: TagRetryList | None = None
) -> bool:
    """W-28：U05（Admin 身分）讀內文與版本 → AI 抽取 → 版本相同才寫回。

    讀取內文、呼叫 AI、寫回任一步失敗都把評價放進重試清單（P5-13）；寫入成功、或評價
    已不需要抽取（不再公開、版本已改變）時從清單移除。
    """
    if ai is None:
        return False
    return _extract(db, ai, remark_id, retry) == "written"


def run_batch(
    db: Database,
    ai: AiClient | None,
    retry: TagRetryList,
    *,
    limit: int,
    max_remarks: int,
) -> list[SummaryOutcome]:
    """每小時的批次：先重試標籤抽取失敗的評價（P5-8），再生成需要更新的摘要。"""
    if ai is not None:
        for remark_id in retry.snapshot():
            if _extract(db, ai, remark_id, retry) == "quota":
                # 配額用盡：停止本輪剩下的重試，留在清單中（P5-13）
                logger.warning("Gemini 配額用盡，停止本輪的標籤重試")
                break
    return run_summary_batch(db, ai, limit=limit, max_remarks=max_remarks)


class JobRunner:
    """在單一背景執行緒依序執行工作；摘要批次另以計時執行緒每小時排入一次。"""

    def __init__(
        self,
        db: Database,
        ai: AiClient | None,
        *,
        batch_size: int,
        max_remarks: int,
        interval_seconds: int,
        periodic: bool,
    ) -> None:
        self.db = db
        self.ai = ai
        self.batch_size = batch_size
        self.max_remarks = max_remarks
        self.interval_seconds = interval_seconds
        self.periodic = periodic
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ntucdb-jobs")
        self._stop = threading.Event()
        self._timer: threading.Thread | None = None
        self.tag_retry = TagRetryList()

    def start(self) -> None:
        if self.periodic and self._timer is None:
            self._timer = threading.Thread(target=self._loop, name="ntucdb-ai-batch", daemon=True)
            self._timer.start()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            self.submit(self.run_batch)

    def run_batch(self) -> list[SummaryOutcome]:
        return run_batch(
            self.db, self.ai, self.tag_retry, limit=self.batch_size, max_remarks=self.max_remarks
        )

    def submit(self, fn: Callable[[], Any]) -> Future[Any] | None:
        if self._stop.is_set():
            return None

        def guarded() -> Any:
            try:
                return fn()
            except Exception:
                logger.exception("背景工作失敗")
                return None

        return self._executor.submit(guarded)

    def queue_course_summary(self, course_code: str) -> Future[Any] | None:
        return self.submit(
            lambda: run_course_summary(self.db, self.ai, course_code, max_remarks=self.max_remarks)
        )

    def queue_tag_extraction(self, remark_id: int) -> Future[Any] | None:
        return self.submit(lambda: extract_remark_tags(self.db, self.ai, remark_id, self.tag_retry))

    def close(self) -> None:
        self._stop.set()
        self._executor.shutdown(wait=False, cancel_futures=True)
