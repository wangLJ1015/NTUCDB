-- id: D03
-- feature: 〔示範〕各帳號狀態的使用者名單
-- owner: agent（示範查詢，不在 docs/spec/query_catalog.md 內，只用來驗證測試機制）
-- params:
--   created_since timestamptz NULL
-- returns:
--   account_status text
--   user_count bigint
--   share numeric
--   first_created_at timestamptz
--   users jsonb
-- order: `user_count` 由多到少、`account_status`
-- requirements:
--   1. 只看 `created_at` 不早於 `created_since` 的使用者；`created_since` 為空值時看全部。
--   2. 每列是一種帳號狀態；`share` 是該狀態的人數占上述使用者的比例，四捨五入到小數第二位。
--   3. `first_created_at` 是該狀態最早的建立時間。
--   4. `users` 是 JSON 陣列，依 `user_id` 排序，元素為 `{user_id, username, created_at}`。
-- tests: backend/tests/queries/test_mechanism.py
-- BEGIN SQL
WITH picked AS (
    SELECT user_id, username, account_status, created_at
    FROM app_user
    WHERE %(created_since)s::timestamptz IS NULL OR created_at >= %(created_since)s
)
SELECT
    account_status::text AS account_status,
    count(*) AS user_count,
    round(count(*)::numeric / (SELECT count(*) FROM picked), 2) AS share,
    min(created_at) AS first_created_at,
    jsonb_agg(
        jsonb_build_object('user_id', user_id, 'username', username, 'created_at', created_at)
        ORDER BY user_id
    ) AS users
FROM picked
GROUP BY account_status
ORDER BY user_count DESC, account_status
-- END SQL
