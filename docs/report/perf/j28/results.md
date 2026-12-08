# P11 量測結果（scripts/perf.py export 產生，勿手動修改）

說明與結論見 [`../../performance.md`](../../performance.md)。時間單位為毫秒。「指標」依 query_catalog.md 1.1：使用者操作的查詢（U）是暖機後連續 20 次資料庫端執行時間（EXPLAIN ANALYZE TIMING OFF 的 Execution Time）的 p95，分析查詢（X）是 7 次的中位數，「達標」以指標和目標比較。「中位數」「最小～最大」也是資料庫端時間；「TIMING ON」是另外一次含各節點計時的 EXPLAIN ANALYZE；「用戶端」是不加 EXPLAIN 直接執行（含網路往返）的中位數與 p95。shared 與 temp 的頁數（每頁 8 KiB）是各次的中位數。

- commit：`03526f7bcbc89d8185656b4a0b9ad685c5672fdc`（dirty：False）
- PostgreSQL：18.7 (1a43115)
- 案例參數：`{"top_course": "PHIM7005", "typical_course": "Music5127", "top_instructor": 2417, "viewer_id": 3004}`

## 讀取

| 案例 | 設定 | 寫法 | 指標 | 目標 | 達標 | 中位數 | 最小～最大 | TIMING ON | 用戶端中位數 | 用戶端 p95 | shared hit | shared read | temp read | temp written | 用到的索引 | heap fetches |
|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|
| U04-top-newest | baseline | 原查詢 | p95 23.3 | 300.0 | 是 | 21.2 | 20.5～23.4 | 23.9 | 134.9 | 238.5 | 36,536 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest | baseline | `U04_keyset`（結果相同） | p95 24.5 | 300.0 | 是 | 21.2 | 20.4～25.3 | 27.3 | 132.2 | 249.0 | 36,536 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest | adopted | 原查詢 | p95 21.9 | 300.0 | 是 | 20.3 | 19.6～23.9 | 22.1 | 120.6 | 208.0 | 35,562 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest | adopted | `U04_keyset`（結果相同） | p95 19.4 | 300.0 | 是 | 18.9 | 18.5～21.1 | 21.1 | 105.3 | 185.6 | 35,562 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-likes-p10 | baseline | 原查詢 | p95 26.9 | 300.0 | 是 | 22.5 | 21.8～27.4 | 27.2 | 135.5 | 142.0 | 36,791 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-likes-p10 | baseline | `U04_keyset`（結果相同） | p95 22.9 | 300.0 | 是 | 21.0 | 20.3～27.8 | 22.7 | 134.1 | 234.4 | 35,874 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-likes-p10 | adopted | 原查詢 | p95 26.4 | 300.0 | 是 | 21.3 | 20.6～30.0 | 26.0 | 121.3 | 124.5 | 35,817 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-likes-p10 | adopted | `U04_keyset`（結果相同） | p95 19.3 | 300.0 | 是 | 19.0 | 18.4～20.7 | 20.8 | 107.9 | 187.3 | 34,900 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-score-p10 | baseline | 原查詢 | p95 27.0 | 300.0 | 是 | 24.3 | 23.7～28.1 | 26.7 | 139.1 | 143.2 | 36,738 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-score-p10 | baseline | `U04_keyset`（結果相同） | p95 25.9 | 300.0 | 是 | 22.9 | 22.4～29.1 | 25.3 | 133.1 | 149.2 | 35,821 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-score-p10 | adopted | 原查詢 | p95 26.5 | 300.0 | 是 | 22.7 | 22.3～26.8 | 24.6 | 127.3 | 132.8 | 35,764 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-score-p10 | adopted | `U04_keyset`（結果相同） | p95 21.0 | 300.0 | 是 | 20.8 | 20.5～21.0 | 22.9 | 116.1 | 125.2 | 34,847 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest-p100 | baseline | 原查詢 | p95 26.4 | — | — | 23.4 | 22.7～30.2 | 26.6 | 141.1 | 142.6 | 36,748 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest-p100 | baseline | `U04_keyset`（結果相同） | p95 20.0 | — | — | 17.5 | 17.0～21.3 | 21.7 | 131.3 | 160.2 | 28,631 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest-p100 | adopted | 原查詢 | p95 22.1 | — | — | 21.7 | 21.2～23.2 | 23.6 | 126.3 | 137.7 | 35,774 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest-p100 | adopted | `U04_keyset`（結果相同） | p95 16.5 | — | — | 15.8 | 15.4～16.6 | 17.1 | 107.4 | 109.0 | 27,657 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-typical-newest | baseline | 原查詢 | p95 2.1 | 300.0 | 是 | 1.9 | 1.8～2.2 | 2.0 | 105.7 | 106.9 | 747 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-typical-newest | baseline | `U04_keyset`（結果相同） | p95 2.1 | 300.0 | 是 | 1.9 | 1.8～2.3 | 2.0 | 105.7 | 107.0 | 747 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-typical-newest | adopted | 原查詢 | p95 2.2 | 300.0 | 是 | 1.9 | 1.8～2.2 | 2.0 | 91.9 | 99.4 | 745 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-typical-newest | adopted | `U04_keyset`（結果相同） | p95 1.2 | 300.0 | 是 | 1.0 | 1.0～1.4 | 1.1 | 83.2 | 85.4 | 745 | 0 | 0 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U01-all | baseline | 原查詢 | p95 589.3 | 300.0 | **否** | 576.6 | 561.5～598.7 | 669.9 | 658.4 | 1,072.3 | 20,416 | 0 | 3,411 | 3,788 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_department、pk_internal_review | 0 |
| U01-all | baseline | `U01_page_tags`（結果相同） | p95 97.7 | 300.0 | 是 | 91.4 | 88.6～102.5 | 117.4 | 193.3 | 297.5 | 13,491 | 0 | 0 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_offering_id、pk_remark_tag | 0 |
| U01-all | adopted | 原查詢 | p95 665.8 | 300.0 | **否** | 596.0 | 571.2～736.4 | 710.8 | 636.4 | 715.2 | 17,403 | 0 | 3,411 | 3,788 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_course、pk_department、pk_internal_review | 0 |
| U01-all | adopted | `U01_page_tags`（結果相同） | p95 85.6 | 300.0 | 是 | 81.4 | 80.2～91.7 | 105.1 | 159.5 | 237.7 | 10,513 | 0 | 0 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_remark_tag | 0 |
| U01-q | baseline | 原查詢 | p95 614.4 | 300.0 | **否** | 573.3 | 556.0～772.7 | 669.7 | 640.0 | 656.6 | 20,332 | 0 | 3,411 | 3,788 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_department、pk_internal_review | 0 |
| U01-q | baseline | `U01_page_tags`（結果相同） | p95 107.9 | 300.0 | 是 | 88.2 | 85.9～115.6 | 114.2 | 191.3 | 195.0 | 14,628 | 0 | 0 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_offering_id、pk_remark_tag | 0 |
| U01-q | adopted | 原查詢 | p95 652.3 | 300.0 | **否** | 581.5 | 565.1～659.9 | 686.9 | 645.7 | 674.5 | 17,319 | 0 | 3,411 | 3,788 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_course、pk_department、pk_internal_review | 0 |
| U01-q | adopted | `U01_page_tags`（結果相同） | p95 80.7 | 300.0 | 是 | 78.5 | 77.4～88.0 | 104.0 | 156.6 | 159.4 | 11,816 | 0 | 0 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_remark_tag | 0 |
| U01-tags | baseline | 原查詢 | p95 38,236.1 | 300.0 | **否** | 36,689.4 | 36,255.9～42,946.1 | 37,835.4 | — | — | 19,924 | 0 | 3,402,560 | 3,789 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_internal_review | 0 |
| U01-tags | baseline | `U01_page_tags`（結果相同） | p95 217.5 | 300.0 | 是 | 207.6 | 203.2～218.3 | 256.0 | 304.3 | 402.5 | 19,714 | 0 | 0 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_offering_id、pk_remark_tag | 0 |
| U01-tags | adopted | 原查詢 | p95 38,826.3 | 300.0 | **否** | 37,369.2 | 36,559.8～43,079.2 | 38,089.0 | — | — | 16,911 | 0 | 3,402,560 | 3,789 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_course、pk_internal_review | 0 |
| U01-tags | adopted | `U01_page_tags`（結果相同） | p95 162.3 | 300.0 | 是 | 156.3 | 153.2～164.6 | 203.1 | 236.1 | 314.2 | 13,219 | 0 | 0 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_remark_tag | 0 |
| X01-both | baseline | 原查詢 | 中位數 77.3 | 2,000.0 | 是 | 77.3 | 73.4～150.0 | 97.8 | 175.6 | 275.6 | 4,036 | 0 | 0 | 0 | — | 0 |
| X01-both | baseline | `X01_graded_first`（結果相同） | 中位數 36.9 | 2,000.0 | 是 | 36.9 | 36.5～43.0 | 51.4 | 138.5 | 239.3 | 4,239 | 0 | 0 | 0 | — | 0 |
| X01-both | adopted | 原查詢 | 中位數 57.3 | 2,000.0 | 是 | 57.3 | 55.9～57.7 | 78.4 | 133.5 | 221.4 | 1,023 | 0 | 0 | 0 | ix_remark_published_offering_scores | 0 |
| X01-both | adopted | `X01_graded_first`（結果相同） | 中位數 30.8 | 2,000.0 | 是 | 30.8 | 30.5～31.8 | 49.9 | 111.5 | 190.3 | 1,226 | 0 | 0 | 0 | ix_remark_published_offering_scores | 0 |
| X02-all | baseline | 原查詢 | 中位數 76.5 | 2,000.0 | 是 | 76.5 | 73.3～89.1 | 107.8 | 179.2 | 585.1 | 4,051 | 0 | 0 | 0 | — | 0 |
| X02-all | baseline | `X02_preagg`（結果相同） | 中位數 55.7 | 2,000.0 | 是 | 55.7 | 54.2～63.9 | 73.9 | 156.4 | 1,935.4 | 4,051 | 0 | 0 | 0 | — | 0 |
| X02-all | adopted | 原查詢 | 中位數 61.0 | 2,000.0 | 是 | 61.0 | 60.4～62.2 | 82.6 | 142.4 | 218.4 | 1,038 | 0 | 0 | 0 | ix_remark_published_offering_scores | 0 |
| X02-all | adopted | `X02_preagg`（結果相同） | 中位數 44.8 | 2,000.0 | 是 | 44.8 | 44.0～50.3 | 57.5 | 122.5 | 1,912.2 | 1,038 | 0 | 0 | 0 | ix_remark_published_offering_scores | 0 |
| X02-one | baseline | 原查詢 | 中位數 5.3 | 2,000.0 | 是 | 5.3 | 5.1～5.7 | 6.0 | 110.0 | 211.9 | 2,642 | 0 | 0 | 0 | ix_offering_instructor_instructor_id、ix_remark_offering_id、pk_course_offering、pk_instructor | 0 |
| X02-one | baseline | `X02_preagg`（結果相同） | 中位數 4.5 | 2,000.0 | 是 | 4.5 | 4.4～4.7 | 5.4 | 108.5 | 211.5 | 2,630 | 0 | 0 | 0 | ix_offering_instructor_instructor_id、ix_remark_offering_id、pk_course_offering、pk_instructor | 0 |
| X02-one | adopted | 原查詢 | 中位數 10.4 | 2,000.0 | 是 | 10.4 | 10.2～10.9 | 12.6 | 93.2 | 174.6 | 25,140 | 0 | 0 | 0 | ix_offering_instructor_instructor_id、ix_remark_published_offering_scores、pk_course_offering、pk_instructor | 0 |
| X02-one | adopted | `X02_preagg`（結果相同） | 中位數 1.1 | 2,000.0 | 是 | 1.1 | 1.1～1.2 | 1.6 | 87.8 | 184.9 | 79 | 0 | 0 | 0 | ix_offering_instructor_instructor_id、ix_remark_published_offering_scores、pk_course_offering、pk_instructor | 0 |

