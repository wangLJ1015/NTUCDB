-- variant-of: U01
-- author: J28 實作者（wangLJ1015 的 agent）；藍圖 3.0.31 J28-1 對 H-01 的例外，供 SuperYoruko 審閱
-- 依 docs/report/performance.md 4.2 節的執行計畫改寫，回傳的欄位、結果與順序和原查詢相同。
-- 改了以下四處，搜尋、併入鏈、其他篩選條件與排序都和原寫法一樣：
--   1. 分數：原寫法的 published CTE 被引用兩次而 materialize（溢寫到磁碟），並為了 internal_count
--      對 16 萬列的 internal_review 做 hash join。這裡先在 remark 上依班次彙總分數總和與評價數，
--      再加總到課程；平均 = 總和 ÷ 評價數，和 AVG 相同。REMARK 是互斥且完全的特化，由 constraint
--      trigger 保證每份評價恰好屬於一個子類別（data_dictionary.md REMARK 的 trigger，G-01），
--      所以 internal_count = 評價數 − external_count，只需要 join 448 列的 external_review。
--   2. top_tags 只為這一頁的課程計算：原寫法先為全部 8,306 門課數完所有標籤（25 萬列標籤的
--      join、排序與彙總，加上 window function），才排序取前 21 門。這裡把 top_tags 寫成輸出欄位
--      中的子查詢；查詢有 LIMIT 時，PostgreSQL 會把這種成本高、又不是排序鍵的輸出欄位延到
--      排序與 LIMIT 之後才計算，所以只為這一頁的課程（offset + limit 門）各算一次。
--      取前 5 個的規則（次數多到少、再依標籤）和原寫法的 ROW_NUMBER() <= 5 相同。
--   3. 標籤篩選：原寫法對 materialize 的 tag_counts 做相關子查詢，每門課、每個標籤重掃一次
--      暫存結果（U01-tags 的 loops=13108，從暫存檔讀回約 26 GiB）。這裡只讀指定的那幾個標籤
--      （tag = ANY(tags)），每門課收成一個陣列 tag_hits，篩選改成陣列包含 tag_hits @> tags。
--      沒有給 tags 時這一步不讀任何資料。
--   4. 標籤與分數門檻移到 results 之外：results 設為 MATERIALIZED，先把每門課的分數等 join 好，
--      再在外層篩選。這兩種條件都作用在彙總後的值上，統計資訊沒有它們的分布，planner 只能用
--      預設的選擇率估計；推進 join 時可能把符合的課程估得很少而改用 nested loop，為每門課重做
--      內層的彙總。放在外層，join 的方式就和不給條件時相同（docs/report/perf/j28/plans/ 中
--      U01-tags 與 U01-all 的計畫）。
-- BEGIN SQL

WITH RECURSIVE
-- 1. 追蹤所有併入最終課程的舊課程（同原寫法）
merged_tree AS (
    SELECT
        c.course_code AS final_code,
        c.course_code AS descendant_code,
        c.course_name AS descendant_name,
        0 AS depth
    FROM course c
    WHERE c.status = 'Active'
      AND c.merged_into IS NULL

    UNION ALL

    SELECT
        mt.final_code,
        old.course_code,
        old.course_name,
        mt.depth + 1
    FROM merged_tree mt
    JOIN course old
      ON old.merged_into = mt.descendant_code
),

-- 2. 舊課名與當期課名的搜尋結果（同原寫法）
matched_names AS (
    SELECT
        mt.final_code AS course_code,
        mt.descendant_name::text AS matched_name
    FROM merged_tree mt
    WHERE mt.depth > 0
      AND STRPOS(
          LOWER(mt.descendant_name),
          LOWER(%(q)s::text)
      ) > 0

    UNION ALL

    SELECT
        o.course_code,
        ct.course_name::text
    FROM course_offering o
    JOIN course_term ct
      ON ct.course_code = o.course_code
     AND ct.academic_year = o.academic_year
     AND ct.term = o.term
    WHERE STRPOS(
        LOWER(ct.course_name),
        LOWER(%(q)s::text)
    ) > 0
),

