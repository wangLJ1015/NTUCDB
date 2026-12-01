-- id: U07
-- feature: 我的評價、留言、投稿與狀態
-- owner: MC-Chiang-777（T2，中等）
-- api: API-27
-- rules: BR-06、BR-19、BR-24
-- params:
--   user_id bigint
--   item_type text NULL
--   limit int
--   offset int
-- returns:
--   item_type text
--   item_id bigint
--   remark_id bigint NULL
--   course_code text
--   course_name text
--   academic_year smallint
--   term smallint
--   serial_no text
--   status text
--   is_anonymous boolean NULL
--   excerpt text NULL
--   created_at timestamptz
--   updated_at timestamptz NULL
-- order: `created_at` 由新到舊，再依 `item_type`、`item_id` 由大到小；`limit`、`offset`
-- performance: MVP p95 < 100 ms
-- requirements:
--   1. 合併三種項目：該使用者撰寫的站內評價（`item_type = remark`）、留言（`comment`）、投稿的成績（`grade`），各種狀態都要列出，`item_type` 有值時只列該種。
--   2. 評價：`remark_id = item_id`、`is_anonymous` 有值、`excerpt` 為內文前 100 字。留言：`remark_id` 為所屬評價、`excerpt` 為內容前 100 字、`is_anonymous` 為空值。成績：`remark_id`、`is_anonymous`、`excerpt` 為空值，`created_at` 用 `submitted_at`，`updated_at` 用 `reviewed_at`。
--   3. 課程與學期取該項目所屬班次（留言取其評價的班次）目前所屬的課程。
-- test points:
--   三種項目都出現且狀態正確；其他使用者的資料不出現；`item_type` 篩選；排序。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_u07.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
WITH items AS (
    SELECT
        'remark'::text AS item_type,
        r.remark_id AS item_id,
        r.remark_id,
        r.offering_id,
        r.status::text AS status,
        ir.is_anonymous,
        left(ir.content, 100) AS excerpt,
        r.created_at,
        r.updated_at
    FROM internal_review AS ir
    JOIN remark AS r
        ON r.remark_id = ir.remark_id
    WHERE ir.author_id = %(user_id)s::bigint

    UNION ALL

    SELECT
        'comment'::text AS item_type,
        cm.comment_id AS item_id,
        cm.remark_id,
        r.offering_id,
        cm.status::text AS status,
        NULL::boolean AS is_anonymous,
        left(cm.content, 100) AS excerpt,
        cm.created_at,
        cm.updated_at
    FROM comment AS cm
    JOIN remark AS r
        ON r.remark_id = cm.remark_id
    WHERE cm.user_id = %(user_id)s::bigint

    UNION ALL

    SELECT
        'grade'::text AS item_type,
        gr.report_id AS item_id,
        NULL::bigint AS remark_id,
        gr.offering_id,
        gr.status::text AS status,
        NULL::boolean AS is_anonymous,
        NULL::text AS excerpt,
        gr.submitted_at AS created_at,
        gr.reviewed_at AS updated_at
    FROM grade_report AS gr
    WHERE gr.submitter_id = %(user_id)s::bigint
)
SELECT
    items.item_type,
    items.item_id,
    items.remark_id,
    c.course_code::text AS course_code,
    c.course_name::text AS course_name,
    offering.academic_year,
    offering.term,
    offering.serial_no::text AS serial_no,
    items.status,
    items.is_anonymous,
    items.excerpt,
    items.created_at,
    items.updated_at
FROM items
JOIN course_offering AS offering
    ON offering.offering_id = items.offering_id
JOIN course AS c
    ON c.course_code = offering.course_code
WHERE c.status = 'Active'
    AND (
        %(item_type)s::text IS NULL
        OR items.item_type = %(item_type)s::text
    )
ORDER BY items.created_at DESC, items.item_type DESC, items.item_id DESC
LIMIT %(limit)s::int
OFFSET %(offset)s::int;
-- END SQL
