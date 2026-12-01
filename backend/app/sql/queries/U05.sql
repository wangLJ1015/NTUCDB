-- id: U05
-- feature: 單篇評價與留言
-- owner: MC-Chiang-777（T2，中等）
-- api: API-15、標籤抽取工作
-- rules: BR-19、BR-24、BR-32、BR-48
-- params:
--   remark_id bigint
--   viewer_id bigint NULL
--   viewer_is_admin boolean
-- returns:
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
--   status text
--   comments jsonb
-- order: 最多一列
-- performance: MVP p95 < 50 ms
-- requirements:
--   1. 評價為 Published 時任何人都可讀取；不是 Published 時，只有 `viewer_id` 是站內作者本人，或 `viewer_is_admin` 為真時才回傳，否則回傳 0 列。
--   2. `author_display`、`is_mine` 同 U04；Admin 讀取匿名評價時 `author_display` 仍為 `匿名`。
--   3. `comments` 是 JSON 陣列，依 `created_at`、`comment_id` 由舊到新；`viewer_is_admin` 為假時只含 Visible 的留言，為真時另含 Hidden 的留言（供 Admin 恢復，BR-58），Deleted 一律不含。每個元素為 `{comment_id, user_display, content, status, created_at, updated_at, is_mine}`，`user_display` 為留言者 username，帳號已刪除時為 `已刪除的使用者`。沒有留言時為空陣列。
--   4. `published_at` 在從未公開過時為空值（U04 欄位允許空值的例外）。
-- test points:
--   三種身分對 Published、Pending、Hidden、Deleted 的可見性；匿名；Hidden 與 Deleted 的留言不出現；留言順序。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_u05.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
SELECT
    r.remark_id,
    CASE
        WHEN ir.remark_id IS NOT NULL THEN 'internal'
        ELSE 'external'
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
    comment_list.comment_count,
    EXISTS (
        SELECT 1
        FROM remark_like AS rl
        WHERE rl.remark_id = r.remark_id
            AND rl.user_id = %(viewer_id)s::bigint
    ) AS liked_by_me,
    EXISTS (
        SELECT 1
        FROM bookmark AS b
        WHERE b.remark_id = r.remark_id
            AND b.user_id = %(viewer_id)s::bigint
    ) AS bookmarked_by_me,
    COALESCE(ir.author_id = %(viewer_id)s::bigint, FALSE) AS is_mine,
    r.published_at,
    r.updated_at,
    CASE
        WHEN ir.remark_id IS NULL THEN NULL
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
    article.status::text AS article_status,
    r.status::text AS status,
    COALESCE(comment_list.comments, '[]'::jsonb) AS comments
FROM remark AS r
JOIN course_offering AS offering
    ON offering.offering_id = r.offering_id
JOIN course AS c
    ON c.course_code = offering.course_code
JOIN course_term AS ct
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
        AND i.status = 'Active'
) AS teachers
CROSS JOIN LATERAL (
    SELECT array_agg(rt.tag::text ORDER BY rt.tag) AS tags
    FROM remark_tag AS rt
    WHERE rt.remark_id = r.remark_id
) AS tag_list
CROSS JOIN LATERAL (
    SELECT
        count(*) FILTER (WHERE cm.status = 'Visible') AS comment_count,
        jsonb_agg(
            jsonb_build_object(
                'comment_id', cm.comment_id,
                'user_display', CASE
                    WHEN commenter.account_status = 'Deleted'
                        THEN '已刪除的使用者'
                    ELSE commenter.username::text
                END,
                'content', cm.content,
                'status', cm.status,
                'created_at', cm.created_at,
                'updated_at', cm.updated_at,
                'is_mine', COALESCE(cm.user_id = %(viewer_id)s::bigint, FALSE)
            )
            ORDER BY cm.created_at, cm.comment_id
        ) AS comments
    FROM comment AS cm
    JOIN app_user AS commenter
        ON commenter.user_id = cm.user_id
    WHERE cm.remark_id = r.remark_id
        AND (
            cm.status = 'Visible'
            OR (cm.status = 'Hidden' AND %(viewer_is_admin)s::boolean)
        )
) AS comment_list
WHERE r.remark_id = %(remark_id)s::bigint
    AND c.status = 'Active'
    AND (
        r.status = 'Published'
        OR ir.author_id = %(viewer_id)s::bigint
        OR %(viewer_is_admin)s::boolean
    );
-- END SQL