name_matches AS (
    SELECT
        course_code,
        MIN(matched_name) AS matched_name
    FROM matched_names
    GROUP BY course_code
),

-- 3. 每個班次的已公開評價小計：評價數、站外評價數、各項分數總和
offering_stats AS (
    SELECT
        r.offering_id,
        COUNT(*) AS remark_count,
        COUNT(er.remark_id) AS external_count,
        SUM(r.quality_score) AS quality_sum,
        SUM(r.coolness_score) AS coolness_sum,
        SUM(r.sweetness_score) AS sweetness_sum,
        SUM(r.substance_score) AS substance_sum
    FROM remark r
    LEFT JOIN external_review er
      ON er.remark_id = r.remark_id
    WHERE r.status = 'Published'
    GROUP BY r.offering_id
),

-- 4. 每門課程的分數和評價數量：把班次小計加總到課程，平均 = 總和 ÷ 評價數
score_stats AS (
    SELECT
        o.course_code,
        ROUND(SUM(os.quality_sum)::numeric / SUM(os.remark_count), 2)
            AS avg_quality,
        ROUND(SUM(os.coolness_sum)::numeric / SUM(os.remark_count), 2)
            AS avg_coolness,
        ROUND(SUM(os.sweetness_sum)::numeric / SUM(os.remark_count), 2)
            AS avg_sweetness,
        ROUND(SUM(os.substance_sum)::numeric / SUM(os.remark_count), 2)
            AS avg_substance,
        -- 每份評價的平均分數是四項相加 ÷ 4，所以課程的 avg_score = 四項總和 ÷ (4 × 評價數)
        ROUND(
            (
                SUM(os.quality_sum) + SUM(os.coolness_sum)
                + SUM(os.sweetness_sum) + SUM(os.substance_sum)
            )::numeric / (4 * SUM(os.remark_count)),
            2
        ) AS avg_score,
        -- 互斥且完全的特化：不是站外就是站內
        (SUM(os.remark_count) - SUM(os.external_count))::bigint
            AS internal_count,
        SUM(os.external_count)::bigint AS external_count,
        SUM(os.remark_count)::bigint AS remark_count
    FROM offering_stats os
    JOIN course_offering o
      ON o.offering_id = os.offering_id
    GROUP BY o.course_code
),

-- 5. 標籤篩選：每門課在已公開評價上出現過的「指定標籤」。只讀 tags 中的標籤；
--    tags 為空值時 IS NOT NULL 這個條件在規劃時就是假，planner 不讀任何資料
--    （計畫中是 One-Time Filter: false）。
tag_hits AS (
    SELECT
        o.course_code,
        ARRAY_AGG(DISTINCT rt.tag::text) AS tag_hits
    FROM remark_tag rt
    JOIN remark r
      ON r.remark_id = rt.remark_id
    JOIN course_offering o
      ON o.offering_id = r.offering_id
    WHERE r.status = 'Published'
      AND %(tags)s::text[] IS NOT NULL
      AND rt.tag = ANY(%(tags)s::text[])
    GROUP BY o.course_code
),

-- 6. top_tags 不在這裡計算，見最後的 SELECT（檔頭第 2 點）

-- 7. 最後一次有效開課（同原寫法）
last_offered AS (
    SELECT DISTINCT ON (course_code)
        course_code,
        academic_year,
        term
    FROM course_offering
    WHERE status = 'Active'
    ORDER BY
        course_code,
        academic_year DESC,
        term DESC
),