## 寫入

每組設定重複 7 次；「變動」是 (最大 - 最小) / 中位數。

| 寫入 | 設定 | 中位數 | 最小～最大 | 變動 | 每列（µs） | 外鍵檢查 | 更新列數 | HOT 更新 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| W1-insert-likes | baseline | 269.5 | 260.1～278.6 | 7% | 13.47 | 200.4 | 0 | 0 |
| W1-insert-likes | adopted | 256.1 | 250.9～258.7 | 3% | 12.80 | 193.5 | 0 | 0 |
| W2-update-like-count | baseline | 30.0 | 28.6～32.4 | 13% | 6.00 | 0.0 | 5,000 | 26 |
| W2-update-like-count | adopted | 38.1 | 37.7～41.5 | 10% | 7.62 | 0.0 | 5,000 | 26 |

## 建立的索引

| 設定 | 索引 | 建立時間（秒） | 大小（MB） |
|---|---|---:|---:|
| adopted | `ix_remark_published_offering_scores` | 0.2 | 5.4 |

## 儲存量（pg_database_size）

單位為 10⁶ bytes（MB）；括號內為 2²⁰ bytes（MiB）。寫入交易中是 ROLLBACK 前的大小。

| 設定 | 建立索引後 | 寫入交易中（最大） | 量完 | 峰值 |
|---|---:|---:|---:|---:|
| baseline | 493.1（470.3） | 493.8（470.9） | 493.8（470.9） | 493.8（470.9） |
| adopted | 495.3（472.3） | 500.0（476.8） | 500.0（476.8） | 500.0（476.8） |

量測期間的峰值：500.0（476.8）。
