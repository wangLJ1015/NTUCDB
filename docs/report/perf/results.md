# P11 量測結果（scripts/perf.py export 產生，勿手動修改）

說明與結論見 [`../performance.md`](../performance.md)。時間單位為毫秒；「伺服器」是 EXPLAIN ANALYZE 的 Execution Time 中位數，「用戶端」是不加 EXPLAIN 直接執行（含網路往返）的中位數與 p95。

- commit：`be29a87c7c2ff705de72381d4d8b0b66a120b322`（dirty：False）
- PostgreSQL：18.7 (3190d2f)
- 案例參數：`{"top_course": "PHIM7005", "typical_course": "Music5127", "top_instructor": 2417, "viewer_id": 3004}`

## 讀取

| 案例 | 設定 | 寫法 | 伺服器 | 最小～最大 | 用戶端中位數 | 用戶端 p95 | 目標 | shared hit | shared read | 用到的索引 | heap fetches |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| U04-top-newest | baseline | 原查詢 | 22.7 | 22.1～26.4 | 112.2 | 361.1 | 300.0 | 36,536 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest | I1 | 原查詢 | 20.0 | 19.9～22.7 | 102.0 | 186.1 | 300.0 | 35,562 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest | I2 | 原查詢 | 19.7 | 19.2～19.9 | 102.1 | 202.3 | 300.0 | 35,562 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_time、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest | I3 | 原查詢 | 19.7 | 19.3～20.3 | 105.9 | 184.6 | 300.0 | 35,529 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_likes、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-newest | adopted | 原查詢 | 20.0 | 19.8～20.8 | 107.5 | 187.4 | 300.0 | 35,562 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-likes-p10 | baseline | 原查詢 | 23.5 | 23.0～25.9 | 113.1 | 130.6 | 300.0 | 36,791 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-likes-p10 | I1 | 原查詢 | 20.4 | 19.7～23.4 | 111.1 | 135.2 | 300.0 | 35,817 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-likes-p10 | I2 | 原查詢 | 19.8 | 19.5～21.3 | 107.4 | 327.3 | 300.0 | 35,817 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_time、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-likes-p10 | I3 | 原查詢 | 20.4 | 20.0～21.0 | 110.3 | 224.4 | 300.0 | 35,784 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_likes、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-top-likes-p10 | adopted | 原查詢 | 20.0 | 19.9～20.6 | 110.8 | 122.2 | 300.0 | 35,817 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_external_review、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-typical-newest | baseline | 原查詢 | 2.7 | 2.6～3.3 | 86.9 | 423.4 | 300.0 | 747 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_offering_id、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-typical-newest | I1 | 原查詢 | 1.3 | 1.2～1.5 | 89.3 | 109.0 | 300.0 | 745 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-typical-newest | I2 | 原查詢 | 1.2 | 1.2～1.4 | 88.9 | 112.3 | 300.0 | 745 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_time、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-typical-newest | I3 | 原查詢 | 1.3 | 1.2～1.4 | 83.9 | 183.3 | 300.0 | 744 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_likes、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U04-typical-newest | adopted | 原查詢 | 1.2 | 1.2～1.4 | 88.0 | 204.4 | 300.0 | 745 | 0 | ix_comment_remark_id、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_app_user、pk_bookmark、pk_course、pk_course_offering、pk_course_term、pk_external_article、pk_instructor、pk_internal_review、pk_offering_instructor、pk_remark_like、pk_remark_tag | 0 |
| U01-all | baseline | 原查詢 | 689.1 | 669.9～769.8 | 614.2 | 707.1 | 300.0 | 20,416 | 0 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_department、pk_internal_review | 0 |
| U01-all | I1 | 原查詢 | 659.4 | 655.5～676.8 | 602.2 | 684.5 | 300.0 | 17,403 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_course、pk_department、pk_internal_review | 0 |
| U01-all | I2 | 原查詢 | 656.7 | 652.8～716.6 | 598.9 | 699.2 | 300.0 | 20,416 | 0 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_department、pk_internal_review | 0 |
| U01-all | I3 | 原查詢 | 683.8 | 660.8～811.3 | 614.1 | 797.6 | 300.0 | 20,416 | 0 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_department、pk_internal_review | 0 |
| U01-all | adopted | 原查詢 | 685.7 | 668.7～700.8 | 648.9 | 1,335.6 | 300.0 | 17,403 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_course、pk_department、pk_internal_review | 0 |
| U01-q | baseline | 原查詢 | 678.5 | 671.4～919.1 | 627.4 | 682.3 | 300.0 | 20,332 | 0 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_department、pk_internal_review | 0 |
| U01-q | I1 | 原查詢 | 675.4 | 667.1～682.7 | 603.8 | 684.8 | 300.0 | 17,319 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_course、pk_department、pk_internal_review | 0 |
| U01-q | I2 | 原查詢 | 656.3 | 648.1～668.9 | 604.3 | 621.2 | 300.0 | 20,332 | 0 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_department、pk_internal_review | 0 |
| U01-q | I3 | 原查詢 | 682.5 | 658.4～1,375.3 | 604.0 | 611.7 | 300.0 | 20,332 | 0 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_department、pk_internal_review | 0 |
| U01-q | adopted | 原查詢 | 680.5 | 675.6～712.8 | 629.9 | 700.8 | 300.0 | 17,319 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_course、pk_department、pk_internal_review | 0 |
| U01-tags | baseline | 原查詢 | 37,330.5 | 37,155.8～39,929.3 | — | — | 300.0 | 19,924 | 0 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_internal_review | 0 |
| U01-tags | I1 | 原查詢 | 36,098.1 | 36,073.7～36,515.8 | — | — | 300.0 | 16,911 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_course、pk_internal_review | 0 |
| U01-tags | I2 | 原查詢 | 36,603.6 | 36,347.5～38,319.8 | — | — | 300.0 | 19,924 | 0 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_internal_review | 0 |
| U01-tags | I3 | 原查詢 | 36,545.0 | 36,497.7～36,573.6 | — | — | 300.0 | 19,924 | 0 | ix_course_merged_into、ix_course_offering_course_code、pk_course、pk_internal_review | 0 |
| U01-tags | adopted | 原查詢 | 36,813.2 | 36,473.6～37,315.6 | — | — | 300.0 | 16,911 | 0 | ix_course_merged_into、ix_course_offering_course_code、ix_remark_published_offering_scores、pk_course、pk_internal_review | 0 |
| X01-both | baseline | 原查詢 | 94.4 | 93.6～104.2 | 141.5 | 223.0 | 2,000.0 | 4,036 | 0 | — | 0 |
| X01-both | I1 | 原查詢 | 77.9 | 76.6～78.3 | 132.4 | 208.0 | 2,000.0 | 1,023 | 0 | ix_remark_published_offering_scores | 0 |
| X01-both | I2 | 原查詢 | 96.0 | 95.0～96.9 | 145.8 | 268.7 | 2,000.0 | 4,036 | 0 | — | 0 |
| X01-both | I3 | 原查詢 | 98.3 | 94.2～106.6 | 145.2 | 220.9 | 2,000.0 | 4,036 | 0 | — | 0 |
| X01-both | adopted | 原查詢 | 78.7 | 76.9～83.8 | 136.1 | 209.5 | 2,000.0 | 1,023 | 0 | ix_remark_published_offering_scores | 0 |
| X02-all | baseline | 原查詢 | 94.8 | 93.1～99.6 | 150.1 | 257.7 | 2,000.0 | 4,051 | 0 | — | 0 |
| X02-all | I1 | 原查詢 | 82.9 | 81.9～88.7 | 136.0 | 633.0 | 2,000.0 | 1,038 | 0 | ix_remark_published_offering_scores | 0 |
| X02-all | I2 | 原查詢 | 95.2 | 94.3～97.1 | 151.1 | 263.7 | 2,000.0 | 4,051 | 0 | — | 0 |
| X02-all | I3 | 原查詢 | 96.1 | 93.6～109.5 | 149.4 | 264.0 | 2,000.0 | 4,051 | 0 | — | 0 |
| X02-all | adopted | 原查詢 | 81.3 | 80.8～83.1 | 135.0 | 212.3 | 2,000.0 | 1,038 | 0 | ix_remark_published_offering_scores | 0 |
| X02-one | baseline | 原查詢 | 5.9 | 5.8～6.6 | 81.8 | 168.8 | 2,000.0 | 2,642 | 0 | ix_offering_instructor_instructor_id、ix_remark_offering_id、pk_course_offering、pk_instructor | 0 |
| X02-one | I1 | 原查詢 | 11.1 | 11.0～11.7 | 90.0 | 170.6 | 2,000.0 | 25,140 | 0 | ix_offering_instructor_instructor_id、ix_remark_published_offering_scores、pk_course_offering、pk_instructor | 0 |
| X02-one | I2 | 原查詢 | 6.0 | 5.9～6.7 | 90.6 | 165.7 | 2,000.0 | 2,642 | 0 | ix_offering_instructor_instructor_id、ix_remark_offering_id、pk_course_offering、pk_instructor | 0 |
| X02-one | I3 | 原查詢 | 5.9 | 5.8～6.1 | 85.8 | 367.3 | 2,000.0 | 2,642 | 0 | ix_offering_instructor_instructor_id、ix_remark_offering_id、pk_course_offering、pk_instructor | 0 |
| X02-one | adopted | 原查詢 | 11.3 | 11.1～11.6 | 89.2 | 163.7 | 2,000.0 | 25,140 | 0 | ix_offering_instructor_instructor_id、ix_remark_published_offering_scores、pk_course_offering、pk_instructor | 0 |

