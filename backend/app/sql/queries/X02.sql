-- id: X02
-- feature: 教師跨學期品質趨勢（window function）
-- owner: wangLJ1015（T3，困難）
-- api: API-60
-- rules: BR-10、BR-12、BR-14
-- params:
--   instructor_id bigint NULL
--   dept_code text NULL
--   min_remarks int
--   limit int
-- returns:
--   instructor_id bigint
--   instructor_name text
--   academic_year smallint
--   term smallint
--   remark_count bigint
--   avg_quality numeric
--   prev_avg_quality numeric NULL
--   delta numeric NULL
--   moving_avg_3 numeric
--   cumulative_avg numeric
-- order: 教師依要求 5 的順序，同一教師內依 `academic_year`、`term` 由舊到新
-- performance: perf 中位數 < 2 s；P11 以前後對照量測
-- requirements:
--   1. 每列是一位教師在一個學期的統計：該學期由他授課（合授也算）的班次上的已公開評價數與品質分數平均。`dept_code` 指教師的主要所屬系所。
--   2. 只保留 `remark_count ≥ min_remarks` 的學期；以下的「前一學期」都指同一位教師保留下來的前一個學期（依學年度、再依學期排序）。
--   3. `prev_avg_quality`：前一學期的 `avg_quality`，沒有時為空值；`delta = avg_quality − prev_avg_quality`。
--   4. `moving_avg_3`：本學期與前兩個學期（不足時有幾個算幾個）`avg_quality` 的平均，各學期同權。`cumulative_avg`：從第一個保留學期到本學期所有評價的品質平均（依評價數加權）。
--   5. `instructor_id` 有值時只回傳該教師；否則依保留學期的評價總數由多到少、再依 `instructor_id` 選出前 `limit` 位教師，回傳他們的所有保留學期。
-- test points:
--   合授時兩位教師都計入；學期 3（暑期）排在同學年的 2 之後；低於門檻的學期不參與前後比較；移動平均在前兩學期的處理；`limit` 作用在教師而不是列。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_x02.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
WITH term_stats AS (
    -- 第一步：每位教師每個學期一列。合授的班次在 offering_instructor 有多列，
    -- 所以兩位教師都會算到同一份評價；同一位教師對同一班次只有一列，不會重複。
    SELECT
        oi.instructor_id,
        o.academic_year,
        o.term,
        COUNT(*) AS remark_count,
        SUM(r.quality_score) AS quality_sum
    FROM remark AS r
    JOIN course_offering AS o ON o.offering_id = r.offering_id
    JOIN offering_instructor AS oi ON oi.offering_id = o.offering_id
    JOIN instructor AS i ON i.instructor_id = oi.instructor_id
    WHERE r.status = 'Published'
      AND i.status = 'Active'
      AND (%(instructor_id)s::bigint IS NULL OR oi.instructor_id = %(instructor_id)s::bigint)
      AND (%(dept_code)s::text IS NULL OR i.dept_code = %(dept_code)s::text)
    GROUP BY oi.instructor_id, o.academic_year, o.term
    -- 第二步：門檻在 window function 之前篩掉，「前一學期」才會是保留下來的學期。
    HAVING COUNT(*) >= %(min_remarks)s
),
kept AS (
    SELECT
        ts.*,
        ROUND(ts.quality_sum::numeric / ts.remark_count, 2) AS avg_quality
    FROM term_stats AS ts
),
trend AS (
    -- 第三步：同一位教師的保留學期依學年度、學期排序（暑期 3 排在 2 之後）。
    SELECT
        k.*,
        LAG(k.avg_quality) OVER w AS prev_avg_quality,
        AVG(k.avg_quality) OVER (w ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS moving_avg,
        -- 累積平均依評價數加權：累加分數總和與評價數，而不是把各學期平均再平均。
        SUM(k.quality_sum) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cum_sum,
        SUM(k.remark_count) OVER (w ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cum_count
    FROM kept AS k
    WINDOW w AS (PARTITION BY k.instructor_id ORDER BY k.academic_year, k.term)
),
chosen AS (
    -- limit 作用在教師：依保留學期的評價總數由多到少、再依 instructor_id 排名。
    SELECT
        k.instructor_id,
        ROW_NUMBER() OVER (ORDER BY SUM(k.remark_count) DESC, k.instructor_id) AS instructor_rank
    FROM kept AS k
    GROUP BY k.instructor_id
)
SELECT
    t.instructor_id,
    i.instructor_name::text AS instructor_name,
    t.academic_year,
    t.term,
    t.remark_count,
    t.avg_quality,
    t.prev_avg_quality,
    t.avg_quality - t.prev_avg_quality AS delta,
    ROUND(t.moving_avg, 2) AS moving_avg_3,
    ROUND(t.cum_sum / t.cum_count, 2) AS cumulative_avg
FROM trend AS t
JOIN chosen AS c ON c.instructor_id = t.instructor_id
JOIN instructor AS i ON i.instructor_id = t.instructor_id
WHERE %(instructor_id)s::bigint IS NOT NULL
   OR c.instructor_rank <= %(limit)s
ORDER BY c.instructor_rank, t.academic_year, t.term
-- END SQL
