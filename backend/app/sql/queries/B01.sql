-- id: B01
-- feature: 待審評價佇列
-- owner: wangLJ1015（T2，中等）
-- api: API-29
-- rules: BR-19、BR-22、BR-24、BR-45
-- params:
--   status text
--   kind text NULL
--   course_code text NULL
--   viewer_user_id bigint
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
--   status text
--   created_at timestamptz
--   is_own boolean
--   last_log_action text NULL
--   last_log_at timestamptz NULL
--   last_log_reason text NULL
-- order: `status = Pending` 時依 `updated_at` 由舊到新（先送先審）；其他狀態依 `updated_at` 由新到舊；最後依 `remark_id`；`limit`、`offset`
-- performance: MVP p95 < 200 ms
-- requirements:
--   1. 回傳指定狀態的評價（站內與站外），`kind`、`course_code` 有值時套用。
--   2. `is_own`：站內評價的作者是 `viewer_user_id`（前端據此停用核准與退回）。
--   3. `author_display` 依通用要求 10，Admin 也看不到匿名作者。
--   4. `last_log_*`：該評價最近一筆管理紀錄（依 `action_at`、`log_id`），沒有時為空值。
--   5. `published_at` 從未公開過時為空值（U04 欄位允許空值的例外）。
-- test points:
--   Pending 佇列順序；`is_own`；匿名；最近一筆紀錄的判定。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_b01.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
SELECT
    r.remark_id,
    CASE WHEN ir.remark_id IS NOT NULL THEN 'internal' ELSE 'external' END AS kind,
    c.course_code,
    c.course_name,
    o.offering_id,
    o.academic_year,
    o.term,
    o.serial_no,
    o.class_code,
    ct.course_name AS offering_course_name,
    ARRAY(
        SELECT oi.instructor_id
        FROM offering_instructor AS oi
        WHERE oi.offering_id = o.offering_id
        ORDER BY oi.instructor_id
    ) AS instructor_ids,
    ARRAY(
        SELECT i.instructor_name::text
        FROM offering_instructor AS oi
        JOIN instructor AS i ON i.instructor_id = oi.instructor_id
        WHERE oi.offering_id = o.offering_id
        ORDER BY oi.instructor_id
    ) AS instructor_names,
    r.quality_score,
    r.coolness_score,
    r.sweetness_score,
    r.substance_score,
    ROUND(
        (r.quality_score + r.coolness_score + r.sweetness_score + r.substance_score)::numeric / 4,
        2
    ) AS avg_score,
    r.score_source,
    ARRAY(
        SELECT rt.tag::text
        FROM remark_tag AS rt
        WHERE rt.remark_id = r.remark_id
        ORDER BY rt.tag
    ) AS tags,
    r.like_count::bigint AS like_count,
    (
        SELECT COUNT(*)
        FROM comment AS cm
        WHERE cm.remark_id = r.remark_id
          AND cm.status = 'Visible'
    ) AS comment_count,
    EXISTS (
        SELECT 1
        FROM remark_like AS rl
        WHERE rl.remark_id = r.remark_id
          AND rl.user_id = %(viewer_user_id)s
    ) AS liked_by_me,
    EXISTS (
        SELECT 1
        FROM bookmark AS b
        WHERE b.remark_id = r.remark_id
          AND b.user_id = %(viewer_user_id)s
    ) AS bookmarked_by_me,
    COALESCE(ir.author_id = %(viewer_user_id)s, false) AS is_mine,
    r.published_at,
    r.updated_at,
    CASE
        WHEN ir.remark_id IS NULL THEN NULL
        WHEN ir.is_anonymous THEN '匿名'
        WHEN u.account_status = 'Deleted' THEN '已刪除的使用者'
        ELSE u.username::text
    END AS author_display,
    ir.content,
    ea.article_id,
    ea.platform,
    ea.title AS article_title,
    ea.original_url AS article_url,
    ea.posted_at AS article_posted_at,
    ea.status AS article_status,
    r.status,
    r.created_at,
    COALESCE(ir.author_id = %(viewer_user_id)s, false) AS is_own,
    last_log.action AS last_log_action,
    last_log.action_at AS last_log_at,
    last_log.reason AS last_log_reason
FROM remark AS r
JOIN course_offering AS o ON o.offering_id = r.offering_id
JOIN course AS c ON c.course_code = o.course_code
JOIN course_term AS ct
    ON ct.course_code = o.course_code
    AND ct.academic_year = o.academic_year
    AND ct.term = o.term
LEFT JOIN internal_review AS ir ON ir.remark_id = r.remark_id
LEFT JOIN app_user AS u ON u.user_id = ir.author_id
LEFT JOIN external_review AS er ON er.remark_id = r.remark_id
LEFT JOIN external_article AS ea ON ea.article_id = er.article_id
LEFT JOIN LATERAL (
    SELECT ml.action, ml.action_at, ml.reason
    FROM moderation_log AS ml
    WHERE ml.remark_id = r.remark_id
    ORDER BY ml.action_at DESC, ml.log_id DESC
    LIMIT 1
) AS last_log ON true
WHERE r.status = %(status)s
  AND (
      %(kind)s::text IS NULL
      OR (%(kind)s::text = 'internal' AND ir.remark_id IS NOT NULL)
      OR (%(kind)s::text = 'external' AND er.remark_id IS NOT NULL)
  )
  AND (%(course_code)s::text IS NULL OR o.course_code = %(course_code)s::text)
ORDER BY
    CASE WHEN %(status)s = 'Pending' THEN r.updated_at END ASC,
    CASE WHEN %(status)s <> 'Pending' THEN r.updated_at END DESC,
    r.remark_id
LIMIT %(limit)s OFFSET %(offset)s
-- END SQL
