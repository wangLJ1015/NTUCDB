-- id: X05
-- feature: 標籤共現與分數關聯
-- owner: MC-Chiang-777（T3，困難）
-- api: API-60
-- rules: BR-16、BR-17
-- params:
--   min_pair_count int
--   kind text NULL
--   limit int
-- returns:
--   tag_a text
--   tag_b text
--   pair_count bigint
--   tag_a_count bigint
--   tag_b_count bigint
--   lift numeric
--   avg_score_with_pair numeric
--   avg_score_overall numeric
--   score_diff numeric
-- order: `lift` 由大到小、`pair_count` 由多到少、`tag_a`、`tag_b`；套用 `limit`
-- performance: perf 中位數 < 3 s
-- requirements:
--   1. 母體 N：至少有一個標籤的已公開評價（`kind` 有值時只看該種）。
--   2. `tag_a_count`、`tag_b_count`：母體中帶有該標籤的評價數；`pair_count`：同時帶有兩個標籤的評價數。每一對只出現一次，`tag_a` 依位元組順序（C collation）小於 `tag_b`。
--   3. `lift` = `pair_count × N ÷ (tag_a_count × tag_b_count)`，四捨五入到小數第四位。
--   4. `avg_score_with_pair`：同時帶有兩個標籤的評價的平均分數；`avg_score_overall`：母體的平均分數；`score_diff` 為兩者相減。
--   5. 只回傳 `pair_count ≥ min_pair_count` 的組合。
-- test points:
--   每對只出現一次；lift 與 Python 計算一致；沒有標籤的評價不在母體；`kind` 篩選同時影響母體與計數。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_x05.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
WITH population AS (
    SELECT
        r.remark_id,
        (
            r.quality_score + r.coolness_score
            + r.sweetness_score + r.substance_score
        ) / 4.0 AS score
    FROM remark AS r
    WHERE r.status = 'Published'
        AND EXISTS (
            SELECT 1
            FROM remark_tag AS rt
            WHERE rt.remark_id = r.remark_id
        )
        AND (
            %(kind)s::text IS NULL
            OR (
                %(kind)s::text = 'internal'
                AND EXISTS (
                    SELECT 1
                    FROM internal_review AS ir
                    WHERE ir.remark_id = r.remark_id
                )
            )
            OR (
                %(kind)s::text = 'external'
                AND EXISTS (
                    SELECT 1
                    FROM external_review AS er
                    WHERE er.remark_id = r.remark_id
                )
            )
        )
),
population_stats AS (
    SELECT
        count(*) AS population_size,
        avg(score) AS overall_mean
    FROM population
),
tagged_remarks AS (
    SELECT
        p.remark_id,
        p.score,
        rt.tag::text COLLATE "C" AS tag
    FROM population AS p
    JOIN remark_tag AS rt ON rt.remark_id = p.remark_id
),
tag_counts AS (
    SELECT tag, count(*) AS tag_count
    FROM tagged_remarks
    GROUP BY tag
),
pair_stats AS (
    SELECT
        a.tag AS tag_a,
        b.tag AS tag_b,
        count(*) AS pair_count,
        avg(a.score) AS pair_mean
    FROM tagged_remarks AS a
    JOIN tagged_remarks AS b
        ON b.remark_id = a.remark_id
        AND a.tag < b.tag
    GROUP BY a.tag, b.tag
    HAVING count(*) >= %(min_pair_count)s::int
)
SELECT
    pair.tag_a,
    pair.tag_b,
    pair.pair_count,
    a.tag_count AS tag_a_count,
    b.tag_count AS tag_b_count,
    round(
        (pair.pair_count::numeric * pop.population_size)
        / (a.tag_count::numeric * b.tag_count),
        4
    ) AS lift,
    round(pair.pair_mean, 2) AS avg_score_with_pair,
    round(pop.overall_mean, 2) AS avg_score_overall,
    round(pair.pair_mean - pop.overall_mean, 2) AS score_diff
FROM pair_stats AS pair
JOIN tag_counts AS a ON a.tag = pair.tag_a
JOIN tag_counts AS b ON b.tag = pair.tag_b
CROSS JOIN population_stats AS pop
ORDER BY lift DESC, pair.pair_count DESC, pair.tag_a, pair.tag_b
LIMIT %(limit)s::int;
-- END SQL
