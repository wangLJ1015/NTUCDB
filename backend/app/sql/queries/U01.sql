-- id: U01
-- feature: 課程搜尋：多條件、依分數排序、標籤篩選、舊課名導向
-- owner: SuperYoruko（T2，困難）
-- api: API-10
-- rules: BR-09、BR-43、BR-50、BR-52
-- params:
--   q text NULL
--   dept_code text NULL
--   instructor_id bigint NULL
--   academic_year smallint NULL
--   term smallint NULL
--   tags text[] NULL
--   min_quality numeric NULL
--   min_coolness numeric NULL
--   min_sweetness numeric NULL
--   min_substance numeric NULL
--   min_avg numeric NULL
--   sort text
--   order_desc boolean
--   limit int
--   offset int
-- returns:
--   course_code text
--   course_identifier text
--   course_name text
--   credits smallint
--   dept_code text
--   dept_name text
--   avg_quality numeric
--   avg_coolness numeric
--   avg_sweetness numeric
--   avg_substance numeric
--   avg_score numeric
--   internal_count bigint
--   external_count bigint
--   top_tags text[]
--   matched_old_name text NULL
--   last_offered_year smallint NULL
--   last_offered_term smallint NULL
-- order: 依 `sort`、`order_desc`；`limit`、`offset`
-- performance: MVP p95 < 200 ms；perf p95 < 300 ms
-- requirements:
--   1. 只回傳 Active 的最終課程（`merged_into` 為空）。
--   2. `q` 有值時，課程符合下列任一項即命中：課號、課程識別碼、目前課名、該課任一班次的當期課名（BR-09）、任何併入本課的舊課程（含多層）的課名（BR-43）。比對方式為部分比對：該欄位包含 `q` 即命中，不使用相似度比對（G-18；依 P1 實測，`docs/reviews/P1-spike.md` 5.3 節選項 A，wangLJ1015 於 11/15 決定）。
--   3. `matched_old_name`：目前課名、課號、識別碼都沒命中，而是因舊課程課名或當期課名命中時，回傳命中的那個名稱（多個時取字串最小者）；否則為空值。被併入的舊課程本身不出現在結果中。
--   4. `dept_code`：課程的開設系所。`instructor_id`：課程至少有一個 Active 的班次由該教師授課。`academic_year`、`term`：課程至少有一個 Active 的班次在該學期（只給學年度時比對整個學年度）。
--   5. `tags`：陣列中的每個標籤，都至少出現在該課的一份已公開評價上（不必在同一份）。
--   6. 各項平均、`avg_score`、`internal_count`、`external_count` 依通用要求 6 計算（BR-52）。任一個 `min_*` 有值時，沒有已公開評價的課程不回傳；`min_*` 以四捨五入後的回傳值比較（回傳值大於或等於門檻才回傳）。
--   7. `top_tags`：該課已公開評價中出現次數最多的最多 5 個標籤，次數相同依標籤字串排序。
--   8. `last_offered_year`、`last_offered_term`：該課最晚的 Active 班次學期（學年度優先，再比學期）；沒有 Active 班次時為空值。
--   9. `sort` 為 `avg_score`、`quality`、`coolness`、`sweetness`、`substance`、`remark_count`（站內加站外）或 `course_code`；不論升降冪，空值一律排在最後；相同時依已公開評價數由多到少，再依 `course_code`。
-- edge cases:
--   `q` 為空回傳所有最終課程；舊課名與新課名同時命中時課程只出現一次；三層併入鏈；沒有班次的課程；所有評價都是 Hidden 的課程（分數為空值）。
-- test points:
--   分數與 Python 獨立計算一致；Pending、Hidden、Deleted 不影響分數；標籤需全部符合；舊課名導向到最終課程；計數沒有被班次、標籤或按讚放大；空值排序；萬用字元。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_u01.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL

WITH RECURSIVE
-- 1. 追蹤所有併入最終課程的舊課程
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

-- 2. 舊課名與當期課名的搜尋結果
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

