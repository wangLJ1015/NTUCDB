"""每個查詢測試的已知答案資料，都能原樣寫進資料庫（符合 schema 的約束與 trigger）。

查詢檔留空時，各查詢的 `[sql]` 測試不會執行，也就不會把資料寫進資料庫；這裡另外確認
每份 DATASET 都是合法的資料，並且寫入後的列數與 Python 物件一致。
"""

from __future__ import annotations

import importlib
import re
from pathlib import Path

import psycopg
import pytest

from tests.queries.support.dataset import TABLE_ORDER

MODULES = sorted(
    path.stem
    for path in Path(__file__).parent.glob("test_*.py")
    if re.fullmatch(r"test_[a-z]\d{2}", path.stem)
)

# 每張表的列數；表名是寫死的常數。
COUNT_SQL = {
    "app_user": "SELECT count(*) FROM app_user",
    "admin": "SELECT count(*) FROM admin",
    "department": "SELECT count(*) FROM department",
    "instructor": "SELECT count(*) FROM instructor",
    "course": "SELECT count(*) FROM course",
    "course_term": "SELECT count(*) FROM course_term",
    "course_offering": "SELECT count(*) FROM course_offering",
    "offering_instructor": "SELECT count(*) FROM offering_instructor",
    "remark": "SELECT count(*) FROM remark",
    "internal_review": "SELECT count(*) FROM internal_review",
    "external_article": "SELECT count(*) FROM external_article",
    "external_review": "SELECT count(*) FROM external_review",
    "remark_tag": "SELECT count(*) FROM remark_tag",
    "comment": "SELECT count(*) FROM comment",
    "bookmark": "SELECT count(*) FROM bookmark",
    "remark_like": "SELECT count(*) FROM remark_like",
    "moderation_log": "SELECT count(*) FROM moderation_log",
    "comment_moderation_log": "SELECT count(*) FROM comment_moderation_log",
    "grade_report": "SELECT count(*) FROM grade_report",
}


def _dataset(module_name: str):
    return importlib.import_module(f"tests.queries.{module_name}").DATASET


@pytest.mark.parametrize("module_name", MODULES)
def test_dataset_loads(module_name: str, query_schema_conn: psycopg.Connection) -> None:
    dataset = _dataset(module_name)
    conn = query_schema_conn
    conn.rollback()
    try:
        dataset.load(conn)
        for table in TABLE_ORDER:
            count = conn.execute(COUNT_SQL[table]).fetchone()[0]
            assert count == len(dataset.tables[table]), table
    finally:
        conn.rollback()


@pytest.mark.parametrize("module_name", MODULES)
def test_like_count_matches_likes(module_name: str) -> None:
    """通用要求 12：REMARK.like_count 與 REMARK_LIKE 的列數一致。"""
    dataset = _dataset(module_name)
    for remark in dataset.tables["remark"]:
        likes = [r for r in dataset.tables["remark_like"] if r["remark_id"] == remark["remark_id"]]
        assert remark["like_count"] == len(likes)
