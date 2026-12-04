-- id: X04
-- feature: 審核時效與待審積壓
-- owner: wangLJ1015（T3，困難）
-- api: API-60
-- rules: BR-22、BR-38、BR-45
-- params:
--   from_time timestamptz
--   to_time timestamptz
--   bucket text
-- returns:
--   period_start timestamptz
--   item_type text
--   decided_count bigint
--   approved_count bigint
--   approve_rate numeric NULL
--   median_latency_hours numeric NULL
--   p90_latency_hours numeric NULL
--   backlog_at_end bigint
-- order: `period_start`、`item_type`；不分頁
-- performance: MVP 中位數 < 3 s
-- requirements:
--   1. 以台北時間（`Asia/Taipei`）把 `from_time`～`to_time` 切成 `bucket`（`day` 或 `week`，週從星期一開始）的連續區間，第一個區間從 `from_time` 所在的那一天（或那一週）的開頭起算；沒有任何審核的區間也要回傳，每個區間對 `remark`、`grade` 各一列。
--   2. 站內評價（`item_type = remark`）：每份評價的第一筆 `Approve` 或 `Reject` 紀錄算一次審核，落在 `action_at` 所在的區間；時效 = 該紀錄的 `action_at` − 評價的 `created_at`。作者修改後的再次審核不計入（已知限制，報告中說明）。
--   3. 成績（`item_type = grade`）：有 `reviewed_at` 的成績資料算一次審核，落在 `reviewed_at` 所在的區間；時效 = `reviewed_at − submitted_at`。直接公開的不計入：沒有審核者的第一份，以及審核者的 `user_id`（經 `ADMIN` 對應）等於 `submitter_id` 的 Admin 投稿（Q-04；辨識方式依 11/12 補充修訂 R-07，不以 `reviewed_at = submitted_at` 判斷）。R-13 禁止 Admin 核准或退回自己的投稿，所以審核（G2、G3）的審核者一定不是投稿者，這個條件不會誤把真正的審核排除。已知限制：下架（G4）會覆寫 `reviewer_id`、`reviewed_at`，所以被其他 Admin 下架的成績一律算成一次審核，原本直接公開的也無法再辨識；Admin 下架自己投稿的成績時，仍會被辨識為直接公開。
--   4. `approved_count`：評價為 `Approve`、成績為審核後 Published。`approve_rate` = `approved_count ÷ decided_count`，四捨五入到小數第四位，沒有審核時為空值。
--   5. `median_latency_hours`、`p90_latency_hours`：區間內時效的中位數與第 90 百分位（連續內插），以小時表示，四捨五入到小數第二位。
--   6. `backlog_at_end`：區間結束時仍待審的數量。評價：`created_at` 早於區間結束，且第一筆審核紀錄晚於區間結束或不存在（不存在時排除目前為 Deleted 的）。成績：`submitted_at` 早於區間結束、不是直接公開的（定義同要求 3），且 `reviewed_at` 晚於區間結束或為空值。已知限制：同要求 3，原本直接公開、後來被下架的成績，會在「送出到下架」期間被算成待審（實際上當時是公開的）；schema 沒有記錄下架前的狀態，報告中說明。
-- test points:
--   跨日界線的台北時間；沒有審核的區間；第一筆審核的判定；直接公開的成績（第一份與 Admin 投稿）不計入；積壓在區間邊界的計算。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_x04.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
WITH params AS (
    -- 在台北的當地時間（timestamp without time zone）上截斷與遞增，
    -- 區間邊界才會是台北的午夜，也不受 session 的 TimeZone 影響。
    SELECT
        date_trunc(%(bucket)s::text, %(from_time)s::timestamptz AT TIME ZONE 'Asia/Taipei') AS local_start,
        %(to_time)s::timestamptz AT TIME ZONE 'Asia/Taipei' AS local_end,
        CASE WHEN %(bucket)s::text = 'week' THEN interval '7 days' ELSE interval '1 day' END AS step
),
buckets AS (
    -- 要求 1：連續的區間，沒有審核的區間也保留。
    SELECT
        gs AT TIME ZONE 'Asia/Taipei' AS period_start,
        (gs + p.step) AT TIME ZONE 'Asia/Taipei' AS period_end
    FROM params AS p
    CROSS JOIN generate_series(p.local_start, p.local_end, p.step) AS gs
    WHERE gs AT TIME ZONE 'Asia/Taipei' < %(to_time)s::timestamptz
),
first_decisions AS (
    -- 要求 2：每份評價只取最早一筆 Approve 或 Reject；作者修改後的再次審核不計入。
    SELECT DISTINCT ON (ml.remark_id)
        ml.remark_id,
        ml.action,
        ml.action_at
    FROM moderation_log AS ml
    WHERE ml.action IN ('Approve', 'Reject')
    ORDER BY ml.remark_id, ml.action_at, ml.log_id
),
items AS (
    -- 每個待審項目一列：送出時間、審核時間（未審核為空值）、是否通過、
    -- 以及未審核時是否算積壓（要求 6：作者已刪除的評價不算）。
    SELECT
        'remark'::text AS item_type,
        r.created_at AS opened_at,
        fd.action_at AS decided_at,
        fd.action = 'Approve' AS approved,
        r.status <> 'Deleted' AS open_counts
    FROM internal_review AS ir
    JOIN remark AS r ON r.remark_id = ir.remark_id
    LEFT JOIN first_decisions AS fd ON fd.remark_id = r.remark_id

    UNION ALL

    -- 要求 3：直接公開的成績不計入——沒有審核者的第一份，
    -- 以及審核者（經 admin 對應到 user_id）就是投稿者的 Admin 投稿。
    SELECT
        'grade'::text,
        g.submitted_at,
        g.reviewed_at,
        g.status = 'Published',
        true
    FROM grade_report AS g
    LEFT JOIN admin AS a ON a.admin_id = g.reviewer_id
    WHERE NOT (g.reviewer_id IS NULL AND g.status = 'Published')
      AND (a.user_id IS NULL OR a.user_id <> g.submitter_id)
),
decided AS (
    -- 每個區間 × 項目類型一列；外部連接保留沒有審核的區間。
    -- 時效先保持為時間間隔，百分位直接在間隔上連續內插，最後才換成小時。
    SELECT
        b.period_start,
        t.item_type,
        COUNT(i.decided_at) AS decided_count,
        COUNT(*) FILTER (WHERE i.approved) AS approved_count,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY i.decided_at - i.opened_at) AS median_latency,
        percentile_cont(0.9) WITHIN GROUP (ORDER BY i.decided_at - i.opened_at) AS p90_latency
    FROM buckets AS b
    CROSS JOIN (VALUES ('grade'::text), ('remark'::text)) AS t (item_type)
    LEFT JOIN items AS i
        ON i.item_type = t.item_type
       AND i.decided_at >= b.period_start
       AND i.decided_at < b.period_end
    GROUP BY b.period_start, t.item_type
)
SELECT
    d.period_start,
    d.item_type,
    d.decided_count,
    d.approved_count,
    ROUND(d.approved_count::numeric / NULLIF(d.decided_count, 0), 4) AS approve_rate,
    ROUND(EXTRACT(EPOCH FROM d.median_latency) / 3600, 2) AS median_latency_hours,
    ROUND(EXTRACT(EPOCH FROM d.p90_latency) / 3600, 2) AS p90_latency_hours,
    -- 要求 6：區間結束時仍待審的數量。
    (
        SELECT COUNT(*)
        FROM items AS i
        WHERE i.item_type = d.item_type
          AND i.opened_at < b.period_end
          AND CASE
                  WHEN i.decided_at IS NULL THEN i.open_counts
                  ELSE i.decided_at >= b.period_end
              END
    ) AS backlog_at_end
FROM decided AS d
JOIN buckets AS b ON b.period_start = d.period_start
ORDER BY d.period_start, d.item_type
-- END SQL
