-- id: X01
-- feature: 評價甜度與實際高分比例的落差
-- owner: MC-Chiang-777（T3，困難）
-- api: API-60
-- rules: BR-14、BR-36、BR-39、BR-52
-- params:
--   min_remarks int
--   dept_code text NULL
--   direction text
--   limit int
-- returns:
--   course_code text
--   course_name text
--   dept_code text
--   remark_count bigint
--   avg_sweetness numeric
--   sweetness_rank_pct numeric
--   graded_offering_count bigint
--   high_grade_pct numeric
--   high_grade_rank_pct numeric
--   gap numeric
-- order: 見要求 5；套用 `limit`
-- performance: perf 中位數 < 2 s
-- requirements:
--   1. 對象是最終課程，`dept_code` 有值時只看該系所開設的課；該課已公開評價數至少 `min_remarks`，且至少一個班次有 Published 成績。沒有已公開評價的課程一律不列入（即使 `min_remarks` 為 0），因為沒有甜度可以比較。
--   2. 每個班次的高分比例 = 該班次最新一份 Published 成績（BR-39）的 A+、A、A- 比例相加，空白當 0。課程的 `high_grade_pct` 是這些班次高分比例的平均（每個班次同權），`graded_offering_count` 是班次數。
--   3. `sweetness_rank_pct`、`high_grade_rank_pct`：在符合要求 1 的所有課程中，`avg_sweetness`、`high_grade_pct` 由小到大的百分位排名：（名次 − 1）÷（課程數 − 1），同值同名次，只有一門課時為 0；四捨五入到小數第四位。排名用的 `avg_sweetness`、`high_grade_pct` 是四捨五入後的回傳值，所以回傳值相同的課程同名次。
--   4. `gap = sweetness_rank_pct − high_grade_rank_pct`。正值表示評價說甜、但實際高分比例相對低。
--   5. `direction`：`over` 只回傳 `gap > 0`，依 `gap` 由大到小；`under` 只回傳 `gap < 0`，依 `gap` 由小到大；`both` 全部回傳，依 `gap` 絕對值由大到小。最後都依 `course_code`。
-- test points:
--   同班次多份成績只用最新一份；沒有成績的班次不計入；百分位只在篩選後的課程中計算；一門課時的排名；三種方向。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_x01.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
WITH eligible_courses AS (
    SELECT course_code, course_name, dept_code
    FROM course
    WHERE status = 'Active'
        AND merged_into IS NULL
        AND (
            %(dept_code)s::text IS NULL
            OR dept_code = %(dept_code)s::text
        )
),
latest_grades AS (
    -- 每個班次最新一份 Published 成績（BR-39）。只看成績所屬的班次，不必先列出所有班次。
    SELECT DISTINCT ON (gr.offering_id)
        gr.offering_id,
        COALESCE(gr.pct_a_plus, 0)
            + COALESCE(gr.pct_a, 0)
            + COALESCE(gr.pct_a_minus, 0) AS offering_high_grade_pct
    FROM grade_report AS gr
    WHERE gr.status = 'Published'
    ORDER BY gr.offering_id, gr.submitted_at DESC, gr.report_id DESC
),
grade_stats AS (
    SELECT
        o.course_code,
        count(*) AS graded_offering_count,
        round(avg(lg.offering_high_grade_pct), 2) AS high_grade_pct
    FROM latest_grades AS lg
    JOIN course_offering AS o
        ON o.offering_id = lg.offering_id
    JOIN eligible_courses AS c
        ON c.course_code = o.course_code
    GROUP BY o.course_code
),
offering_remarks AS (
    -- 只取有成績的課程的班次（含沒有成績的班次：評價數與甜度看整門課），每個班次一列小計。
    SELECT
        o.course_code,
        count(*) AS remark_count,
        sum(r.sweetness_score) AS sweetness_sum
    FROM grade_stats AS g
    JOIN course_offering AS o
        ON o.course_code = g.course_code
    JOIN remark AS r
        ON r.offering_id = o.offering_id
    WHERE r.status = 'Published'
    GROUP BY o.course_code, o.offering_id
),
remark_stats AS (
    SELECT
        course_code,
        sum(remark_count)::bigint AS remark_count,
        round(sum(sweetness_sum)::numeric / sum(remark_count), 2) AS avg_sweetness
    FROM offering_remarks
    GROUP BY course_code
    HAVING sum(remark_count) >= %(min_remarks)s::int
),
ranked_courses AS (
    SELECT
        c.course_code::text AS course_code,
        c.course_name::text AS course_name,
        c.dept_code::text AS dept_code,
        r.remark_count,
        r.avg_sweetness,
        round(
            (percent_rank() OVER (ORDER BY r.avg_sweetness))::numeric, 4
        ) AS sweetness_rank_pct,
        g.graded_offering_count,
        g.high_grade_pct,
        round(
            (percent_rank() OVER (ORDER BY g.high_grade_pct))::numeric, 4
        ) AS high_grade_rank_pct
    FROM eligible_courses AS c
    JOIN remark_stats AS r ON r.course_code = c.course_code
    JOIN grade_stats AS g ON g.course_code = c.course_code
),
course_gaps AS (
    SELECT
        ranked_courses.*,
        sweetness_rank_pct - high_grade_rank_pct AS gap
    FROM ranked_courses
)
SELECT
    course_code,
    course_name,
    dept_code,
    remark_count,
    avg_sweetness,
    sweetness_rank_pct,
    graded_offering_count,
    high_grade_pct,
    high_grade_rank_pct,
    gap
FROM course_gaps
WHERE %(direction)s::text = 'both'
    OR (%(direction)s::text = 'over' AND gap > 0)
    OR (%(direction)s::text = 'under' AND gap < 0)
ORDER BY abs(gap) DESC, course_code
LIMIT %(limit)s::int;
-- END SQL
