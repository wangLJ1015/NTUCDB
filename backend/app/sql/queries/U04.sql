-- id: U04
-- feature: 評價列表：分數、標籤、讚數、匿名處理
-- owner: MC-Chiang-777（T2，困難）
-- api: API-13
-- rules: BR-13、BR-16、BR-18、BR-19、BR-24、BR-34、BR-48
-- params:
--   course_code text
--   kind text NULL
--   offering_id bigint NULL
--   instructor_id bigint NULL
--   tag text NULL
--   sort text
--   viewer_id bigint NULL
--   limit int
--   offset int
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
-- order: 見要求 6；`limit`、`offset`
-- performance: perf 上前 10 頁（`offset < 10 × limit`）p95 < 300 ms（約 300 萬筆按讚）；更深的分頁不設目標，keyset 分頁留到 P11 比較（11/12 裁決，檢查 10）
-- requirements:
--   1. 只回傳該課程的已公開評價。
--   2. `kind`（`internal` 或 `external`）、`offering_id`、`instructor_id`（班次由該教師授課）、`tag`（評價帶有該標籤）有值時同時套用。
--   3. `author_display` 依通用要求 10。`is_mine` 只在 `viewer_id` 等於站內評價作者時為真，其餘為假。
--   4. `like_count` 取 `REMARK.like_count`（通用要求 12）；`comment_count` 只算 Visible 的留言；`liked_by_me`、`bookmarked_by_me` 在 `viewer_id` 為空時為假。
--   5. `tags` 依字串排序。站內評價的 `content` 為內文、文章欄位為空值；站外評價相反。`course_code`、`course_name` 為評價所屬班次目前的課程。`updated_at` 為 `REMARK.updated_at`，作者修改（API-17 的 `expected_updated_at`）與標籤抽取工作（W-28）以它作為讀取當下的版本。
--   6. `sort`：`newest` 依 `published_at` 由新到舊；`likes` 依 `like_count` 由多到少，再依 `published_at` 由新到舊；`avg_score` 依平均分數由高到低，再依 `published_at` 由新到舊。三種最後都依 `remark_id` 由大到小。
-- edge cases:
--   課程沒有評價回傳 0 列；作者帳號已刪除；匿名評價的作者正在查看（`is_mine` 為真，`author_display` 仍為 `匿名`）；站外文章為 Broken 時照常回傳，`article_status` 讓前端標示。
-- test points:
--   匿名評價的任何欄位都沒有作者資訊；Pending、Hidden、Deleted 不出現；`like_count` 與 `REMARK_LIKE` 列數一致；留言數不被標籤數或教師數放大；三種排序與同分時的順序；`viewer_id` 不同時布林欄位正確。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_u04.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
WITH matching_remarks AS (
    SELECT
        r.remark_id,
        r.offering_id,
        r.quality_score,
        r.coolness_score,
        r.sweetness_score,
        r.substance_score,
        (
            r.quality_score + r.coolness_score
            + r.sweetness_score + r.substance_score
        ) / 4.0 AS avg_score,
        r.score_source,
        r.like_count,
        r.published_at,
        r.updated_at,
        CASE
            WHEN ir.remark_id IS NOT NULL THEN 'internal'
            ELSE 'external'
        END AS kind,
        ir.author_id,
        ir.is_anonymous,
        ir.content
    FROM remark AS r
    JOIN course_offering AS offering
        ON offering.offering_id = r.offering_id
    JOIN course AS c
        ON c.course_code = offering.course_code
    LEFT JOIN internal_review AS ir
        ON ir.remark_id = r.remark_id
    WHERE r.status = 'Published'
        AND c.status = 'Active'
        AND c.course_code = %(course_code)s::text
        AND (
            %(offering_id)s::bigint IS NULL
            OR r.offering_id = %(offering_id)s::bigint
        )
        AND (
            %(kind)s::text IS NULL
            OR (%(kind)s::text = 'internal' AND ir.remark_id IS NOT NULL)
            OR (%(kind)s::text = 'external' AND ir.remark_id IS NULL)
        )
        AND (
            %(instructor_id)s::bigint IS NULL
            OR EXISTS (
                SELECT 1
                FROM offering_instructor AS assignment
                WHERE assignment.offering_id = r.offering_id
                    AND assignment.instructor_id = %(instructor_id)s::bigint
            )
        )
        AND (
            %(tag)s::text IS NULL
            OR EXISTS (
                SELECT 1
                FROM remark_tag AS rt
                WHERE rt.remark_id = r.remark_id
                    AND rt.tag = %(tag)s::text
            )
        )
),
page AS (
    SELECT
        matching_remarks.*,
        CASE WHEN %(sort)s::text = 'likes' THEN like_count END AS sort_likes,
        CASE WHEN %(sort)s::text = 'avg_score' THEN avg_score END AS sort_score
    FROM matching_remarks
    ORDER BY sort_likes DESC, sort_score DESC, published_at DESC, remark_id DESC
    LIMIT %(limit)s::int
    OFFSET %(offset)s::int
)
SELECT
    p.remark_id,
    p.kind,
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
    p.quality_score,
    p.coolness_score,
    p.sweetness_score,
    p.substance_score,
    round(p.avg_score, 2) AS avg_score,
    p.score_source::text AS score_source,
    COALESCE(tag_list.tags, ARRAY[]::text[]) AS tags,
    p.like_count::bigint AS like_count,
    visible_comments.comment_count,
    EXISTS (
        SELECT 1
        FROM remark_like AS rl
        WHERE rl.remark_id = p.remark_id
            AND rl.user_id = %(viewer_id)s::bigint
    ) AS liked_by_me,
    EXISTS (
        SELECT 1
        FROM bookmark AS b
        WHERE b.remark_id = p.remark_id
            AND b.user_id = %(viewer_id)s::bigint
    ) AS bookmarked_by_me,
    COALESCE(p.author_id = %(viewer_id)s::bigint, FALSE) AS is_mine,
    p.published_at,
    p.updated_at,
    CASE
        WHEN p.kind = 'external' THEN NULL
        WHEN p.is_anonymous THEN '匿名'
        WHEN author.account_status = 'Deleted' THEN '已刪除的使用者'
        ELSE author.username::text
    END AS author_display,
    p.content::text AS content,
    article.article_id,
    article.platform::text AS platform,
    article.title::text AS article_title,
    article.original_url::text AS article_url,
    article.posted_at AS article_posted_at,
    article.status::text AS article_status
FROM page AS p
JOIN course_offering AS offering
    ON offering.offering_id = p.offering_id
JOIN course AS c
    ON c.course_code = offering.course_code
JOIN course_term AS ct
    ON ct.course_code = offering.course_code
    AND ct.academic_year = offering.academic_year
    AND ct.term = offering.term
LEFT JOIN app_user AS author
    ON author.user_id = p.author_id
LEFT JOIN external_review AS er
    ON er.remark_id = p.remark_id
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
    WHERE assignment.offering_id = p.offering_id
        AND i.status = 'Active'
) AS teachers
CROSS JOIN LATERAL (
    SELECT array_agg(rt.tag::text ORDER BY rt.tag) AS tags
    FROM remark_tag AS rt
    WHERE rt.remark_id = p.remark_id
) AS tag_list
CROSS JOIN LATERAL (
    SELECT count(*) AS comment_count
    FROM comment AS cm
    WHERE cm.remark_id = p.remark_id
        AND cm.status = 'Visible'
) AS visible_comments
ORDER BY p.sort_likes DESC, p.sort_score DESC, p.published_at DESC, p.remark_id DESC;
-- END SQL