-- 8. 組合搜尋結果。MATERIALIZED：標籤與分數門檻在外層篩選，不推進這裡的 join（檔頭第 4 點）
results AS MATERIALIZED (
    SELECT
        c.course_code::text AS course_code,
        c.course_identifier::text AS course_identifier,
        c.course_name::text AS course_name,
        c.credits,
        c.dept_code::text AS dept_code,
        d.dept_name::text AS dept_name,

        s.avg_quality,
        s.avg_coolness,
        s.avg_sweetness,
        s.avg_substance,
        s.avg_score,

        COALESCE(s.internal_count, 0)::bigint
            AS internal_count,
        COALESCE(s.external_count, 0)::bigint
            AS external_count,

        CASE
            WHEN %(q)s::text IS NULL
              OR direct_hit.is_match
            THEN NULL::text
            ELSE nm.matched_name
        END AS matched_old_name,

        lo.academic_year AS last_offered_year,
        lo.term AS last_offered_term,

        COALESCE(s.remark_count, 0)::bigint
            AS remark_count,

        -- 該課出現過的指定標籤，給外層的標籤篩選用；一個都沒有時視為空陣列
        COALESCE(
            th.tag_hits,
            ARRAY[]::text[]
        ) AS tag_hits

    FROM course c
    JOIN department d
      ON d.dept_code = c.dept_code

    LEFT JOIN score_stats s
      ON s.course_code = c.course_code
    LEFT JOIN tag_hits th
      ON th.course_code = c.course_code
    LEFT JOIN name_matches nm
      ON nm.course_code = c.course_code
    LEFT JOIN last_offered lo
      ON lo.course_code = c.course_code

    CROSS JOIN LATERAL (
        SELECT (
            STRPOS(LOWER(c.course_code),
                   LOWER(%(q)s::text)) > 0
            OR STRPOS(LOWER(c.course_identifier),
                      LOWER(%(q)s::text)) > 0
            OR STRPOS(LOWER(c.course_name),
                      LOWER(%(q)s::text)) > 0
        ) AS is_match
    ) direct_hit

    WHERE c.status = 'Active'
      AND c.merged_into IS NULL

      -- 關鍵字
      AND (
          %(q)s::text IS NULL
          OR direct_hit.is_match
          OR nm.matched_name IS NOT NULL
      )

      -- 系所
      AND (
          %(dept_code)s::text IS NULL
          OR c.dept_code = %(dept_code)s::text
      )

      -- 教師：至少一個 Active 班次
      AND (
          %(instructor_id)s::bigint IS NULL
          OR EXISTS (
              SELECT 1
              FROM course_offering o
              JOIN offering_instructor oi
                ON oi.offering_id = o.offering_id
              JOIN instructor i
                ON i.instructor_id = oi.instructor_id
              WHERE o.course_code = c.course_code
                AND o.status = 'Active'
                AND i.status = 'Active'
                AND i.instructor_id =
                    %(instructor_id)s::bigint
          )
      )

      -- 學年度及學期
      AND (
          (
              %(academic_year)s::smallint IS NULL
              AND %(term)s::smallint IS NULL
          )
          OR EXISTS (
              SELECT 1
              FROM course_offering o
              WHERE o.course_code = c.course_code
                AND o.status = 'Active'
                AND (
                    %(academic_year)s::smallint IS NULL
                    OR o.academic_year =
                       %(academic_year)s::smallint
                )
                AND (
                    %(term)s::smallint IS NULL
                    OR o.term = %(term)s::smallint
                )
          )
      )
)

-- 9. 標籤與分數門檻（條件同原寫法）；輸出欄位、動態排序及分頁（同原寫法），top_tags 在這裡計算
SELECT
    course_code,
    course_identifier,
    course_name,
    credits,
    dept_code,
    dept_name,
    avg_quality,
    avg_coolness,
    avg_sweetness,
    avg_substance,
    avg_score,
    internal_count,
    external_count,
    -- 該課已公開評價中出現次數最多的 5 個標籤。只在排序與 LIMIT 之後為這一頁的課程計算。
    COALESCE(
        (
            SELECT ARRAY_AGG(tc.tag ORDER BY tc.tag_count DESC, tc.tag ASC)
            FROM (
                SELECT
                    rt.tag::text AS tag,
                    COUNT(*) AS tag_count
                FROM course_offering o
                JOIN remark r
                  ON r.offering_id = o.offering_id
                JOIN remark_tag rt
                  ON rt.remark_id = r.remark_id
                WHERE o.course_code = results.course_code
                  AND r.status = 'Published'
                GROUP BY rt.tag
                ORDER BY COUNT(*) DESC, rt.tag::text ASC
                LIMIT 5
            ) AS tc
        ),
        ARRAY[]::text[]
    ) AS top_tags,
    matched_old_name,
    last_offered_year,
    last_offered_term
