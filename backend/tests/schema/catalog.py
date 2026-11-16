"""讀取目前 schema（current_schema()）的系統目錄，供比對資料字典與重複執行的測試使用。

這裡的讀取只看 PostgreSQL 的系統目錄，不讀業務資料。
"""

from typing import Any

import psycopg

COLUMNS_SQL = """
SELECT table_name, column_name, ordinal_position, data_type,
       character_maximum_length, numeric_precision, numeric_scale,
       is_nullable, column_default, is_identity, identity_generation
FROM information_schema.columns
WHERE table_schema = current_schema()
ORDER BY table_name, ordinal_position
"""

# contype：p 主鍵、u Unique、f 外鍵、c CHECK。PostgreSQL 18 起 NOT NULL 也記在
# pg_constraint（contype = 'n'），這裡不取，NOT NULL 以 information_schema 的 is_nullable 為準。
CONSTRAINTS_SQL = """
SELECT c.conname AS name,
       c.contype::text AS type,
       t.relname AS table_name,
       ARRAY(
           SELECT a.attname::text
           FROM unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord)
           JOIN pg_attribute AS a ON a.attrelid = c.conrelid AND a.attnum = k.attnum
           ORDER BY k.ord
       ) AS columns,
       ft.relname AS ref_table,
       ARRAY(
           SELECT a.attname::text
           FROM unnest(c.confkey) WITH ORDINALITY AS k(attnum, ord)
           JOIN pg_attribute AS a ON a.attrelid = c.confrelid AND a.attnum = k.attnum
           ORDER BY k.ord
       ) AS ref_columns,
       c.confdeltype::text AS on_delete,
       c.confupdtype::text AS on_update,
       pg_get_constraintdef(c.oid) AS definition
FROM pg_constraint AS c
JOIN pg_class AS t ON t.oid = c.conrelid
LEFT JOIN pg_class AS ft ON ft.oid = c.confrelid
WHERE t.relnamespace = current_schema()::regnamespace
  AND c.contype IN ('p', 'u', 'f', 'c')
ORDER BY t.relname, c.conname
"""

TRIGGERS_SQL = """
SELECT g.tgname AS name,
       t.relname AS table_name,
       (g.tgconstraint <> 0) AS is_constraint,
       g.tgdeferrable AS is_deferrable,
       g.tginitdeferred AS initially_deferred,
       pg_get_triggerdef(g.oid) AS definition
FROM pg_trigger AS g
JOIN pg_class AS t ON t.oid = g.tgrelid
WHERE t.relnamespace = current_schema()::regnamespace
  AND NOT g.tgisinternal
ORDER BY t.relname, g.tgname
"""

INDEXES_SQL = """
SELECT ic.relname AS name,
       t.relname AS table_name,
       i.indisunique AS is_unique,
       i.indnullsnotdistinct AS nulls_not_distinct,
       ARRAY(
           SELECT a.attname::text
           FROM unnest(string_to_array(i.indkey::text, ' ')::int2[])
                WITH ORDINALITY AS k(attnum, ord)
           JOIN pg_attribute AS a ON a.attrelid = i.indrelid AND a.attnum = k.attnum
           ORDER BY k.ord
       ) AS columns
FROM pg_index AS i
JOIN pg_class AS ic ON ic.oid = i.indexrelid
JOIN pg_class AS t ON t.oid = i.indrelid
WHERE t.relnamespace = current_schema()::regnamespace
ORDER BY t.relname, ic.relname
"""

FUNCTIONS_SQL = """
SELECT p.proname AS name, pg_get_functiondef(p.oid) AS definition
FROM pg_proc AS p
WHERE p.pronamespace = current_schema()::regnamespace
ORDER BY p.proname
"""


def _rows(conn: psycopg.Connection, sql: str) -> list[dict[str, Any]]:
    return list(conn.execute(sql).fetchall())


def load_columns(conn: psycopg.Connection) -> list[dict[str, Any]]:
    return _rows(conn, COLUMNS_SQL)


def load_constraints(conn: psycopg.Connection) -> list[dict[str, Any]]:
    return _rows(conn, CONSTRAINTS_SQL)


def load_triggers(conn: psycopg.Connection) -> list[dict[str, Any]]:
    return _rows(conn, TRIGGERS_SQL)


def load_indexes(conn: psycopg.Connection) -> list[dict[str, Any]]:
    return _rows(conn, INDEXES_SQL)


def load_functions(conn: psycopg.Connection) -> list[dict[str, Any]]:
    return _rows(conn, FUNCTIONS_SQL)


def snapshot(conn: psycopg.Connection) -> dict[str, list[dict[str, Any]]]:
    """schema 的完整樣貌；兩次 migration 之後應該完全相同。"""
    return {
        "columns": load_columns(conn),
        "constraints": load_constraints(conn),
        "triggers": load_triggers(conn),
        "indexes": load_indexes(conn),
        "functions": load_functions(conn),
    }
