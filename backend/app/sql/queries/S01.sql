-- id: S01
-- feature: 產生 AI 摘要所需的課程資料
-- owner: SuperYoruko（T2，中等）
-- api: API-59、AI 摘要批次
-- rules: BR-24、BR-40、BR-41
-- params:
--   course_code text NULL
--   limit int
--   max_remarks int
-- returns:
--   course_code text
--   course_name text
--   dept_name text
--   credits smallint
--   data_as_of timestamptz
--   summary_version timestamptz NULL
--   avg_quality numeric
--   avg_coolness numeric
--   avg_sweetness numeric
--   avg_substance numeric
--   avg_score numeric
--   internal_count bigint
--   external_count bigint
--   top_tags text[]
--   recent_remarks jsonb
--   grade_summary jsonb
-- order: `course_code` 為空時：先列從未生成過的，再列已失效的（`ai_summary` 為空、時間不為空），其餘依 `ai_summary_updated_at` 由舊到新；同一組內依 `course_code`；套用 `limit`
-- performance: MVP 一批 20 門課 < 2 s
-- requirements:
--   1. `data_as_of`：這次查詢所在交易的開始時間，W-27 寫回時存為新的 `ai_summary_updated_at`。`summary_version`：讀取當下該課程的 `ai_summary_updated_at`（可為空值），W-27 以它做樂觀鎖，該欄位已改變就不寫回（T-07，11/12 裁決 P0-r3 問題 1）。兩者都必須出自同一次讀取。
--   2. `course_code` 有值時只回傳該課程，不論是否需要更新；該課已併入他課或已刪除時回傳 0 列。
--   3. `course_code` 為空時，回傳需要重新生成的最終課程，也就是符合下列任一項者：
--      - 從未生成過（`ai_summary_updated_at` 為空），且至少有一份已公開評價或 Published 成績。
--      - 摘要已失效（`ai_summary` 為空、`ai_summary_updated_at` 不為空），且至少有一份已公開評價或 Published 成績。摘要失效由寫入交易設定，涵蓋跨課移動評價的來源課程（W-16）、整併的目標課程（W-23）與課程、班次主檔中 S01 用到的欄位改變（W-24），這些變動沒有可比對的時間（`transactions.md` 第 5 節）。
--      - 下列任一個時間晚於「`ai_summary_updated_at` 減 5 分鐘」：
--        - 該課曾經公開過的評價（`published_at` 不為空，不論目前狀態）的 `published_at` 或 `updated_at`。這涵蓋新公開、作者修改已公開評價而回到待審（R3）、作者撤回（R9）、AI 標籤寫入（W-28），因為這些動作都會更新 `updated_at`（`data_dictionary.md` REMARK 註）。
--        - 該課評價在 `MODERATION_LOG` 的管理紀錄的 `action_at`（`COMMENT_MODERATION_LOG` 不算，留言不進摘要），涵蓋核准、退回、隱藏、恢復、刪除、移入本課的移動、改分數與標籤、文章下架、課程整併移入的評價。移出本課的評價與只移入成績的整併由上一項「摘要已失效」涵蓋。
--        - 該課成績資料的 `reviewed_at`（涵蓋審核通過、下架 G4，以及 Admin 投稿直接公開，此時 `reviewed_at` 等於 `submitted_at`），以及沒有審核者的 Published 成績（直接公開的第一份）的 `submitted_at`。
--      - 減 5 分鐘的緩衝是為了涵蓋在 `data_as_of` 之前開始、之後才提交的寫入交易（它們的時間早於 `data_as_of`，但上一輪讀不到）；代價是緩衝內的變動最多讓下一輪多生成一次。
--   4. 分數、計數同 U01；`top_tags` 最多 10 個，規則同 U01 要求 7。符合要求 3 但已沒有任何已公開評價與 Published 成績的課程照常回傳（計數為 0、陣列為空），由 W-27 清空摘要。
--   5. `recent_remarks`：最多 `max_remarks` 份已公開評價，依 `published_at` 由新到舊（相同時依 `remark_id` 由大到小），元素為 `{kind, academic_year, term, quality, coolness, sweetness, substance, tags, content, article_title}`；站內有 `content`、站外有 `article_title`。**不得包含任何作者資訊**，匿名或非匿名皆同。
--   6. `grade_summary`：該課每個有 Published 成績的班次取最新一份（BR-39），最多 8 個班次、由新到舊（學年度、學期，相同時依 `offering_id` 由大到小），元素為 `{academic_year, term, class_size, pct}`，`pct` 為十個等第的物件，鍵名與 API 的 `pct` 相同（`a_plus`、`a`、`a_minus`……`f`）。
-- test points:
--   `summary_version` 等於讀取當下的 `ai_summary_updated_at`；需要更新的判定（摘要已失效、新公開、R3 修改回待審、R9 撤回、標籤寫入、管理紀錄、成績審核與下架、直接公開的成績各一；5 分鐘緩衝的邊界；沒有變動的課程不回傳）；資料全部撤下的課程仍回傳；已併入的課程不回傳；`recent_remarks` 沒有作者資訊；成績只取每班次最新一份。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_s01.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL

