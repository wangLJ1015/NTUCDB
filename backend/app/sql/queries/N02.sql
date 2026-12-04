-- id: N02
-- part: SQL 部分（MongoDB 部分在 N02.mongo.jsonc）
-- feature: 〔MongoDB＋SQL〕高瀏覽但評價少的課程
-- owner: SuperYoruko（T3，困難）
-- api: API-60
-- rules: BR-43、BR-50、BR-52
-- source: MongoDB 集合 `course_view_events`，加上 PostgreSQL
-- params:
--   course_codes text[]
--   view_counts bigint[]
--   visitor_counts bigint[]
--   max_remarks int
--   recent_since timestamptz
--   limit int
-- returns:
--   course_code text
--   course_name text
--   dept_name text
--   distinct_visitors bigint
--   view_count bigint
--   published_remark_count bigint
--   recent_remark_count bigint
--   visitors_per_remark numeric NULL
--   rank bigint
-- order: `distinct_visitors` 由多到少、`published_remark_count` 由少到多、`course_code`；套用 `limit`
-- performance: MongoDB 部分 < 1 s；SQL 部分 MVP < 300 ms
-- requirements:
--   1. MongoDB 部分：`ts` 在 `since`（含）到 `until`（不含）之間，依 `course_code` 分組，計算瀏覽次數與不同 `visitor_id` 數。規則同 N01 要求 5。
--   2. API 把 MongoDB 部分的結果依原順序拆成三個等長陣列，交給 SQL 部分。
--   3. SQL 部分：把每個 `course_code` 對應到最終課程（整併前記錄的瀏覽仍算在新課程上）；對應到同一門最終課程的多個課號，`view_count` 與 `distinct_visitors` 相加（不同課號的訪客可能重複，報告中說明這是上限估計）。不存在於 `COURSE` 的課號，以及最終課程已刪除的課號都忽略。
--   4. `published_remark_count`：最終課程的已公開評價數；`recent_remark_count`：其中 `published_at ≥ recent_since` 的數量。只回傳 `published_remark_count ≤ max_remarks` 的課程。
--   5. `visitors_per_remark` = `distinct_visitors ÷ published_remark_count`，評價數為 0 時為空值。`rank` 為依排序的名次（從 1 開始、不並列）。
-- test points:
--   舊課號的瀏覽併到新課程；不存在的課號被忽略；評價數為 0 的課程；陣列長度不一致時由 API 擋下（422）。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_n02.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL

WITH RECURSIVE

-- 1. 將 MongoDB 的三個陣列轉成資料列
input_views AS (
    SELECT
        v.course_code,
        v.view_count,
        v.visitor_count
    FROM UNNEST(
        %(course_codes)s::text[],
        %(view_counts)s::bigint[],
        %(visitor_counts)s::bigint[]
    ) AS v(
        course_code,
        view_count,
        visitor_count
    )
),

-- 2. 從原始課號開始追蹤整併關係
course_chain AS (
    SELECT
        iv.course_code AS original_code,
        c.course_code,
        c.merged_into,
        iv.view_count,
        iv.visitor_count,
        ARRAY[c.course_code]::text[] AS visited
    FROM input_views AS iv
    JOIN course AS c
      ON c.course_code = iv.course_code

    UNION ALL

    SELECT
        cc.original_code,
        parent.course_code,
        parent.merged_into,
        cc.view_count,
        cc.visitor_count,
        cc.visited || parent.course_code
    FROM course_chain AS cc
    JOIN course AS parent
      ON parent.course_code = cc.merged_into
    WHERE NOT (
        parent.course_code = ANY(cc.visited)
    )
),

-- 3. 找出最終課程，合併瀏覽統計
merged_views AS (
    SELECT
        cc.course_code,
        SUM(cc.view_count)::bigint AS view_count,
        SUM(cc.visitor_count)::bigint AS distinct_visitors
    FROM course_chain AS cc
    JOIN course AS c
      ON c.course_code = cc.course_code
    WHERE cc.merged_into IS NULL
      AND c.status <> 'Deleted'
    GROUP BY cc.course_code
),

-- 4. 獨立統計每門最終課程的評價
remark_stats AS (
    SELECT
        o.course_code,

        COUNT(*) FILTER (
            WHERE r.status = 'Published'
        )::bigint AS published_remark_count,

        COUNT(*) FILTER (
            WHERE r.status = 'Published'
              AND r.published_at >=
                  %(recent_since)s::timestamptz
        )::bigint AS recent_remark_count

    FROM course_offering AS o
    JOIN remark AS r
      ON r.offering_id = o.offering_id

    WHERE o.course_code IN (
        SELECT course_code
        FROM merged_views
    )

    GROUP BY o.course_code
),

-- 5. 結合課程與評價數量並篩選
filtered_courses AS (
    SELECT
        c.course_code::text AS course_code,
        c.course_name::text AS course_name,
        d.dept_name::text AS dept_name,

        mv.distinct_visitors,
        mv.view_count,

        COALESCE(
            rs.published_remark_count, 0
        )::bigint AS published_remark_count,

        COALESCE(
            rs.recent_remark_count, 0
        )::bigint AS recent_remark_count

    FROM merged_views AS mv
    JOIN course AS c
      ON c.course_code = mv.course_code

    LEFT JOIN department AS d
      ON d.dept_code = c.dept_code

    LEFT JOIN remark_stats AS rs
      ON rs.course_code = mv.course_code

    WHERE COALESCE(
        rs.published_remark_count, 0
    ) <= %(max_remarks)s::integer
)

-- 6. 計算比例、排名及排序
SELECT
    fc.course_code,
    fc.course_name,
    fc.dept_name,
    fc.distinct_visitors,
    fc.view_count,
    fc.published_remark_count,
    fc.recent_remark_count,

    
    ROUND(
        fc.distinct_visitors::numeric
        / NULLIF(fc.published_remark_count, 0)::numeric,
        2
    ) AS visitors_per_remark,
    

    ROW_NUMBER() OVER (
        ORDER BY
            fc.distinct_visitors DESC,
            fc.published_remark_count ASC,
            fc.course_code ASC
    )::bigint AS rank

FROM filtered_courses AS fc

ORDER BY
    fc.distinct_visitors DESC,
    fc.published_remark_count ASC,
    fc.course_code ASC

LIMIT %(limit)s::integer;

-- END SQL
