-- id: U08
-- feature: 我的收藏
-- owner: MC-Chiang-777（T2，簡單）
-- api: API-28
-- rules: BR-33
-- params:
--   user_id bigint
--   limit int
--   offset int
-- returns:
--   bookmarked_at timestamptz
--   is_available boolean
--   remark_id bigint
--   kind text
--   course_code text
--   course_name text
--   offering_id bigint
--   academic_year smallint
--   term smallint
--   serial_no text
--   class_code text NULL
--   offering_course_name text
--   instructor_ids bigint[]
--   instructor_names text[]
--   quality_score smallint
--   coolness_score smallint
--   sweetness_score smallint
--   substance_score smallint
--   avg_score numeric
--   score_source text
--   tags text[]
--   like_count bigint
--   comment_count bigint
--   liked_by_me boolean
--   bookmarked_by_me boolean
--   is_mine boolean
--   published_at timestamptz
--   updated_at timestamptz
--   author_display text NULL
--   content text NULL
--   article_id bigint NULL
--   platform text NULL
--   article_title text NULL
--   article_url text NULL
--   article_posted_at timestamptz NULL
--   article_status text NULL
-- order: `bookmarked_at` 由新到舊、`remark_id` 由大到小；`limit`、`offset`
-- performance: MVP p95 < 100 ms
-- requirements:
--   1. 回傳該使用者的所有收藏。`is_available` 表示評價目前為 Published。
--   2. `is_available` 為假時，除了 `remark_id` 以外的 U04 欄位都為空值（陣列欄位為空陣列、布林欄位為假），不得透露未公開評價的內容。
--   3. `is_available` 為真時，U04 欄位的規則與 U04 相同，`viewer_id` 即 `user_id`。
-- test points:
--   收藏的評價被隱藏後仍列出但不含內容；匿名；排序。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_u08.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
WITH bookmark_page AS (
    SELECT
        b.user_id,
        b.remark_id,
        b.created_at AS bookmarked_at
    FROM bookmark AS b
    WHERE b.user_id = %(user_id)s::bigint
    ORDER BY b.created_at DESC, b.remark_id DESC
    LIMIT %(limit)s::int
    OFFSET %(offset)s::int
)
SELECT
    b.bookmarked_at,
    r.remark_id IS NOT NULL AS is_available,
    b.remark_id,
    CASE
        WHEN ir.remark_id IS NOT NULL THEN 'internal'
        WHEN er.remark_id IS NOT NULL THEN 'external'
    END AS kind,
    c.course_code::text AS course_code,
    c.course_name::text AS course_name,
    offering.offering_id,
    offering.academic_year,
    offering.term,
    offering.serial_no::text AS serial_no,
    offering.class_code::text AS class_code,
    ct.course_name::text AS offering_course_name,
    COALESCE(teachers.instructor_ids, ARRAY[]::bigint[]) AS instructor_ids,
    COALESCE(teachers.instructor_names, ARRAY[]::text[]) AS instructor_names,
    r.quality_score,
    r.coolness_score,
    r.sweetness_score,
    r.substance_score,
    round(
        (r.quality_score + r.coolness_score
         + r.sweetness_score + r.substance_score) / 4.0,
        2
    ) AS avg_score,
    r.score_source::text AS score_source,
    COALESCE(tag_list.tags, ARRAY[]::text[]) AS tags,
    r.like_count::bigint AS like_count,
    CASE WHEN r.remark_id IS NOT NULL THEN (
        SELECT count(*)
        FROM comment AS cm
        WHERE cm.remark_id = r.remark_id
            AND cm.status = 'Visible'
    ) END AS comment_count,
    EXISTS (
        SELECT 1
        FROM remark_like AS rl
        WHERE rl.user_id = b.user_id
            AND rl.remark_id = r.remark_id
    ) AS liked_by_me,
    r.remark_id IS NOT NULL AS bookmarked_by_me,
    COALESCE(ir.author_id = b.user_id, FALSE) AS is_mine,
    r.published_at,
    r.updated_at,
    CASE
        WHEN ir.is_anonymous THEN '匿名'
        WHEN author.account_status = 'Deleted' THEN '已刪除的使用者'
        ELSE author.username::text
    END AS author_display,
    ir.content::text AS content,
    article.article_id,
    article.platform::text AS platform,
    article.title::text AS article_title,
    article.original_url::text AS article_url,
    article.posted_at AS article_posted_at,
    article.status::text AS article_status
FROM bookmark_page AS b
LEFT JOIN remark AS r
    ON r.remark_id = b.remark_id
    AND r.status = 'Published'
LEFT JOIN course_offering AS offering
    ON offering.offering_id = r.offering_id
LEFT JOIN course AS c
    ON c.course_code = offering.course_code
LEFT JOIN course_term AS ct
    ON ct.course_code = offering.course_code
    AND ct.academic_year = offering.academic_year
    AND ct.term = offering.term
LEFT JOIN internal_review AS ir
    ON ir.remark_id = r.remark_id
LEFT JOIN app_user AS author
    ON author.user_id = ir.author_id
LEFT JOIN external_review AS er
    ON er.remark_id = r.remark_id
LEFT JOIN external_article AS article
    ON article.article_id = er.article_id
CROSS JOIN LATERAL (
    SELECT
        array_agg(i.instructor_id ORDER BY i.instructor_id) AS instructor_ids,
        array_agg(i.instructor_name::text ORDER BY i.instructor_id)
            AS instructor_names
    FROM offering_instructor AS assignment
    JOIN instructor AS i
        ON i.instructor_id = assignment.instructor_id
    WHERE assignment.offering_id = offering.offering_id
) AS teachers
CROSS JOIN LATERAL (
    SELECT array_agg(rt.tag::text ORDER BY rt.tag) AS tags
    FROM remark_tag AS rt
    WHERE rt.remark_id = r.remark_id
) AS tag_list
ORDER BY b.bookmarked_at DESC, b.remark_id DESC;
-- END SQL
