-- id: B03
-- feature: 待審成績與現有資料比對
-- owner: wangLJ1015（T2，中等）
-- api: API-43
-- rules: BR-37、BR-38、BR-39、BR-47
-- params:
--   status text
--   course_code text NULL
--   viewer_user_id bigint
--   limit int
--   offset int
-- returns:
--   report_id bigint
--   status text
--   offering_id bigint
--   course_code text
--   course_name text
--   academic_year smallint
--   term smallint
--   serial_no text
--   class_code text NULL
--   offering_course_name text
--   instructor_ids bigint[]
--   instructor_names text[]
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
--   submitter_username text
--   is_system_submitter boolean
--   submitted_at timestamptz
--   is_own boolean
--   current_report_id bigint NULL
--   current_class_size int NULL
--   current_pct_a_plus numeric NULL
--   current_pct_a numeric NULL
--   current_pct_a_minus numeric NULL
--   current_pct_b_plus numeric NULL
--   current_pct_b numeric NULL
--   current_pct_b_minus numeric NULL
--   current_pct_c_plus numeric NULL
--   current_pct_c numeric NULL
--   current_pct_c_minus numeric NULL
--   current_pct_f numeric NULL
--   max_abs_diff numeric NULL
--   published_count bigint
-- order: `submitted_at` 由舊到新、`report_id`；`limit`、`offset`
-- performance: MVP p95 < 200 ms
-- requirements:
--   1. 回傳指定狀態的成績資料（預設 Pending，也可查 Published 以便下架）。
--   2. `current_*`：同一班次中，排除這份本身之後，依 BR-39 定義的最新一份 Published 成績；沒有時全部為空值。
--   3. `max_abs_diff`：十個等第中，這份與 `current` 比例差距絕對值的最大值，空白比例當作 0；沒有 `current` 時為空值。
--   4. `published_count`：同一班次中，排除這份本身之後的 Published 成績數。
--   5. `is_system_submitter`：投稿者是 `system`（BR-47）。`is_own`：投稿者是 `viewer_user_id`。Admin 自己投稿時直接公開，但投稿後才被設為 Admin 的使用者，其投稿可能仍在 Pending；前端據 `is_own` 停用核准與退回（R-13）。
-- test points:
--   沒有現有成績；有多份 Published 時取最新一份；空白比例當 0；查 Published 時排除自己。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_b03.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
SELECT
    g.report_id,
    g.status,
    o.offering_id,
    c.course_code,
    c.course_name,
    o.academic_year,
    o.term,
    o.serial_no,
    o.class_code,
    ct.course_name AS offering_course_name,
    ARRAY(
        SELECT oi.instructor_id
        FROM offering_instructor AS oi
        WHERE oi.offering_id = o.offering_id
        ORDER BY oi.instructor_id
    ) AS instructor_ids,
    ARRAY(
        SELECT i.instructor_name::text
        FROM offering_instructor AS oi
        JOIN instructor AS i ON i.instructor_id = oi.instructor_id
        WHERE oi.offering_id = o.offering_id
        ORDER BY oi.instructor_id
    ) AS instructor_names,
    g.class_size,
    g.pct_a_plus,
    g.pct_a,
    g.pct_a_minus,
    g.pct_b_plus,
    g.pct_b,
    g.pct_b_minus,
    g.pct_c_plus,
    g.pct_c,
    g.pct_c_minus,
    g.pct_f,
    u.username AS submitter_username,
    (u.username = 'system') AS is_system_submitter,
    g.submitted_at,
    (g.submitter_id = %(viewer_user_id)s) AS is_own,
    cur.report_id AS current_report_id,
    cur.class_size AS current_class_size,
    cur.pct_a_plus AS current_pct_a_plus,
    cur.pct_a AS current_pct_a,
    cur.pct_a_minus AS current_pct_a_minus,
    cur.pct_b_plus AS current_pct_b_plus,
    cur.pct_b AS current_pct_b,
    cur.pct_b_minus AS current_pct_b_minus,
    cur.pct_c_plus AS current_pct_c_plus,
    cur.pct_c AS current_pct_c,
    cur.pct_c_minus AS current_pct_c_minus,
    cur.pct_f AS current_pct_f,
    CASE
        WHEN cur.report_id IS NOT NULL THEN GREATEST(
            ABS(COALESCE(g.pct_a_plus, 0) - COALESCE(cur.pct_a_plus, 0)),
            ABS(COALESCE(g.pct_a, 0) - COALESCE(cur.pct_a, 0)),
            ABS(COALESCE(g.pct_a_minus, 0) - COALESCE(cur.pct_a_minus, 0)),
            ABS(COALESCE(g.pct_b_plus, 0) - COALESCE(cur.pct_b_plus, 0)),
            ABS(COALESCE(g.pct_b, 0) - COALESCE(cur.pct_b, 0)),
            ABS(COALESCE(g.pct_b_minus, 0) - COALESCE(cur.pct_b_minus, 0)),
            ABS(COALESCE(g.pct_c_plus, 0) - COALESCE(cur.pct_c_plus, 0)),
            ABS(COALESCE(g.pct_c, 0) - COALESCE(cur.pct_c, 0)),
            ABS(COALESCE(g.pct_c_minus, 0) - COALESCE(cur.pct_c_minus, 0)),
            ABS(COALESCE(g.pct_f, 0) - COALESCE(cur.pct_f, 0))
        )
    END AS max_abs_diff,
    (
        SELECT COUNT(*)
        FROM grade_report AS p
        WHERE p.offering_id = g.offering_id
          AND p.status = 'Published'
          AND p.report_id <> g.report_id
    ) AS published_count
FROM grade_report AS g
JOIN course_offering AS o ON o.offering_id = g.offering_id
JOIN course AS c ON c.course_code = o.course_code
JOIN course_term AS ct
    ON ct.course_code = o.course_code
    AND ct.academic_year = o.academic_year
    AND ct.term = o.term
JOIN app_user AS u ON u.user_id = g.submitter_id
LEFT JOIN LATERAL (
    SELECT
        p.report_id, p.class_size,
        p.pct_a_plus, p.pct_a, p.pct_a_minus,
        p.pct_b_plus, p.pct_b, p.pct_b_minus,
        p.pct_c_plus, p.pct_c, p.pct_c_minus,
        p.pct_f
    FROM grade_report AS p
    WHERE p.offering_id = g.offering_id
      AND p.status = 'Published'
      AND p.report_id <> g.report_id
    ORDER BY p.submitted_at DESC, p.report_id DESC
    LIMIT 1
) AS cur ON true
WHERE g.status = %(status)s
  AND (%(course_code)s::text IS NULL OR o.course_code = %(course_code)s::text)
ORDER BY g.submitted_at, g.report_id
LIMIT %(limit)s OFFSET %(offset)s
-- END SQL
