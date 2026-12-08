-- variant-of: X01
-- author: J28 實作者（wangLJ1015 的 agent）；藍圖 3.0.31 J28-2 對 H-01 的例外，供 MC-Chiang-777 審閱
-- 依 docs/report/performance.md 4.1 節的執行計畫改寫，回傳的欄位、結果與順序和原查詢相同。
-- 原寫法先為所有課程彙總評價（13.8 萬筆已公開評價和班次做 hash join、再依課程 HashAggregate，
-- 約佔 78 ms 中的 55 ms），之後才和成績 join；但要求 1 規定課程還要有 Published 成績，
-- 而有成績的課程只有約 1,200 門，大部分彙總出來的課程最後都被 join 丟掉。這裡改成：
--   1. 先算成績（只有約 2,700 份 Published 成績）：每個班次最新一份成績，再彙總到課程。
--   2. 評價只彙總「有成績的課程」的班次：從這些課程的班次出發，用班次去查 remark，
--      不必讀其他課程的評價。
--   3. 每門課先依班次小計評價數與甜度總和，再加總到課程；平均 = 總和 ÷ 評價數，和 AVG 相同。
-- 參與排名的課程仍是「評價數達門檻且有成績」的課程，所以百分位排名、gap 與排序都不變；
-- ranked_courses 之後和原寫法相同。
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
