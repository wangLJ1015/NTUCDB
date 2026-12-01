-- id: A01
-- feature: 登入：依帳號或信箱取得使用者
-- owner: wangLJ1015（T1，簡單）
-- api: API-02
-- rules: BR-04、BR-47、BR-48
-- params:
--   login text
-- returns:
--   user_id bigint
--   username text
--   email text
--   password_hash text
--   account_status text
--   admin_id bigint NULL
-- order: 最多一列
-- performance: MVP p95 < 20 ms
-- requirements:
--   1. `login` 與 `username` 完全相同（區分大小寫），或與 `email` 相同（不分大小寫），就回傳該使用者。
--   2. 不論 `account_status` 為何都回傳，由 API 判斷能否登入。
--   3. `admin_id` 為該使用者在 `ADMIN` 中的代號，不是 Admin 時為空值。
-- edge cases:
--   查無資料回傳 0 列；`system` 使用者照常回傳（API 會拒絕）；username 只含英數字與底線、email 必含 `@`，所以同一個 `login` 不會同時命中兩人。
-- test points:
--   用 username 命中；用大小寫不同的 email 命中；查無資料；停權與已刪除的帳號仍回傳；Admin 與非 Admin 的 `admin_id`。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_a01.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
SELECT u.user_id, u.username, u.email, u.password_hash, u.account_status, a.admin_id
FROM app_user AS u
LEFT JOIN admin AS a ON u.user_id = a.user_id
WHERE u.username = %(login)s OR LOWER(u.email) = LOWER(%(login)s)
LIMIT 1;
-- END SQL
