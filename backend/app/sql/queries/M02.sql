-- id: M02
-- feature: 教師搜尋
-- owner: SuperYoruko（T1，簡單）
-- api: API-08
-- rules: BR-11
-- params:
--   q text
--   dept_code text NULL
--   include_deleted boolean
--   limit int
-- returns:
--   instructor_id bigint
--   instructor_name text
--   dept_code text NULL
--   dept_name text NULL
--   status text
--   offering_count bigint
-- order: 姓名與 `q` 完全相同者在前（比對方式同要求 1：去掉前後空白、英文不分大小寫），其次 `offering_count` 由多到少，再依 `instructor_id`；套用 `limit`
-- performance: MVP p95 < 50 ms
-- requirements:
--   1. 教師姓名包含 `q`（去掉前後空白後比對，英文不分大小寫）。
--   2. `dept_code` 有值時只回傳主要所屬系所為該系所的教師。只回傳 Active 的教師；`include_deleted` 為真時另含已刪除的教師。教師所屬的系所已刪除時，`dept_code`、`dept_name` 仍照常回傳。
--   3. `offering_count` 是該教師授課的班次數。
-- edge cases:
--   同名教師分別回傳；沒有所屬系所的教師 `dept_code`、`dept_name` 為空值；`q` 含 `%` 或 `_`。
-- test points:
--   部分比對；同名兩人；排序的三層規則；萬用字元被當成一般字元。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_m02.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL

SELECT
    i.instructor_id,
    i.instructor_name::text AS instructor_name,
    i.dept_code::text AS dept_code,
    d.dept_name::text AS dept_name,
    i.status::text AS status,
    COUNT(oi.offering_id) AS offering_count
FROM instructor AS i
LEFT JOIN department AS d
    ON i.dept_code = d.dept_code
LEFT JOIN offering_instructor AS oi
    ON i.instructor_id = oi.instructor_id
WHERE
    STRPOS(
        LOWER(i.instructor_name),
        LOWER(BTRIM(%(q)s::text))
    ) > 0
    AND (
        %(dept_code)s::text IS NULL
        OR i.dept_code = %(dept_code)s::text
    )
    AND (
        i.status = 'Active'
        OR %(include_deleted)s::boolean
    )
GROUP BY
    i.instructor_id,
    i.instructor_name,
    i.dept_code,
    d.dept_name,
    i.status
ORDER BY
    CASE
        WHEN LOWER(BTRIM(i.instructor_name))
             = LOWER(BTRIM(%(q)s::text))
        THEN 0
        ELSE 1
    END ASC,
    offering_count DESC,
    i.instructor_id ASC
LIMIT %(limit)s::integer;

-- END SQL
