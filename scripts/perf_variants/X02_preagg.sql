-- variant-of: X02
-- author: wangLJ1015
-- 先依班次彙總評價，再 join 授課教師與教師（aggregate before join）。
-- 原寫法把 13.8 萬筆已公開評價逐列 join 到 offering_instructor、instructor 之後才 GROUP BY；
-- 這裡先在 remark 上依 offering_id 算出每個班次的評價數與品質分數總和，
-- 進入 join 的列數從「評價數」降為「有評價的班次數」。
-- 指定教師時，在彙總之前就只取該教師的班次，避免為了一位教師彙總全部評價。
-- trend、chosen 與最後的 SELECT 和原寫法相同，只改 term_stats 這一步，方便對照。
-- BEGIN SQL
WITH offering_stats AS (
    -- 第一步：每個班次一列。合授不影響這一步，班次的評價只算一次。
    SELECT
        r.offering_id,
        COUNT(*) AS remark_count,
        SUM(r.quality_score) AS quality_sum
    FROM remark AS r
    WHERE r.status = 'Published'
      -- 用 = ANY(ARRAY(...)) 而不是 IN (...)：IN 包在 OR 裡時 planner 無法改成 semi-join，
      -- 只能逐列比對子查詢的結果，仍要掃過所有已公開評價；ARRAY(...) 先算出班次清單，
      -- offering_id = ANY(清單) 可以直接當索引條件，只讀這幾個班次的評價。
      AND (%(instructor_id)s::bigint IS NULL
           OR r.offering_id = ANY (ARRAY(
               SELECT oi.offering_id
               FROM offering_instructor AS oi
               WHERE oi.instructor_id = %(instructor_id)s::bigint
           )))
    GROUP BY r.offering_id
),
term_stats AS (
    -- 第二步：把班次的小計加總到教師與學期。合授的班次在 offering_instructor 有多列，
    -- 所以兩位教師都會拿到這個班次的小計；同一位教師對同一班次只有一列，不會重複。
    SELECT
        oi.instructor_id,
        o.academic_year,
        o.term,
        SUM(os.remark_count)::bigint AS remark_count,
        SUM(os.quality_sum)::bigint AS quality_sum
    FROM offering_stats AS os
    JOIN course_offering AS o ON o.offering_id = os.offering_id
    JOIN offering_instructor AS oi ON oi.offering_id = o.offering_id
    JOIN instructor AS i ON i.instructor_id = oi.instructor_id
    WHERE i.status = 'Active'
      AND (%(instructor_id)s::bigint IS NULL OR oi.instructor_id = %(instructor_id)s::bigint)
      AND (%(dept_code)s::text IS NULL OR i.dept_code = %(dept_code)s::text)
    GROUP BY oi.instructor_id, o.academic_year, o.term
    -- 門檻在 window function 之前篩掉，「前一學期」才會是保留下來的學期。
    HAVING SUM(os.remark_count) >= %(min_remarks)s
),
kept AS (
    SELECT
        ts.*,
        ROUND(ts.quality_sum::numeric / ts.remark_count, 2) AS avg_quality
    FROM term_stats AS ts
),
trend AS (
    -- 同一位教師的保留學期依學年度、學期排序（暑期 3 排在 2 之後）。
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
