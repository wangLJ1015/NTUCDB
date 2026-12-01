-- id: U02
-- feature: 課程基本資料與併入鏈（遞迴）
-- owner: SuperYoruko（T2，中等）
-- api: API-11
-- rules: BR-07、BR-40、BR-41、BR-43、BR-50、BR-51、BR-52
-- params:
--   course_code text
-- returns:
--   course_code text
--   course_identifier text
--   course_name text
--   credits smallint
--   status text
--   dept_code text
--   dept_name text
--   college_name text
--   final_course_code text
--   merged_from_codes text[]
--   merged_from_names text[]
--   avg_quality numeric
--   avg_coolness numeric
--   avg_sweetness numeric
--   avg_substance numeric
--   avg_score numeric
--   internal_count bigint
--   external_count bigint
--   ai_summary text NULL
--   ai_summary_updated_at timestamptz NULL
--   last_offered_year smallint NULL
--   last_offered_term smallint NULL
-- order: 最多一列
-- performance: MVP p95 < 50 ms
-- requirements:
--   1. `final_course_code`：沿 `merged_into` 遞迴跟到最末端；沒有併入他課時等於自己。
--   2. `merged_from_codes`、`merged_from_names`：所有最終會併入本課的課程（含多層），依課號排序，位置一一對應。
--   3. 分數與計數同 U01 要求 6；`last_offered_*` 同 U01 要求 8。
--   4. 不論課程狀態都回傳，`status` 為課程狀態；訪客是否看得到已刪除的課程由 API 判斷（BR-59、`api_spec.md` 1.1 節）。`merged_from_*` 列出所有併入本課的課程；這些課程不可能是已刪除的，因為已併入他課的課程不能刪除（`state_machines.md` M6）。
-- edge cases:
--   課程不存在回傳 0 列；A→B→C 時，查 A 得 `final_course_code = C`，查 C 得 `merged_from_codes = {A, B}`；已併入的舊課程沒有班次，分數為空值。
-- test points:
--   單層與多層併入鏈；沒有評價的課程；摘要為空。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_u02.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL

WITH RECURSIVE

-- 1. 從指定課程沿 merged_into 向上追蹤
forward_chain AS (
    SELECT
        c.course_code,
        c.merged_into,
        ARRAY[c.course_code::text] AS visited
    FROM course c
    WHERE c.course_code = %(course_code)s::text

    UNION ALL

    SELECT
        parent.course_code,
        parent.merged_into,
        fc.visited || parent.course_code::text
    FROM forward_chain fc
    JOIN course parent
      ON parent.course_code = fc.merged_into
    WHERE NOT parent.course_code::text = ANY(fc.visited)
),

-- 2. 找到最終課程
final_course AS (
    SELECT course_code::text AS final_course_code
    FROM forward_chain
    WHERE merged_into IS NULL
),

-- 3. 反向尋找所有併入指定課程的舊課程
reverse_chain AS (
    SELECT
        c.course_code,
        c.course_name,
        ARRAY[c.course_code::text] AS visited
    FROM course c
    WHERE c.course_code = %(course_code)s::text

    UNION ALL

    SELECT
        child.course_code,
        child.course_name,
        rc.visited || child.course_code::text
    FROM reverse_chain rc
    JOIN course child
      ON child.merged_into = rc.course_code
    WHERE NOT child.course_code::text = ANY(rc.visited)
),

-- 4. 舊課號、舊課名依課號排序並保持對應
merged_from AS (
    SELECT
        COALESCE(
            ARRAY_AGG(
                course_code::text
                ORDER BY course_code
            ) FILTER (
                WHERE course_code <> %(course_code)s::text
            ),
            ARRAY[]::text[]
        ) AS merged_from_codes,

        COALESCE(
            ARRAY_AGG(
                course_name::text
                ORDER BY course_code
            ) FILTER (
                WHERE course_code <> %(course_code)s::text
            ),
            ARRAY[]::text[]
        ) AS merged_from_names
    FROM reverse_chain
),

-- 5. 已公開評價及站內、站外分類
published_remarks AS (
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
      AND o.course_code = %(course_code)s::text
),

-- 6. 課程平均分數與評價數量
review_stats AS (
    SELECT
        ROUND(
            AVG(quality_score::numeric), 2
        ) AS avg_quality,

        ROUND(
            AVG(coolness_score::numeric), 2
        ) AS avg_coolness,

        ROUND(
            AVG(sweetness_score::numeric), 2
        ) AS avg_sweetness,

        ROUND(
            AVG(substance_score::numeric), 2
        ) AS avg_substance,

        ROUND(
            AVG(
                (
                    quality_score::numeric +
                    coolness_score::numeric +
                    sweetness_score::numeric +
                    substance_score::numeric
                ) / 4
            ), 2
        ) AS avg_score,

        COUNT(internal_id)::bigint AS internal_count,
        COUNT(external_id)::bigint AS external_count
    FROM published_remarks
),

-- 7. 取得最近一次 Active 開課學期
last_offered AS (
    SELECT
        academic_year,
        term
    FROM course_offering
    WHERE course_code = %(course_code)s::text
      AND status = 'Active'
    ORDER BY
        academic_year DESC,
        term DESC
    LIMIT 1
)

-- 8. 最終輸出
SELECT
    c.course_code::text AS course_code,
    c.course_identifier::text AS course_identifier,
    c.course_name::text AS course_name,
    c.credits AS credits,
    c.status::text AS status,

    c.dept_code::text AS dept_code,
    d.dept_name::text AS dept_name,
    d.college_name::text AS college_name,

    fc.final_course_code,

    mf.merged_from_codes,
    mf.merged_from_names,

    rs.avg_quality,
    rs.avg_coolness,
    rs.avg_sweetness,
    rs.avg_substance,
    rs.avg_score,

    rs.internal_count,
    rs.external_count,

    c.ai_summary::text AS ai_summary,
    c.ai_summary_updated_at AS ai_summary_updated_at,

    lo.academic_year AS last_offered_year,
    lo.term AS last_offered_term

FROM course c
JOIN department d
  ON d.dept_code = c.dept_code

LEFT JOIN final_course fc
  ON TRUE

CROSS JOIN merged_from mf
CROSS JOIN review_stats rs

LEFT JOIN last_offered lo
  ON TRUE

WHERE c.course_code = %(course_code)s::text;

-- END SQL