## 寫入

| 寫入 | 設定 | 中位數 | 每列（µs） | 外鍵檢查 | 更新列數 | HOT 更新 |
|---|---|---:|---:|---:|---:|---:|
| W1-insert-likes | baseline | 239.9 | 11.99 | 181.2 | 0 | 0 |
| W1-insert-likes | I1 | 237.7 | 11.89 | 180.1 | 0 | 0 |
| W1-insert-likes | I2 | 238.1 | 11.91 | 181.0 | 0 | 0 |
| W1-insert-likes | I3 | 243.4 | 12.17 | 182.6 | 0 | 0 |
| W1-insert-likes | adopted | 251.3 | 12.56 | 192.5 | 0 | 0 |
| W1-insert-likes | no_like_remark_idx | 220.7 | 11.04 | 180.9 | 0 | 0 |
| W2-update-like-count | baseline | 26.8 | 5.36 | 0.0 | 5,000 | 26 |
| W2-update-like-count | I1 | 35.3 | 7.06 | 0.0 | 5,000 | 26 |
| W2-update-like-count | I2 | 38.9 | 7.77 | 0.0 | 5,000 | 26 |
| W2-update-like-count | I3 | 37.0 | 7.41 | 0.0 | 5,000 | 0 |
| W2-update-like-count | adopted | 40.2 | 8.05 | 0.0 | 5,000 | 26 |
| W2-update-like-count | no_like_remark_idx | 26.4 | 5.27 | 0.0 | 5,000 | 26 |

## 建立的索引

| 設定 | 索引 | 建立時間（秒） | 大小（MB） |
|---|---|---:|---:|
| I1 | `ix_remark_published_offering_scores` | 0.4 | 5.4 |
| I2 | `ix_remark_published_offering_time` | 0.1 | 5.4 |
| I3 | `ix_remark_published_offering_likes` | 0.1 | 2.7 |
| adopted | `ix_remark_published_offering_scores` | 0.1 | 5.4 |
