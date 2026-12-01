-- id: M01
-- feature: 系所列表
-- owner: SuperYoruko（T1，簡單）
-- api: API-07
-- rules: BR-07
-- params:
--   include_deleted boolean
-- returns:
--   dept_code text
--   dept_name text
--   college_name text
--   status text
--   course_count bigint
-- order: `college_name`、`dept_code`；不分頁
-- performance: MVP p95 < 50 ms
-- requirements:
--   1. 回傳所有 Active 的系所，包括沒有任何課程的系所（`course_count = 0`）；`include_deleted` 為真時另含已刪除的系所（供後臺恢復）。
--   2. `course_count` 只計算該系所開設、Active、且 `merged_into` 為空的課程。
-- test points:
--   沒有課程的系所出現且計數為 0；已併入他課與已刪除的課程不計入；已刪除的系所只在 `include_deleted` 為真時出現。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_m01.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL

SELECT
    d.dept_code::text AS dept_code,
    d.dept_name::text AS dept_name,
    d.college_name::text AS college_name,
    d.status::text AS status,
    COUNT(c.course_code) AS course_count
FROM department AS d
LEFT JOIN course AS c
    ON d.dept_code = c.dept_code
    AND c.status = 'Active'
    AND c.merged_into IS NULL
WHERE
    d.status = 'Active'
    OR %(include_deleted)s::boolean
GROUP BY
    d.dept_code,
    d.dept_name,
    d.college_name,
    d.status
ORDER BY
    d.college_name ASC,
    d.dept_code ASC;

-- END SQL
