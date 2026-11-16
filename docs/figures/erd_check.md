# ERD 與資料字典的比對紀錄（P4）

P4 第一輪檢查建議 5 要求把 fig2～fig4 的比對結果寫成可追溯的紀錄。本檔記錄 `docs/figures/` 五張圖與 `docs/spec/data_dictionary.md`（11/16 修訂，19 張表）的比對結果，以及各圖的處理方式（藍圖 3.0.4、3.0.5 P4-13）。

比對日期：2026-11-16。比對方式：逐一核對每張圖的實體、屬性、關係、基數與參與，和資料字典的欄位、外部鍵與註記是否一致。

## 1 比對結果與處理

| 圖 | 原圖與資料字典的差異 | 處理 |
|---|---|---|
| fig1 課程與開課 | 沒有 `COURSE_TERM`（3.0.4 P4-3 新增）；`COURSE_OFFERING` 仍有當期課名；主檔沒有 `status`（R-01）；`COURSE` 沒有 `ai_summary_updated_at`（G-13） | 以 Graphviz 重畫（`fig1_erd_course_offering.dot`）：`COURSE_TERM` 畫成依附 `COURSE` 的弱實體（識別關係 `HAS_TERM`），班次經 `OPENS` 參照課程學期 |
| fig2 評價 | `REMARK` 沒有 `like_count`（11/12 檢查 10 的刻意反正規化） | 以 Graphviz 重畫（`fig2_erd_remark.dot`），補上 `like_count`；其餘照原圖 |
| fig3 使用者與互動 | 沒有 `COMMENT_MODERATION_LOG`（R-10 新增），也沒有它與 `ADMIN`、`COMMENT` 的兩個關係 | 以 Graphviz 重畫（`fig3_erd_user_interaction.dot`），補上 `COMMENT_MODERATION_LOG` 與關係 `EXECUTES`（ADMIN 1 : N，紀錄完全參與）、`ACTS_ON`（COMMENT 1 : N，紀錄完全參與）；版面重新安排以免連線交叉 |
| fig4 歷年成績 | 沒有差異 | 不重畫 |
| fig5 Relational schema | 沒有 `COURSE_TERM`、`COMMENT_MODERATION_LOG`，以及上述新增的欄位 | 以 `scripts/draw_schema.py` 依資料字典產生（`fig5_relational_schema.dot`） |

## 2 一致的部分（逐項核對）

**fig2**
- `REMARK` 的屬性：`remark_id`（鍵）、四項分數、`score_source`、`status`、`like_count`、`created_at`、`updated_at`、`published_at`，與資料字典相同；`offering_id` 以關係 `REVIEWS`（N : 1，評價完全參與）表示。
- `avg_score` 畫成衍生屬性（虛線橢圓）：資料字典不存這個欄位，查詢時計算，兩者一致。
- `tags` 畫成多值屬性，對應 `REMARK_TAG`（`remark_id`, `tag`）。
- 互斥且完全的特化（d、雙線）對應 G-01：每份評價恰好是站內或站外其中一種，子類別以 `remark_id` 同時作為主鍵與外部鍵。
- `INTERNAL_REVIEW` 的 `content`、`is_anonymous`，以及 `WRITES`（USER 1 : N，`author_id`）一致。
- `EXTERNAL_ARTICLE` 的八個屬性一致，`original_url` 畫成鍵（Unique，G-10）；`DERIVED_FROM`（N : 1，站外評價完全參與）對應 `EXTERNAL_REVIEW.article_id`。

**fig3**
- `USER`（表名 `app_user`）的六個屬性一致，`username`、`email` 畫成鍵（Unique）。
- `ADMIN` 是依附 `USER` 的弱實體，識別關係 `SERVES_AS`（1 : 1）；實作時另給代理鍵 `admin_id`，並以唯一的 `user_id` 參照 `USER`（CLAUDE.md「已定案的設計決策」），圖上不畫代理鍵。
- `BOOKMARKS`、`LIKES`（M : N）與其 `created_at` 對應 `BOOKMARK`、`REMARK_LIKE`。
- `COMMENT` 的五個屬性一致；`POSTS`（USER 1 : N）、`RESPONDS_TO`（REMARK 1 : N）對應 `user_id`、`remark_id`。
- `MODERATION_LOG` 只連到 `REMARK`（`TARGETS`）：R-10 已拿掉 `MODERATION_LOG.comment_id`，留言的管理改寫在 `COMMENT_MODERATION_LOG`，與資料字典一致。
- `COMMENT_MODERATION_LOG` 的 `log_id`、`action`（{Hide, Restore}）、`reason`、`action_at` 與資料字典一致；所屬的評價經 `COMMENT.remark_id` 取得，不另畫關係（沒有遞移相依）。

**fig4**
- `GRADE_REPORT` 的屬性一致，十個等第比例畫成複合屬性 `grade_ratio`。
- `SUBMITS`（USER，`submitter_id`）、`APPROVES`（ADMIN，`reviewer_id`）、`FOR`（COURSE_OFFERING，`offering_id`）的基數與參與一致。

## 3 重新產生 PNG

在 `docs/figures/` 執行（需要 Graphviz；字型用 Consolas 與 Microsoft JhengHei）：

```bash
dot -Tpng -Gdpi=150 fig1_erd_course_offering.dot -o fig1_erd_course_offering.png
dot -Tpng -Gdpi=150 fig2_erd_remark.dot -o fig2_erd_remark.png
dot -Tpng -Gdpi=150 fig3_erd_user_interaction.dot -o fig3_erd_user_interaction.png
```

fig5 的來源檔由 `scripts/draw_schema.py` 產生，轉出方式見該腳本的說明。