WITH
-- 1. 篩選需要產生摘要的最終課程
eligible AS (
    SELECT
        c.course_code,
        c.course_name,
        c.credits,
        c.dept_code,
        c.ai_summary,
        c.ai_summary_updated_at,
        CASE
            WHEN c.ai_summary_updated_at IS NULL THEN 0
            WHEN c.ai_summary IS NULL THEN 1
            ELSE 2
        END AS priority
    FROM course c
    WHERE c.status = 'Active'
      AND c.merged_into IS NULL
      AND (
          (
              %(course_code)s::text IS NOT NULL
              AND c.course_code = %(course_code)s::text
          )
          OR (
              %(course_code)s::text IS NULL
              AND (
                  -- 從未生成或已失效，且仍有公開資料
                  (
                      (
                          c.ai_summary_updated_at IS NULL
                          OR c.ai_summary IS NULL
                      )
                      AND (
                          EXISTS (
                              SELECT 1
                              FROM course_offering o
                              JOIN remark r
                                ON r.offering_id = o.offering_id
                              WHERE o.course_code = c.course_code
                                AND r.status = 'Published'
                          )
                          OR EXISTS (
                              SELECT 1
                              FROM course_offering o
                              JOIN grade_report g
                                ON g.offering_id = o.offering_id
                              WHERE o.course_code = c.course_code
                                AND g.status = 'Published'
                          )
                      )
                  )

                  -- 曾公開的評價有所異動
                  OR EXISTS (
                      SELECT 1
                      FROM course_offering o
                      JOIN remark r
                        ON r.offering_id = o.offering_id
                      WHERE o.course_code = c.course_code
                        AND r.published_at IS NOT NULL
                        AND (
                            r.published_at >
                                c.ai_summary_updated_at
                                - INTERVAL '5 minutes'
                            OR r.updated_at >
                                c.ai_summary_updated_at
                                - INTERVAL '5 minutes'
                        )
                  )

                  -- 評價管理紀錄有所異動
                  OR EXISTS (
                      SELECT 1
                      FROM course_offering o
                      JOIN remark r
                        ON r.offering_id = o.offering_id
                      JOIN moderation_log ml
                        ON ml.remark_id = r.remark_id
                      WHERE o.course_code = c.course_code
                        AND ml.action_at >
                            c.ai_summary_updated_at
                            - INTERVAL '5 minutes'
                  )

                  -- 成績審核、下架或直接公開
                  OR EXISTS (
                      SELECT 1
                      FROM course_offering o
                      JOIN grade_report g
                        ON g.offering_id = o.offering_id
                      WHERE o.course_code = c.course_code
                        AND (
                            g.reviewed_at >
                                c.ai_summary_updated_at
                                - INTERVAL '5 minutes'
                            OR (
                                g.status = 'Published'
                                AND g.reviewer_id IS NULL
                                AND g.submitted_at >
                                    c.ai_summary_updated_at
                                    - INTERVAL '5 minutes'
                            )
                        )
                  )
              )
          )
      )
),

