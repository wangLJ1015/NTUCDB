-- id: D01
-- feature: 〔示範〕各學院的系所數
-- owner: agent（示範查詢，不在 docs/spec/query_catalog.md 內，只用來驗證測試機制）
-- params:
--   include_deleted boolean
--   min_depts int
-- returns:
--   college_name text
--   dept_count bigint
--   dept_codes text[]
-- order: `dept_count` 由多到少、`college_name`
-- requirements:
--   1. 每列是一個學院；`dept_count` 是該學院 Active 的系所數，`include_deleted` 為真時也計入已刪除的系所。
--   2. `dept_codes` 是這些系所的代號，依字串排序。
--   3. 只回傳 `dept_count ≥ min_depts` 的學院。
-- tests: backend/tests/queries/test_mechanism.py
-- BEGIN SQL
SELECT
    college_name::text AS college_name,
    count(*) AS dept_count,
    array_agg(dept_code::text ORDER BY dept_code) AS dept_codes
FROM department
WHERE status = 'Active' OR %(include_deleted)s
GROUP BY college_name
HAVING count(*) >= %(min_depts)s
ORDER BY dept_count DESC, college_name
-- END SQL
