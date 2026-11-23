-- id: A02
-- feature: 目前使用者、狀態與 Admin 身分
-- owner: wangLJ1015（T1，簡單）
-- api: 所有需登入的端點、API-04
-- rules: BR-03、BR-04、BR-46
-- params:
--   user_id bigint
-- returns:
--   user_id bigint
--   username text
--   email text
--   account_status text
--   created_at timestamptz
--   admin_id bigint NULL
-- order: 最多一列
-- performance: MVP p95 < 10 ms（每個需登入的請求都會執行）
-- requirements:
--   1. 回傳該 `user_id` 的使用者；`admin_id` 同 A01。
--   2. 不回傳 `password_hash`。
-- edge cases:
--   不存在回傳 0 列；停權的 Admin 仍回傳 `admin_id`（由 API 依狀態擋下）。
-- test points:
--   一般使用者、Admin、停權、不存在、回傳欄位中沒有密碼雜湊。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_a02.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
SELECT u.user_id, u.username, u.email, u.account_status, u.created_at, a.admin_id
FROM app_user AS u
LEFT JOIN admin AS a ON u.user_id = a.user_id
WHERE u.user_id = %(user_id)s
LIMIT 1;
-- END SQL
