-- id: X03
-- feature: 各系所評價覆蓋率與互動量
-- owner: wangLJ1015（T3，困難）
-- api: API-60
-- rules: BR-07、BR-31～BR-34、BR-52
-- params:
--   from_year smallint
--   to_year smallint
--   college_name text NULL
-- returns:
--   dept_code text
--   dept_name text
--   college_name text
--   course_count bigint
--   covered_course_count bigint
--   coverage_ratio numeric
--   remark_count bigint
--   internal_count bigint
--   external_count bigint
--   like_count bigint
--   comment_count bigint
--   bookmark_count bigint
--   interactions_per_remark numeric NULL
--   coverage_rank bigint
-- order: `coverage_rank`、`dept_code`；不分頁
-- performance: perf 中位數 < 3 s
-- requirements:
--   1. `course_count`：該系所開設、Active、`merged_into` 為空、且在 `from_year`～`to_year`（含兩端）至少有一個 Active 班次的課程數。為 0 的系所不回傳；`college_name` 有值時只看該學院。
--   2. `covered_course_count`：上述課程中，在該期間的班次上至少有一份已公開評價的課程數；`coverage_ratio` 為兩者相除，四捨五入到小數第四位。
--   3. `remark_count`（以及站內、站外拆分）：上述課程在該期間班次上的已公開評價數。`like_count`、`comment_count`（Visible）、`bookmark_count`：這些評價收到的互動數。
--   4. `interactions_per_remark` =（讚數＋留言數＋收藏數）÷ `remark_count`，評價數為 0 時為空值。
--   5. `coverage_rank`：依 `coverage_ratio` 由高到低排名，同值同名次，下一名跳號。
-- test points:
--   期間外的班次不計入；各計數不互相放大（同一份評價同時有讚、留言、收藏）；同值同名次；學院篩選。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_x03.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
WITH target_courses AS (
    -- 要求 1：Active、沒有併入他課，且期間內至少有一個 Active 班次的課程。
    SELECT c.course_code, c.dept_code
    FROM course AS c
    JOIN department AS d ON d.dept_code = c.dept_code
    WHERE c.status = 'Active'
      AND c.merged_into IS NULL
      AND d.status = 'Active'
      AND (%(college_name)s::text IS NULL OR d.college_name = %(college_name)s::text)
      AND EXISTS (
          SELECT 1
          FROM course_offering AS o
          WHERE o.course_code = c.course_code
            AND o.status = 'Active'
            AND o.academic_year BETWEEN %(from_year)s AND %(to_year)s
      )
),
period_remarks AS (
    -- 要求 3：期間內班次上的已公開評價。停開班次上的評價照常計入（通用要求 14）。
    SELECT
        tc.course_code,
        r.remark_id,
        r.like_count,
        ir.remark_id IS NOT NULL AS is_internal,
        er.remark_id IS NOT NULL AS is_external
    FROM target_courses AS tc
    JOIN course_offering AS o ON o.course_code = tc.course_code
    JOIN remark AS r ON r.offering_id = o.offering_id
    LEFT JOIN internal_review AS ir ON ir.remark_id = r.remark_id
    LEFT JOIN external_review AS er ON er.remark_id = r.remark_id
    WHERE o.academic_year BETWEEN %(from_year)s AND %(to_year)s
      AND r.status = 'Published'
),
comment_counts AS (
    -- 留言與收藏先各自彙總到「一份評價一列」，再連接，避免互相放大。
    SELECT cm.remark_id, COUNT(*) AS n
    FROM comment AS cm
    JOIN period_remarks AS pr ON pr.remark_id = cm.remark_id
    WHERE cm.status = 'Visible'
    GROUP BY cm.remark_id
),
bookmark_counts AS (
    SELECT b.remark_id, COUNT(*) AS n
    FROM bookmark AS b
    JOIN period_remarks AS pr ON pr.remark_id = b.remark_id
    GROUP BY b.remark_id
),
course_stats AS (
    -- 每門課一列；沒有評價的課程用外部連接保留，計數為 0。
    SELECT
        tc.dept_code,
        tc.course_code,
        COUNT(pr.remark_id) AS remark_count,
        COUNT(pr.remark_id) FILTER (WHERE pr.is_internal) AS internal_count,
        COUNT(pr.remark_id) FILTER (WHERE pr.is_external) AS external_count,
        COALESCE(SUM(pr.like_count), 0) AS like_count,
        COALESCE(SUM(cc.n), 0) AS comment_count,
        COALESCE(SUM(bc.n), 0) AS bookmark_count
    FROM target_courses AS tc
    LEFT JOIN period_remarks AS pr ON pr.course_code = tc.course_code
    LEFT JOIN comment_counts AS cc ON cc.remark_id = pr.remark_id
    LEFT JOIN bookmark_counts AS bc ON bc.remark_id = pr.remark_id
    GROUP BY tc.dept_code, tc.course_code
),
dept_stats AS (
    SELECT
        cs.dept_code,
        COUNT(*) AS course_count,
        COUNT(*) FILTER (WHERE cs.remark_count > 0) AS covered_course_count,
        SUM(cs.remark_count)::bigint AS remark_count,
        SUM(cs.internal_count)::bigint AS internal_count,
        SUM(cs.external_count)::bigint AS external_count,
        SUM(cs.like_count)::bigint AS like_count,
        SUM(cs.comment_count)::bigint AS comment_count,
        SUM(cs.bookmark_count)::bigint AS bookmark_count
    FROM course_stats AS cs
    GROUP BY cs.dept_code
),
ratios AS (
    SELECT
        ds.*,
        ROUND(ds.covered_course_count::numeric / ds.course_count, 4) AS coverage_ratio
    FROM dept_stats AS ds
)
SELECT
    d.dept_code::text AS dept_code,
    d.dept_name::text AS dept_name,
    d.college_name::text AS college_name,
    ra.course_count,
    ra.covered_course_count,
    ra.coverage_ratio,
    ra.remark_count,
    ra.internal_count,
    ra.external_count,
    ra.like_count,
    ra.comment_count,
    ra.bookmark_count,
    ROUND(
        (ra.like_count + ra.comment_count + ra.bookmark_count)::numeric
        / NULLIF(ra.remark_count, 0),
        2
    ) AS interactions_per_remark,
    -- 要求 5：同值同名次、下一名跳號，用 RANK（不跳號的是 DENSE_RANK）。
    RANK() OVER (ORDER BY ra.coverage_ratio DESC) AS coverage_rank
FROM ratios AS ra
JOIN department AS d ON d.dept_code = ra.dept_code
ORDER BY coverage_rank, d.dept_code
-- END SQL