FROM results
WHERE
    -- 所有指定標籤都必須存在：該課出現過的指定標籤包含 tags 的每個標籤。
    -- 空的 tags 陣列被任何陣列包含，和原寫法的 NOT EXISTS 一樣全部通過；
    -- tags 中的空值不等於任何標籤，和原寫法一樣不回傳任何課程。
    (
        %(tags)s::text[] IS NULL
        OR tag_hits @> %(tags)s::text[]
    )

    -- 分數門檻
    AND (
        %(min_quality)s::numeric IS NULL
        OR avg_quality >= %(min_quality)s::numeric
    )
    AND (
        %(min_coolness)s::numeric IS NULL
        OR avg_coolness >= %(min_coolness)s::numeric
    )
    AND (
        %(min_sweetness)s::numeric IS NULL
        OR avg_sweetness >= %(min_sweetness)s::numeric
    )
    AND (
        %(min_substance)s::numeric IS NULL
        OR avg_substance >= %(min_substance)s::numeric
    )
    AND (
        %(min_avg)s::numeric IS NULL
        OR avg_score >= %(min_avg)s::numeric
    )
ORDER BY
    CASE WHEN %(sort)s::text = 'course_code'
          AND NOT %(order_desc)s::boolean
         THEN course_code END ASC NULLS LAST,
    CASE WHEN %(sort)s::text = 'course_code'
          AND %(order_desc)s::boolean
         THEN course_code END DESC NULLS LAST,

    CASE WHEN %(sort)s::text = 'avg_score'
          AND NOT %(order_desc)s::boolean
         THEN avg_score END ASC NULLS LAST,
    CASE WHEN %(sort)s::text = 'avg_score'
          AND %(order_desc)s::boolean
         THEN avg_score END DESC NULLS LAST,

    CASE WHEN %(sort)s::text = 'quality'
          AND NOT %(order_desc)s::boolean
         THEN avg_quality END ASC NULLS LAST,
    CASE WHEN %(sort)s::text = 'quality'
          AND %(order_desc)s::boolean
         THEN avg_quality END DESC NULLS LAST,

    CASE WHEN %(sort)s::text = 'coolness'
          AND NOT %(order_desc)s::boolean
         THEN avg_coolness END ASC NULLS LAST,
    CASE WHEN %(sort)s::text = 'coolness'
          AND %(order_desc)s::boolean
         THEN avg_coolness END DESC NULLS LAST,

    CASE WHEN %(sort)s::text = 'sweetness'
          AND NOT %(order_desc)s::boolean
         THEN avg_sweetness END ASC NULLS LAST,
    CASE WHEN %(sort)s::text = 'sweetness'
          AND %(order_desc)s::boolean
         THEN avg_sweetness END DESC NULLS LAST,

    CASE WHEN %(sort)s::text = 'substance'
          AND NOT %(order_desc)s::boolean
         THEN avg_substance END ASC NULLS LAST,
    CASE WHEN %(sort)s::text = 'substance'
          AND %(order_desc)s::boolean
         THEN avg_substance END DESC NULLS LAST,

    CASE WHEN %(sort)s::text = 'remark_count'
          AND NOT %(order_desc)s::boolean
         THEN remark_count END ASC NULLS LAST,
    CASE WHEN %(sort)s::text = 'remark_count'
          AND %(order_desc)s::boolean
         THEN remark_count END DESC NULLS LAST,

    remark_count DESC,
    course_code ASC

LIMIT %(limit)s::integer
OFFSET %(offset)s::integer;

-- END SQL
