-- id: B05
-- feature: 課程整併影響範圍預覽
-- owner: wangLJ1015（T2，中等）
-- api: API-47
-- rules: BR-43、BR-45
-- params:
--   from_course_code text
--   into_course_code text
-- returns:
--   offering_id bigint
--   academic_year smallint
--   term smallint
--   serial_no text
--   class_code text NULL
--   offering_course_name text
--   instructor_ids bigint[]
--   instructor_names text[]
--   internal_count bigint
--   external_count bigint
--   published_remark_count bigint
--   grade_report_count bigint
--   comment_count bigint
--   like_count bigint
-- order: `academic_year` 由新到舊、`term` 由大到小、`serial_no`；不分頁
-- performance: MVP p95 < 200 ms
-- requirements:
--   1. 每列是來源課程目前的一個班次。`into_course_code` 只用來確認目標存在：目標不存在時回傳 0 列。來源或目標課程是否存在由 API 另以 U02 判斷（來源存在但沒有班次時本查詢也回傳 0 列）。
--   2. `internal_count`、`external_count`：該班次所有狀態的評價數，與整併時寫入的 `Move` 紀錄數一致（W-23）。`published_remark_count`：其中 Published 的數量。
--   3. `grade_report_count`：所有狀態的成績資料數。`comment_count`：這些評價的 Visible 留言數。`like_count`：這些評價的讚數加總（通用要求 12）。
-- test points:
--   各計數不互相放大；加總與實際整併後的 `Move` 紀錄數相同；來源沒有班次時回傳 0 列。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_b05.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
WITH remark_stats AS (
    SELECT
        r.offering_id,
        COUNT(ir.remark_id) AS internal_count,
        COUNT(er.remark_id) AS external_count,
        COUNT(*) FILTER (WHERE r.status = 'Published') AS published_remark_count,
        SUM(r.like_count)::bigint AS like_count
    FROM remark AS r
    LEFT JOIN internal_review AS ir ON ir.remark_id = r.remark_id
    LEFT JOIN external_review AS er ON er.remark_id = r.remark_id
    GROUP BY r.offering_id
),
comment_stats AS (
    SELECT r.offering_id, COUNT(*) AS comment_count
    FROM comment AS cm
    JOIN remark AS r ON r.remark_id = cm.remark_id
    WHERE cm.status = 'Visible'
    GROUP BY r.offering_id
),
grade_stats AS (
    SELECT g.offering_id, COUNT(*) AS grade_report_count
    FROM grade_report AS g
    GROUP BY g.offering_id
)
SELECT
    o.offering_id,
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
    COALESCE(rs.internal_count, 0) AS internal_count,
    COALESCE(rs.external_count, 0) AS external_count,
    COALESCE(rs.published_remark_count, 0) AS published_remark_count,
    COALESCE(gs.grade_report_count, 0) AS grade_report_count,
    COALESCE(cs.comment_count, 0) AS comment_count,
    COALESCE(rs.like_count, 0) AS like_count
FROM course_offering AS o
JOIN course_term AS ct
    ON ct.course_code = o.course_code
    AND ct.academic_year = o.academic_year
    AND ct.term = o.term
LEFT JOIN remark_stats AS rs ON rs.offering_id = o.offering_id
LEFT JOIN comment_stats AS cs ON cs.offering_id = o.offering_id
LEFT JOIN grade_stats AS gs ON gs.offering_id = o.offering_id
WHERE o.course_code = %(from_course_code)s
  AND EXISTS (
      SELECT 1
      FROM course AS t
      WHERE t.course_code = %(into_course_code)s
  )
ORDER BY o.academic_year DESC, o.term DESC, o.serial_no
-- END SQL
