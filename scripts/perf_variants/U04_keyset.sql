-- variant-of: U04
-- author: P11 實作者（wangLJ1015 的 agent）；藍圖 3.0.27 對 H-01 的例外，只限這個檔
-- cursor: like_count=after_like_count, avg_score=after_avg_score, published_at=after_published_at, remark_id=after_remark_id
--
-- keyset 分頁：以上一頁最後一列的排序欄位（游標）取代 OFFSET。其餘和
-- backend/app/sql/queries/U04.sql 完全相同（量測時的版本）。
-- 參數：原查詢的參數（offset 不再使用），加上游標 after_like_count bigint、
-- after_avg_score numeric、after_published_at timestamptz、after_remark_id bigint，
-- 第一頁四個都是空值。API 要改用這個寫法時，API-13 的分頁參數也要跟著改。
-- 這個檔不會被 API 執行；要不要換進 U04 由 MC-Chiang-777 在 J28 決定（H-01）。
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
        -- keyset 分頁：只取排在游標（上一頁最後一列）之後的評價。三種排序都是全部由大到小，
        -- 所以可以用列比較 (a, b, c) < (x, y, z)；第一頁沒有游標（after_remark_id 為空）。
        AND (
            %(after_remark_id)s::bigint IS NULL
            OR (
                %(sort)s::text = 'likes'
                AND (r.like_count::bigint, r.published_at, r.remark_id) < (
                    %(after_like_count)s::bigint,
                    %(after_published_at)s::timestamptz,
                    %(after_remark_id)s::bigint
                )
            )
            OR (
                %(sort)s::text = 'avg_score'
                AND (
                    (
                        r.quality_score + r.coolness_score
                        + r.sweetness_score + r.substance_score
                    ) / 4.0,
                    r.published_at,
                    r.remark_id
                ) < (
                    %(after_avg_score)s::numeric,
                    %(after_published_at)s::timestamptz,
                    %(after_remark_id)s::bigint
                )
            )
            OR (
                %(sort)s::text NOT IN ('likes', 'avg_score')
                AND (r.published_at, r.remark_id) < (
                    %(after_published_at)s::timestamptz,
                    %(after_remark_id)s::bigint
                )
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
