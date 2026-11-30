-- id: B02
-- feature: 站外文章管理與待處理清單
-- owner: SuperYoruko（T2，中等）
-- api: API-39
-- rules: BR-25、BR-28、BR-55、BR-56、BR-57
-- params:
--   pending_only boolean
--   status text NULL
--   platform text NULL
--   is_multi_course boolean NULL
--   q text NULL
--   limit int
--   offset int
-- returns:
--   article_id bigint
--   platform text
--   original_url text
--   title text
--   posted_at timestamptz NULL
--   crawled_at timestamptz
--   is_multi_course boolean
--   status text
--   review_count bigint
--   reviewed_offerings jsonb
--   is_pending boolean
-- order: `pending_only` 為真時依 `crawled_at` 由舊到新；否則由新到舊；最後依 `article_id`；`limit`、`offset`
-- performance: MVP p95 < 200 ms
-- requirements:
--   1. `review_count`：由該文章產生、狀態不是 Deleted 的站外評價數。
--   2. `reviewed_offerings`：上述評價對應的班次，JSON 陣列，元素為 `{offering_id, course_code, academic_year, term}`，依 `offering_id` 排序；沒有時為空陣列。
--   3. `is_pending`：文章狀態為 Active 或 Broken，且 `review_count = 0`（BR-56、`state_machines.md` 第 5 節）。`pending_only` 為真時只回傳待處理的文章。
--   4. `q` 對標題做部分比對。
-- test points:
--   多課文章已建立部分評價時不再是待處理；評價全被刪除後回到待處理；Removed 的文章不是待處理；計數不被班次放大。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_b02.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL

WITH
-- 1. 統計每篇文章的有效站外評價
review_stats AS (
    SELECT
        er.article_id,

        COUNT(*)::bigint AS review_count,

        JSONB_AGG(
            JSONB_BUILD_OBJECT(
                'offering_id', o.offering_id,
                'course_code', o.course_code,
                'academic_year', o.academic_year,
                'term', o.term
            )
            ORDER BY o.offering_id, r.remark_id
        ) AS reviewed_offerings

    FROM external_review AS er

    JOIN remark AS r
      ON r.remark_id = er.remark_id
     AND r.status <> 'Deleted'

    JOIN course_offering AS o
      ON o.offering_id = r.offering_id

    GROUP BY er.article_id
),

-- 2. 組合文章資料並判斷是否待處理
article_results AS (
    SELECT
        a.article_id,
        a.platform::text AS platform,
        a.original_url::text AS original_url,
        a.title::text AS title,
        a.posted_at,
        a.crawled_at,
        a.is_multi_course,
        a.status::text AS status,

        COALESCE(
            rs.review_count,
            0
        )::bigint AS review_count,

        COALESCE(
            rs.reviewed_offerings,
            '[]'::jsonb
        ) AS reviewed_offerings,

        (
            a.status IN ('Active', 'Broken')
            AND COALESCE(rs.review_count, 0) = 0
        ) AS is_pending

    FROM external_article AS a

    LEFT JOIN review_stats AS rs
      ON rs.article_id = a.article_id
)

-- 3. 篩選、排序與分頁
SELECT
    ar.article_id,
    ar.platform,
    ar.original_url,
    ar.title,
    ar.posted_at,
    ar.crawled_at,
    ar.is_multi_course,
    ar.status,
    ar.review_count,
    ar.reviewed_offerings,
    ar.is_pending

FROM article_results AS ar

WHERE
    (
        NOT %(pending_only)s::boolean
        OR ar.is_pending
    )

    AND (
        %(status)s::text IS NULL
        OR ar.status = %(status)s::text
    )

    AND (
        %(platform)s::text IS NULL
        OR ar.platform = %(platform)s::text
    )

    AND (
        %(is_multi_course)s::boolean IS NULL
        OR ar.is_multi_course =
            %(is_multi_course)s::boolean
    )

    AND (
        %(q)s::text IS NULL
        OR STRPOS(
            LOWER(ar.title),
            LOWER(%(q)s::text)
        ) > 0
    )

ORDER BY
    CASE
        WHEN %(pending_only)s::boolean
        THEN ar.crawled_at
    END ASC NULLS LAST,

    CASE
        WHEN NOT %(pending_only)s::boolean
        THEN ar.crawled_at
    END DESC NULLS LAST,

    ar.article_id ASC

LIMIT %(limit)s::integer
OFFSET %(offset)s::integer;

-- END SQL