-- 2. 按更新優先順序限制批次大小
selected_courses AS (
    SELECT *
    FROM eligible
    ORDER BY
        priority ASC,
        -- 只有第三組（priority = 2）依時間排序；前兩組組內只依 course_code
        CASE WHEN priority = 2 THEN ai_summary_updated_at END ASC,
        course_code ASC
    LIMIT %(limit)s::integer
),

-- 3. 只取得選中課程的公開評價
published AS (
    SELECT
        o.course_code,
        o.academic_year,
        o.term,
        r.*
    FROM selected_courses sc
    JOIN course_offering o
      ON o.course_code = sc.course_code
    JOIN remark r
      ON r.offering_id = o.offering_id
    WHERE r.status = 'Published'
),

-- 4. 分數和數量
review_stats AS (
    SELECT
        p.course_code,
        ROUND(AVG(p.quality_score::numeric), 2)
            AS avg_quality,
        ROUND(AVG(p.coolness_score::numeric), 2)
            AS avg_coolness,
        ROUND(AVG(p.sweetness_score::numeric), 2)
            AS avg_sweetness,
        ROUND(AVG(p.substance_score::numeric), 2)
            AS avg_substance,
        ROUND(AVG(
            (
                p.quality_score::numeric
                + p.coolness_score::numeric
                + p.sweetness_score::numeric
                + p.substance_score::numeric
            ) / 4
        ), 2) AS avg_score,
        COUNT(ir.remark_id)::bigint AS internal_count,
        COUNT(er.remark_id)::bigint AS external_count
    FROM published p
    LEFT JOIN internal_review ir
      ON ir.remark_id = p.remark_id
    LEFT JOIN external_review er
      ON er.remark_id = p.remark_id
    GROUP BY p.course_code
),

-- 5. 統計標籤
tag_frequency AS (
    SELECT
        p.course_code,
        rt.tag::text AS tag,
        COUNT(*) AS tag_count
    FROM published p
    JOIN remark_tag rt
      ON rt.remark_id = p.remark_id
    GROUP BY p.course_code, rt.tag
),

tag_rank AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY course_code
            ORDER BY tag_count DESC, tag ASC
        ) AS rn
    FROM tag_frequency
),

top_tags AS (
    SELECT
        course_code,
        ARRAY_AGG(
            tag ORDER BY tag_count DESC, tag ASC
        ) AS tags
    FROM tag_rank
    WHERE rn <= 10
    GROUP BY course_code
),

-- 6. 最近公開評價的 JSON 內容
recent_rank AS (
    SELECT
        p.*,
        ROW_NUMBER() OVER (
            PARTITION BY p.course_code
            ORDER BY p.published_at DESC, p.remark_id DESC
        ) AS rn
    FROM published p
),

recent_data AS (
    SELECT
        p.course_code,
        JSONB_AGG(
            JSONB_BUILD_OBJECT(
                'kind',
                    CASE
                        WHEN ir.remark_id IS NOT NULL
                        THEN 'internal'
                        ELSE 'external'
                    END,
                'academic_year', p.academic_year,
                'term', p.term,
                'quality', p.quality_score,
                'coolness', p.coolness_score,
                'sweetness', p.sweetness_score,
                'substance', p.substance_score,
                'tags', COALESCE(
                    (
                        SELECT JSONB_AGG(
                            rt.tag ORDER BY rt.tag
                        )
                        FROM remark_tag rt
                        WHERE rt.remark_id = p.remark_id
                    ),
                    '[]'::jsonb
                ),
                'content', ir.content,
                'article_title', ea.title
            )
            ORDER BY p.published_at DESC, p.remark_id DESC
        ) AS recent_remarks
    FROM recent_rank p
    LEFT JOIN internal_review ir
      ON ir.remark_id = p.remark_id
    LEFT JOIN external_review er
      ON er.remark_id = p.remark_id
    LEFT JOIN external_article ea
      ON ea.article_id = er.article_id
    WHERE p.rn <= %(max_remarks)s::integer
    GROUP BY p.course_code
),

