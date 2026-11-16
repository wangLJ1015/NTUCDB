"""人工標註（J11）：抽樣產生標註表，並以標註結果計算 Gemini 抽取與文章對應的準確度。

標註表只列網址與標題，不列 Gemini 的答案，避免影響判讀；標註由組員親手完成（H-13），
程式只負責抽樣與比對。網址是跨資料庫穩定的鍵（production 重跑後代號會不同）。

* 抽樣：已建立站外評價的文章 40 篇、只存文章（多課或對不上）的 10 篇，共 50 篇；其中 10 篇
  （有站外評價的 8 篇、只存文章的 2 篇）標為「雙人」，由第二位標註者另外標註，用來檢查一致性。
  兩組混在一起洗牌後才依順序編號，標註者不能由 `sample_id` 推知系統是否建立了評價
  （P4-r1 建議 6）。
* 比對：班次（學期＋流水號）是否相同、四項分數完全相同與相差不超過 1 的比例、平均絕對誤差、
  標籤的 Jaccard 相似度；雙人標註另外比較兩位標註者之間的一致程度。
"""

from __future__ import annotations

import csv
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean

import psycopg

from etl.gemini import TAG_VOCABULARY

SAMPLE_SEED = 1118
WITH_REVIEW = 40
WITHOUT_REVIEW = 10
DOUBLE_WITH_REVIEW = 8
DOUBLE_WITHOUT_REVIEW = 2

SHEET_COLUMNS = [
    "sample_id",
    "double",
    "url",
    "title",
    "annotator",
    "semester",
    "serial_no",
    "teacher",
    "course_name",
    "multi_course",
    "quality",
    "coolness",
    "sweetness",
    "substance",
    "tags",
    "notes",
]
SCORES = ("quality", "coolness", "sweetness", "substance")

ARTICLES_WITH_REVIEW = """
    SELECT a.original_url, a.title
    FROM external_article AS a
    WHERE a.platform = 'PTT'
      AND EXISTS (SELECT 1 FROM external_review AS e WHERE e.article_id = a.article_id)
    ORDER BY a.original_url"""

ARTICLES_WITHOUT_REVIEW = """
    SELECT a.original_url, a.title
    FROM external_article AS a
    WHERE a.platform = 'PTT'
      AND NOT EXISTS (SELECT 1 FROM external_review AS e WHERE e.article_id = a.article_id)
    ORDER BY a.original_url"""

AI_ANSWER = """
    SELECT o.academic_year, o.term, o.serial_no,
           r.quality_score, r.coolness_score, r.sweetness_score, r.substance_score,
           coalesce(array_agg(t.tag ORDER BY t.tag) FILTER (WHERE t.tag IS NOT NULL), '{}') AS tags
    FROM external_article AS a
    JOIN external_review AS e ON e.article_id = a.article_id
    JOIN remark AS r ON r.remark_id = e.remark_id
    JOIN course_offering AS o ON o.offering_id = r.offering_id
    LEFT JOIN remark_tag AS t ON t.remark_id = r.remark_id
    WHERE a.original_url = %(url)s AND r.score_source = 'AI'
    GROUP BY o.academic_year, o.term, o.serial_no, r.remark_id"""


def write_sheet(conn: psycopg.Connection, directory: Path) -> Path:
    rng = random.Random(SAMPLE_SEED)
    with_review = conn.execute(ARTICLES_WITH_REVIEW).fetchall()
    without = conn.execute(ARTICLES_WITHOUT_REVIEW).fetchall()
    conn.rollback()
    picked = rng.sample(with_review, min(WITH_REVIEW, len(with_review)))
    picked_without = rng.sample(without, min(WITHOUT_REVIEW, len(without)))
    rows = [
        {"double": "是" if i < DOUBLE_WITH_REVIEW else "", "url": url, "title": title}
        for i, (url, title) in enumerate(picked)
    ] + [
        {"double": "是" if i < DOUBLE_WITHOUT_REVIEW else "", "url": url, "title": title}
        for i, (url, title) in enumerate(picked_without)
    ]
    rng.shuffle(rows)
    rows.sort(key=lambda r: r["double"] != "是")  # 雙人的 10 篇放最前面，方便第二位標註者
    for index, row in enumerate(rows, start=1):  # 洗牌後才編號
        row["sample_id"] = f"S{index:02d}"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "sheet.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SHEET_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in SHEET_COLUMNS})
    return path


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _semester_key(semester: str, serial: str) -> str | None:
    semester, serial = semester.strip(), serial.strip()
    return f"{semester}/{serial}" if semester and serial else None


