-- id: U03
-- feature: 歷年開課班次與教師
-- owner: SuperYoruko（T2，中等）
-- api: API-12
-- rules: BR-08、BR-09、BR-10、BR-12
-- params:
--   course_code text
-- returns:
--   offering_id bigint
--   academic_year smallint
--   term smallint
--   serial_no text
--   class_code text NULL
--   offering_course_name text
--   status text
--   schedule_text text NULL
--   location_text text NULL
--   instructor_ids bigint[]
--   instructor_names text[]
--   remark_count bigint
--   avg_score numeric NULL
--   has_grade_report boolean
-- order: `academic_year` 由新到舊、`term` 由大到小、`class_code`（空值在前）、`serial_no`；不分頁
-- performance: MVP p95 < 100 ms
-- requirements:
--   1. 回傳目前屬於該課程的所有班次（含整併移入的），Active 與 Cancelled 都要回傳，`status` 讓前端標示「已停開」（BR-59）。
--   2. 教師陣列同 M03 要求 4。
--   3. `remark_count`、`avg_score` 只算該班次的已公開評價；`has_grade_report` 表示該班次有 Published 的成績資料。
-- test points:
--   合授班次；計數不被教師數放大；沒有評價的班次 `avg_score` 為空值。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_u03.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL

WITH
-- 1. 統計各班次的已公開評價
review_stats AS (
    SELECT
        r.offering_id,
        COUNT(*)::bigint AS remark_count,
        ROUND(
            AVG(
                (
                    r.quality_score::numeric +
                    r.coolness_score::numeric +
                    r.sweetness_score::numeric +
                    r.substance_score::numeric
                ) / 4
            ),
            2
        ) AS avg_score
    FROM remark AS r
    WHERE r.status = 'Published'
    GROUP BY r.offering_id
),

-- 2. 整理每個班次的所有教師
instructor_stats AS (
    SELECT
        oi.offering_id,
        ARRAY_AGG(
            i.instructor_id
            ORDER BY i.instructor_id
        ) AS instructor_ids,
        ARRAY_AGG(
            i.instructor_name::text
            ORDER BY i.instructor_id
        ) AS instructor_names
    FROM offering_instructor AS oi
    JOIN instructor AS i
      ON i.instructor_id = oi.instructor_id
    GROUP BY oi.offering_id
)

-- 3. 組合最終結果
SELECT
    o.offering_id,
    o.academic_year,
    o.term,
    o.serial_no::text AS serial_no,
    o.class_code::text AS class_code,
    ct.course_name::text AS offering_course_name,
    o.status::text AS status,
    o.schedule_text::text AS schedule_text,
    o.location_text::text AS location_text,

    COALESCE(
        ins.instructor_ids,
        ARRAY[]::bigint[]
    ) AS instructor_ids,

    COALESCE(
        ins.instructor_names,
        ARRAY[]::text[]
    ) AS instructor_names,

    COALESCE(
        rs.remark_count,
        0
    )::bigint AS remark_count,

    rs.avg_score,

    EXISTS (
        SELECT 1
        FROM grade_report AS gr
        WHERE gr.offering_id = o.offering_id
          AND gr.status = 'Published'
    ) AS has_grade_report

FROM course_offering AS o

JOIN course_term AS ct
  ON ct.course_code = o.course_code
 AND ct.academic_year = o.academic_year
 AND ct.term = o.term

LEFT JOIN instructor_stats AS ins
  ON ins.offering_id = o.offering_id

LEFT JOIN review_stats AS rs
  ON rs.offering_id = o.offering_id

WHERE o.course_code = %(course_code)s::text

ORDER BY
    o.academic_year DESC,
    o.term DESC,
    o.class_code ASC NULLS FIRST,
    o.serial_no ASC,
    o.offering_id ASC;

-- END SQL