-- 3. 僅取已公開評價
published AS (
    SELECT
        o.course_code,
        r.remark_id,
        r.quality_score,
        r.coolness_score,
        r.sweetness_score,
        r.substance_score,
        ir.remark_id AS internal_id,
        er.remark_id AS external_id
    FROM remark r
    JOIN course_offering o
      ON o.offering_id = r.offering_id
    LEFT JOIN internal_review ir
      ON ir.remark_id = r.remark_id
    LEFT JOIN external_review er
      ON er.remark_id = r.remark_id
    WHERE r.status = 'Published'
),

-- 4. 每門課程的分數和評價數量
score_stats AS (
    SELECT
        course_code,
        ROUND(AVG(quality_score::numeric), 2)
            AS avg_quality,
        ROUND(AVG(coolness_score::numeric), 2)
            AS avg_coolness,
        ROUND(AVG(sweetness_score::numeric), 2)
            AS avg_sweetness,
        ROUND(AVG(substance_score::numeric), 2)
            AS avg_substance,
        ROUND(AVG(
            (
                quality_score::numeric +
                coolness_score +
                sweetness_score +
                substance_score
            ) / 4
        ), 2) AS avg_score,
        COUNT(internal_id) AS internal_count,
        COUNT(external_id) AS external_count,
        COUNT(*) AS remark_count
    FROM published
    GROUP BY course_code
),

-- 5. 統計每個標籤的出現次數
tag_counts AS (
    SELECT
        p.course_code,
        rt.tag::text AS tag,
        COUNT(*) AS tag_count
    FROM published p
    JOIN remark_tag rt
      ON rt.remark_id = p.remark_id
    GROUP BY p.course_code, rt.tag
),

ranked_tags AS (
    SELECT
        course_code,
        tag,
        tag_count,
        ROW_NUMBER() OVER (
            PARTITION BY course_code
            ORDER BY tag_count DESC, tag ASC
        ) AS rn
    FROM tag_counts
),

-- 6. 每門課最常見的前五個標籤
top_tags AS (
    SELECT
        course_code,
        ARRAY_AGG(
            tag ORDER BY tag_count DESC, tag ASC
        ) AS top_tags
    FROM ranked_tags
    WHERE rn <= 5
    GROUP BY course_code
),

-- 7. 最後一次有效開課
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

-- 8. 組合搜尋結果
results AS (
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

        COALESCE(
            tt.top_tags,
            ARRAY[]::text[]
        ) AS top_tags,

        CASE
            WHEN %(q)s::text IS NULL
              OR direct_hit.is_match
            THEN NULL::text
            ELSE nm.matched_name
        END AS matched_old_name,

        lo.academic_year AS last_offered_year,
        lo.term AS last_offered_term,

        COALESCE(s.remark_count, 0)::bigint
            AS remark_count

    FROM course c
    JOIN department d
      ON d.dept_code = c.dept_code

    LEFT JOIN score_stats s
      ON s.course_code = c.course_code
    LEFT JOIN top_tags tt
      ON tt.course_code = c.course_code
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

      -- 所有指定標籤都必須存在
      AND (
          %(tags)s::text[] IS NULL
          OR NOT EXISTS (
              SELECT 1
              FROM UNNEST(%(tags)s::text[]) AS t(tag)
              WHERE NOT EXISTS (
                  SELECT 1
                  FROM tag_counts tc
                  WHERE tc.course_code = c.course_code
                    AND tc.tag = t.tag
              )
          )
      )

      -- 分數門檻
      AND (
          %(min_quality)s::numeric IS NULL
          OR s.avg_quality >= %(min_quality)s::numeric
      )
      AND (
          %(min_coolness)s::numeric IS NULL
          OR s.avg_coolness >= %(min_coolness)s::numeric
      )
      AND (
          %(min_sweetness)s::numeric IS NULL
          OR s.avg_sweetness >= %(min_sweetness)s::numeric
      )
      AND (
          %(min_substance)s::numeric IS NULL
          OR s.avg_substance >= %(min_substance)s::numeric
      )
      AND (
          %(min_avg)s::numeric IS NULL
          OR s.avg_score >= %(min_avg)s::numeric
      )
)

-- 9. 輸出欄位、動態排序及分頁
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
    top_tags,
    matched_old_name,
    last_offered_year,
    last_offered_term
FROM results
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