def _tags(text: str) -> set[str]:
    parts = {p.strip() for p in text.replace("，", "、").replace(",", "、").split("、")}
    unknown = parts - set(TAG_VOCABULARY) - {""}
    if unknown:
        raise ValueError(f"標籤不在判讀準則的清單中：{sorted(unknown)}")
    return parts - {""}


def _jaccard(a: set[str], b: set[str]) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def _score_value(text: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    value = int(text)
    if not 1 <= value <= 5:
        raise ValueError(f"分數必須是 1–5：{text}")
    return value


def _rate(values: list[bool]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def score(conn: psycopg.Connection, sheet: Path, filled: list[Path]) -> dict:
    """比對標註結果與資料庫中的 AI 結果；每個檔案是一位標註者的標註表。"""
    sample = {row["url"]: row for row in _read(sheet)}
    annotations: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)  # url → 標註者 → 列
    for path in filled:
        for row in _read(path):
            if row["url"] not in sample or not row.get("annotator", "").strip():
                continue
            annotations[row["url"]][row["annotator"].strip()] = row

    mapping, exact, within1, abs_err, jaccard = (
        [],
        defaultdict(list),
        defaultdict(list),
        defaultdict(list),
        [],
    )
    no_review_agree = []
    for url, by_annotator in annotations.items():
        primary = sorted(by_annotator.items())[0][1]
        answers = conn.execute(AI_ANSWER, {"url": url}).fetchall()
        human_key = _semester_key(primary["semester"], primary["serial_no"])
        if not answers:
            # 系統沒有建立評價：標註者也認為是多課或無法確定唯一班次時算對。
            no_review_agree.append(primary["multi_course"].strip() == "是" or human_key is None)
            continue
        ai_keys = {f"{y}-{t}/{s}" for y, t, s, *_ in answers}
        mapping.append(human_key in ai_keys)
        year, term, serial, *ai_scores, ai_tags = answers[0]
        for name, ai_value in zip(SCORES, ai_scores, strict=True):
            human = _score_value(primary[name])
            if human is None:
                continue
            exact[name].append(human == ai_value)
            within1[name].append(abs(human - ai_value) <= 1)
            abs_err[name].append(abs(human - ai_value))
        jaccard.append(_jaccard(_tags(primary["tags"]), set(ai_tags)))
    conn.rollback()

    agreement = defaultdict(list)
    for by_annotator in annotations.values():
        if len(by_annotator) < 2:
            continue
        a, b = (row for _, row in sorted(by_annotator.items())[:2])
        agreement["mapping"].append(
            _semester_key(a["semester"], a["serial_no"])
            == _semester_key(b["semester"], b["serial_no"])
        )
        for name in SCORES:
            x, y = _score_value(a[name]), _score_value(b[name])
            if x is not None and y is not None:
                agreement[f"{name}_within1"].append(abs(x - y) <= 1)
        agreement["tags_jaccard"].append(_jaccard(_tags(a["tags"]), _tags(b["tags"])))

    return {
        "annotated_articles": len(annotations),
        "with_ai_review": len(mapping),
        "mapping_accuracy": _rate(mapping),
        "no_review_agreement": _rate(no_review_agree),
        "scores": {
            name: {
                "exact": _rate(exact[name]),
                "within_1": _rate(within1[name]),
                "mae": round(mean(abs_err[name]), 3) if abs_err[name] else None,
            }
            for name in SCORES
        },
        "tags_jaccard": round(mean(jaccard), 3) if jaccard else None,
        "inter_annotator": {
            key: (round(mean(values), 3) if key == "tags_jaccard" else _rate(values))
            for key, values in agreement.items()
        },
    }
