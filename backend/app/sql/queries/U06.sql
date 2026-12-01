-- id: U06
-- feature: 各班次成績分布
-- owner: MC-Chiang-777（T2，中等）
-- api: API-14
-- rules: BR-35～BR-39
-- params:
--   course_code text
--   offering_id bigint NULL
-- returns:
--   offering_id bigint
--   academic_year smallint
--   term smallint
--   serial_no text
--   class_code text NULL
--   offering_course_name text
--   instructor_ids bigint[]
--   instructor_names text[]
--   report_id bigint
--   class_size int NULL
--   pct_a_plus numeric NULL
--   pct_a numeric NULL
--   pct_a_minus numeric NULL
--   pct_b_plus numeric NULL
--   pct_b numeric NULL
--   pct_b_minus numeric NULL
--   pct_c_plus numeric NULL
--   pct_c numeric NULL
--   pct_c_minus numeric NULL
--   pct_f numeric NULL
--   submitted_at timestamptz
--   is_latest boolean
-- order: 班次依 `academic_year` 由新到舊、`term` 由大到小、`offering_id`；同一班次內 `is_latest` 為真者在前，其餘依 `submitted_at`、`report_id` 由新到舊；不分頁
-- performance: MVP p95 < 100 ms
-- requirements:
--   1. 每列是一份 Published 的成績資料；沒有 Published 成績的班次不回傳。
--   2. `is_latest`：該班次 Published 成績中 `submitted_at` 最晚者，相同時取 `report_id` 較大者，每個班次恰好一列為真（BR-39）。
--   3. 不合併、不加總多份成績（BR-39）。
-- test points:
--   同班次多份時只有一份 `is_latest`；Pending 與 Rejected 不出現；`submitted_at` 相同時的判定。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_u06.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
SELECT
    offering.offering_id,
    offering.academic_year,
    offering.term,
    offering.serial_no::text AS serial_no,
    offering.class_code::text AS class_code,
    ct.course_name::text AS offering_course_name,
    COALESCE(teachers.instructor_ids, ARRAY[]::bigint[]) AS instructor_ids,
    COALESCE(teachers.instructor_names, ARRAY[]::text[]) AS instructor_names,
    gr.report_id,
    gr.class_size::int AS class_size,
    gr.pct_a_plus,
    gr.pct_a,
    gr.pct_a_minus,
    gr.pct_b_plus,
    gr.pct_b,
    gr.pct_b_minus,
    gr.pct_c_plus,
    gr.pct_c,
    gr.pct_c_minus,
    gr.pct_f,
    gr.submitted_at,
    ROW_NUMBER() OVER (
        PARTITION BY offering.offering_id
        ORDER BY gr.submitted_at DESC, gr.report_id DESC
    ) = 1 AS is_latest
FROM course_offering AS offering
JOIN course AS c
    ON c.course_code = offering.course_code
JOIN course_term AS ct
    ON ct.course_code = offering.course_code
    AND ct.academic_year = offering.academic_year
    AND ct.term = offering.term
JOIN grade_report AS gr
    ON gr.offering_id = offering.offering_id
    AND gr.status = 'Published'
CROSS JOIN LATERAL (
    SELECT
        array_agg(i.instructor_id ORDER BY i.instructor_id) AS instructor_ids,
        array_agg(i.instructor_name::text ORDER BY i.instructor_id)
            AS instructor_names
    FROM offering_instructor AS assignment
    JOIN instructor AS i
        ON i.instructor_id = assignment.instructor_id
    WHERE assignment.offering_id = offering.offering_id
) AS teachers
WHERE c.course_code = %(course_code)s::text
    AND c.status = 'Active'
    AND (
        %(offering_id)s::bigint IS NULL
        OR offering.offering_id = %(offering_id)s::bigint
    )
ORDER BY
    offering.academic_year DESC,
    offering.term DESC,
    offering.offering_id,
    is_latest DESC,
    gr.submitted_at DESC,
    gr.report_id DESC;
-- END SQL
