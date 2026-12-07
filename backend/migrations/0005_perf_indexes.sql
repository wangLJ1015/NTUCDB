-- 0005：P11 依量測採用的效能索引（docs/report/performance.md 第 4 節；資料字典「實作約定」
-- 的索引列：效能用的索引在 P11 依量測另外加，記在 performance.md）。
--
-- 每個索引都要有量測依據：候選索引與量測程序在 scripts/perf.py（CANDIDATES、ADOPTED），
-- 這裡的語句必須和 ADOPTED 的 DDL 一字不差（scripts/tests/test_perf.py 會比對）。
-- 可以重複執行（IF NOT EXISTS）。

-- I1：已公開評價的 partial + covering 索引。U01、X01、X02 彙總分數時只讀這個索引
-- （index-only scan），不必讀 remark 的資料頁；不含 like_count，按讚更新 like_count 仍可 HOT。
CREATE INDEX IF NOT EXISTS ix_remark_published_offering_scores ON remark (offering_id) INCLUDE (remark_id, quality_score, coolness_score, sweetness_score, substance_score) WHERE status = 'Published';
