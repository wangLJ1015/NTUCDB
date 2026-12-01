-- id: B04
-- feature: 管理紀錄查詢
-- owner: wangLJ1015（T2，中等）
-- api: API-46
-- rules: BR-45、BR-58
-- params:
--   target_type text NULL
--   admin_id bigint NULL
--   action text NULL
--   remark_id bigint NULL
--   comment_id bigint NULL
--   course_code text NULL
--   from_time timestamptz NULL
--   to_time timestamptz NULL
--   limit int
--   offset int
-- returns:
--   target_type text
--   log_id bigint
--   action text
--   reason text NULL
--   action_at timestamptz
--   admin_id bigint
--   admin_username text
--   remark_id bigint
--   comment_id bigint NULL
--   kind text
--   course_code text
--   course_name text
-- order: `action_at` 由新到舊，再依 `target_type`、`log_id` 由大到小；`limit`、`offset`
-- performance: MVP p95 < 200 ms
-- requirements:
--   1. 合併兩張管理紀錄表（11/12 補充修訂，R-10）：`MODERATION_LOG` 的每一列 `target_type = remark`、`comment_id` 為空值；`COMMENT_MODERATION_LOG` 的每一列 `target_type = comment`，`remark_id` 為該留言所屬的評價。`target_type` 有值時只列該種。兩張表的 `log_id` 各自編號，只在同一種 `target_type` 內唯一。
--   2. 各條件有值時同時套用；`remark_id` 對兩種紀錄都適用（留言的紀錄以所屬評價比對），`comment_id` 有值時只會列出留言的紀錄；`action` 依字面比對，`Hide`、`Restore` 兩種紀錄都有，需要時與 `target_type` 一起用。時間範圍包含 `from_time`、不包含 `to_time`。
--   3. `kind`、`course_code`、`course_name` 指該評價（留言的紀錄則為留言所屬的評價）目前所屬班次的課程。
-- test points:
--   兩種紀錄合併後的順序（同一時間時依 `target_type`、`log_id`）；`target_type`、`comment_id`、`action` 的篩選；兩張表 `log_id` 相同時都出現且不互相覆蓋；時間邊界；整併後以新課程查得到舊紀錄。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_b04.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
SELECT
    logs.target_type,
    logs.log_id,
    logs.action,
    logs.reason,
    logs.action_at,
    logs.admin_id,
    logs.admin_username,
    logs.remark_id,
    logs.comment_id,
    logs.kind,
    logs.course_code,
    logs.course_name
FROM (
    SELECT
        'remark'::text AS target_type,
        ml.log_id,
        ml.action::text AS action,
        ml.reason::text AS reason,
        ml.action_at,
        ml.admin_id,
        au.username::text AS admin_username,
        ml.remark_id,
        NULL::bigint AS comment_id,
        CASE WHEN ir.remark_id IS NOT NULL THEN 'internal' ELSE 'external' END AS kind,
        c.course_code::text AS course_code,
        c.course_name::text AS course_name
    FROM moderation_log AS ml
    JOIN admin AS a ON a.admin_id = ml.admin_id
    JOIN app_user AS au ON au.user_id = a.user_id
    JOIN remark AS r ON r.remark_id = ml.remark_id
    LEFT JOIN internal_review AS ir ON ir.remark_id = r.remark_id
    JOIN course_offering AS o ON o.offering_id = r.offering_id
    JOIN course AS c ON c.course_code = o.course_code

    UNION ALL

    SELECT
        'comment'::text,
        cml.log_id,
        cml.action::text,
        cml.reason::text,
        cml.action_at,
        cml.admin_id,
        au.username::text,
        cm.remark_id,
        cml.comment_id,
        CASE WHEN ir.remark_id IS NOT NULL THEN 'internal' ELSE 'external' END,
        c.course_code::text,
        c.course_name::text
    FROM comment_moderation_log AS cml
    JOIN admin AS a ON a.admin_id = cml.admin_id
    JOIN app_user AS au ON au.user_id = a.user_id
    JOIN comment AS cm ON cm.comment_id = cml.comment_id
    JOIN remark AS r ON r.remark_id = cm.remark_id
    LEFT JOIN internal_review AS ir ON ir.remark_id = r.remark_id
    JOIN course_offering AS o ON o.offering_id = r.offering_id
    JOIN course AS c ON c.course_code = o.course_code
) AS logs
WHERE (%(target_type)s::text IS NULL OR logs.target_type = %(target_type)s::text)
  AND (%(admin_id)s::bigint IS NULL OR logs.admin_id = %(admin_id)s::bigint)
  AND (%(action)s::text IS NULL OR logs.action = %(action)s::text)
  AND (%(remark_id)s::bigint IS NULL OR logs.remark_id = %(remark_id)s::bigint)
  AND (%(comment_id)s::bigint IS NULL OR logs.comment_id = %(comment_id)s::bigint)
  AND (%(course_code)s::text IS NULL OR logs.course_code = %(course_code)s::text)
  AND (%(from_time)s::timestamptz IS NULL OR logs.action_at >= %(from_time)s::timestamptz)
  AND (%(to_time)s::timestamptz IS NULL OR logs.action_at < %(to_time)s::timestamptz)
ORDER BY logs.action_at DESC, logs.target_type DESC, logs.log_id DESC
LIMIT %(limit)s OFFSET %(offset)s
-- END SQL