-- 7. 每個班次最新的 Published 成績
latest_grade AS (
    SELECT
        o.course_code,
        o.offering_id,
        o.academic_year,
        o.term,
        g.report_id,
        g.class_size,
        g.pct_a_plus,
        g.pct_a,
        g.pct_a_minus,
        g.pct_b_plus,
        g.pct_b,
        g.pct_b_minus,
        g.pct_c_plus,
        g.pct_c,
        g.pct_c_minus,
        g.pct_f,
        ROW_NUMBER() OVER (
            PARTITION BY o.offering_id
            ORDER BY g.submitted_at DESC, g.report_id DESC
        ) AS grade_rank
    FROM selected_courses sc
    JOIN course_offering o
      ON o.course_code = sc.course_code
    JOIN grade_report g
      ON g.offering_id = o.offering_id
    WHERE g.status = 'Published'
),

-- 8. 最多取最新八個有公開成績的班次
grade_rank AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY course_code
            ORDER BY
                academic_year DESC,
                term DESC,
                offering_id DESC
        ) AS offering_rank
    FROM latest_grade
    WHERE grade_rank = 1
),

grade_data AS (
    SELECT
        course_code,
        JSONB_AGG(
            JSONB_BUILD_OBJECT(
                'academic_year', academic_year,
                'term', term,
                'class_size', class_size,
                'pct', JSONB_BUILD_OBJECT(
                    'a_plus', pct_a_plus,
                    'a', pct_a,
                    'a_minus', pct_a_minus,
                    'b_plus', pct_b_plus,
                    'b', pct_b,
                    'b_minus', pct_b_minus,
                    'c_plus', pct_c_plus,
                    'c', pct_c,
                    'c_minus', pct_c_minus,
                    'f', pct_f
                )
            )
            ORDER BY
                academic_year DESC,
                term DESC,
                offering_id DESC
        ) AS grade_summary
    FROM grade_rank
    WHERE offering_rank <= 8
    GROUP BY course_code
)

-- 9. 最終輸出
SELECT
    sc.course_code::text AS course_code,
    sc.course_name::text AS course_name,
    d.dept_name::text AS dept_name,
    sc.credits::smallint AS credits,

    TRANSACTION_TIMESTAMP() AS data_as_of,
    sc.ai_summary_updated_at AS summary_version,

    rs.avg_quality,
    rs.avg_coolness,
    rs.avg_sweetness,
    rs.avg_substance,
    rs.avg_score,

    COALESCE(rs.internal_count, 0)::bigint
        AS internal_count,
    COALESCE(rs.external_count, 0)::bigint
        AS external_count,

    COALESCE(tt.tags, ARRAY[]::text[]) AS top_tags,

    COALESCE(rd.recent_remarks, '[]'::jsonb)
        AS recent_remarks,

    COALESCE(gd.grade_summary, '[]'::jsonb)
        AS grade_summary

FROM selected_courses sc
JOIN department d
  ON d.dept_code = sc.dept_code
LEFT JOIN review_stats rs
  ON rs.course_code = sc.course_code
LEFT JOIN top_tags tt
  ON tt.course_code = sc.course_code
LEFT JOIN recent_data rd
  ON rd.course_code = sc.course_code
LEFT JOIN grade_data gd
  ON gd.course_code = sc.course_code

ORDER BY
    sc.priority ASC,
    CASE WHEN sc.priority = 2 THEN sc.ai_summary_updated_at END ASC,
    sc.course_code ASC;

-- END SQL
