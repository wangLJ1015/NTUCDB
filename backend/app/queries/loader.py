"""查詢檔的載入與 501 行為。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.queries.contract import QueryFile, QueryFileError, file_kind, parse_query_file

QUERIES_DIR = Path(__file__).resolve().parents[1] / "sql" / "queries"
IGNORED_NAMES = frozenset({"README.md", "__init__.py", ".gitkeep"})


class QueryNotImplemented(Exception):
    """查詢檔仍是空白。API 回 501 `query_not_implemented` 與查詢代號（api_spec.md 1.3）。"""

    def __init__(self, query_id: str) -> None:
        super().__init__(f"查詢 {query_id} 尚未完成")
        self.query_id = query_id


class QueryCatalog:
    """一個目錄下的全部查詢檔。建立時讀進記憶體，之後不再讀檔。"""

    def __init__(self, directory: Path = QUERIES_DIR) -> None:
        self.directory = directory
        self._files: dict[tuple[str, str], QueryFile] = {}
        for path in sorted(directory.iterdir()):
            if not path.is_file() or path.name in IGNORED_NAMES:
                continue
            if file_kind(path) is None:
                raise QueryFileError(f"{path.name}：不是查詢檔，不能放在查詢目錄")
            query = parse_query_file(path)
            key = (query.query_id, query.kind)
            if key in self._files:
                raise QueryFileError(
                    f"{path.name} 與 {self._files[key].path.name} 是同一個查詢"
                    f"（{query.query_id}），一個查詢只能有一個查詢檔"
                )
            self._files[key] = query

    def files(self) -> list[QueryFile]:
        return list(self._files.values())

    def ids(self) -> list[str]:
        return sorted({query_id for query_id, _ in self._files})

    def get(self, query_id: str, kind: str) -> QueryFile:
        try:
            return self._files[(query_id, kind)]
        except KeyError:
            part = "SQL" if kind == "sql" else "MongoDB"
            raise KeyError(f"查詢目錄中沒有 {query_id} 的 {part} 查詢檔") from None

    def sql(self, query_id: str) -> QueryFile:
        return self.get(query_id, "sql")

    def mongo(self, query_id: str) -> QueryFile:
        return self.get(query_id, "mongo")

    def implemented(self, query_id: str, kind: str) -> QueryFile:
        """取得已填寫的查詢；仍是空白時丟出 QueryNotImplemented。"""
        query = self.get(query_id, kind)
        if query.is_blank:
            raise QueryNotImplemented(query_id)
        return query


@lru_cache
def get_catalog() -> QueryCatalog:
    return QueryCatalog()
