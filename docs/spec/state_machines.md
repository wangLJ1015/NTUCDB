# 狀態轉移

> 2026-11-11 新增，依開發藍圖 3.0 節（G-03、G-07、G-08、G-09、G-11）與 `business_rules.md`；2026-11-12 依 3.0.1 節的 P0 裁決（Q-01～Q-09）與 3.0.2 節的補充修訂（R-01、R-10、R-11、R-13）修訂。
> 本檔列出的轉移以外，任何狀態變更都不允許；API 收到不允許的轉移時回 `409 state_conflict`（`api_spec.md`）。
> 「記錄」欄是寫入管理紀錄的 `action`：評價寫 `MODERATION_LOG`，留言（第 3 節）寫 `COMMENT_MODERATION_LOG`（R-10）；「—」表示不寫。狀態變更與管理紀錄必須在同一個交易完成（`transactions.md` T-06）。
> 按讚、取消按讚、收藏不是狀態轉移，不在本檔；按讚與 `REMARK.like_count` 的同步見 `transactions.md` T-01，這些動作的歷史記在 MongoDB（`nosql_spec.md` 2.3）。

## 1 站內評價（`REMARK` ＋ `INTERNAL_REVIEW`）

轉移摘要：送出 → Pending；Pending → Published（核准）或 Rejected（退回）；Published → Hidden（隱藏）→ Published（恢復）；作者修改讓 Pending、Published、Rejected 回到 Pending；除 Deleted 外都可被撤回或刪除成 Deleted。

| 編號 | 從 | 到 | 誰可觸發 | 條件 | 記錄 | 其他效果 |
|---|---|---|---|---|---|---|
| R1 | （新建） | Pending | 註冊使用者、Admin | 帳號 Active；班次存在且為 Active（BR-59） | — | `score_source = User`；`created_at = updated_at = now()`；`published_at` 為空 |
| R2 | Pending | Pending | 作者本人 | 帶上 `expected_updated_at` 且與目前值相同 | — | 更新內容與 `updated_at` |
| R3 | Published | Pending | 作者本人 | 同 R2 | — | 修改後不公開，不保留舊版（BR-23）；`published_at` 保留 |
| R4 | Rejected | Pending | 作者本人 | 同 R2 | — | 重新送審（G-08） |
| R5 | Pending | Published | Admin | 不是作者本人（BR-22）；`expected_updated_at` 與目前值相同 | `Approve` | `published_at = now()`；提交後排入標籤抽取工作（`api_spec.md` 第 9 節） |
| R6 | Pending | Rejected | Admin | 不是作者本人；`expected_updated_at` 相同；`reason` 必填 | `Reject` | |
| R7 | Published | Hidden | Admin | `reason` 必填 | `Hide` | |
| R8 | Hidden | Published | Admin | 該評價最近一筆 `Hide` 之後沒有其他改變狀態的紀錄（確認隱藏前為 Published） | `Restore` | `published_at` 不變 |
| R9 | Pending、Published、Rejected、Hidden | Deleted | 作者本人 | | — | 撤回（G-08）；更新 `updated_at`，讓摘要批次偵測到（S01 要求 3） |
| R10 | Pending、Published、Rejected、Hidden | Deleted | Admin | `reason` 必填 | `Delete` | |
| R11 | Deleted 以外 | 不變 | Admin | 目標班次存在且為 Active（BR-59）；`reason` 必填 | `Move` | 改 `offering_id`，更新 `updated_at`（BR-42）；移到另一門課的班次時，原課程的 AI 摘要失效（`transactions.md` 第 5 節） |

- **只有 Published 可以被隱藏（11/12 定案，Q-02）**。因此隱藏前的狀態一定是 Published，R8 只需用 `MODERATION_LOG` 確認最近一筆狀態紀錄是 `Hide`。原因：作者修改（R2～R4）不寫管理紀錄，若允許隱藏 Pending 的評價，單憑 `MODERATION_LOG` 無法判斷隱藏前的狀態。不想公開的待審評價用退回或刪除處理。
- **Deleted 是終止狀態**：沒有任何轉移離開 Deleted；恢復（R8）只適用於 Hidden（G-08）。
- 作者不能修改 Hidden 或 Deleted 的評價（回 409）。
- Admin 可以隱藏、刪除、移動自己發表的評價，但不能核准或退回自己的評價（回 403）。
- 帳號被停權或刪除不改變其評價的狀態（BR-48）。
- 站內評價不提供 `EditScore`、`EditTag`：分數由作者填寫（BR-20），標籤由 AI 抽取（BR-17）。

## 2 站外評價（`REMARK` ＋ `EXTERNAL_REVIEW`）

轉移摘要：建立即為 Published；Published ⇄ Hidden（隱藏、文章下架／恢復）；Published、Hidden → Deleted。

| 編號 | 從 | 到 | 誰可觸發 | 條件 | 記錄 | 其他效果 |
|---|---|---|---|---|---|---|
| E1 | （新建） | Published | 爬蟲（P4 ETL） | 文章 `is_multi_course = false`，對得上唯一班次，且該班次為 Active（BR-55、BR-59）；ETL 重跑時也要檢查，Admin 已停開的班次不建立 | —（Q-01：以 `score_source = AI` 辨識） | `score_source = AI`，標註「此評價由 AI 生成」；`published_at = created_at` |
| E2 | （新建） | Published | Admin | 文章為 Active 或 Broken；班次為 Active（BR-59）；同文章同班次沒有未刪除的站外評價（BR-54） | `Create` | `score_source = Admin`（BR-28） |
| E3 | Published | Hidden | Admin | `reason` 必填 | `Hide` | |
| E4 | Published | Hidden | Admin（下架文章時連帶） | 文章改為 Removed（見第 5 節 A4） | 每份各一筆 `Hide`，`reason` 註明文章代號 | |
| E5 | Hidden | Published | Admin | 同 R8；文章不是 Removed | `Restore` | `published_at` 不變 |
| E6 | Published、Hidden | Deleted | Admin | `reason` 必填 | `Delete` | |
| E7 | Deleted 以外 | 不變 | Admin | 四項分數皆 1–5 | `EditScore` | `score_source = Admin`，不再標註 AI（BR-18、BR-29）；更新 `updated_at` |
| E8 | Deleted 以外 | 不變 | Admin | 標籤 0–10 個，每個 1–30 字 | `EditTag` | 覆寫 `REMARK_TAG`；更新 `updated_at` |
| E9 | Deleted 以外 | 不變 | Admin | 同 R11，且符合 BR-54 | `Move` | 同 R11 |

- 站外評價沒有 Pending 與 Rejected。
- 多課文章與對不到班次的文章不建立評價（BR-55、BR-56），等 Admin 用 E2 建立。

## 3 留言（`COMMENT`）

| 編號 | 從 | 到 | 誰可觸發 | 條件 | 記錄 | 其他效果 |
|---|---|---|---|---|---|---|
| C1 | （新建） | Visible | 註冊使用者、Admin | 評價為 Published | — | |
| C2 | Visible | Visible | 留言者本人 | | — | 更新內容與 `updated_at` |
| C3 | Visible、Hidden | Deleted | 留言者本人 | | — | |
| C4 | Visible | Hidden | Admin | `reason` 必填 | `COMMENT_MODERATION_LOG` 的 `Hide`（G-03；R-10 取代原本記在 `MODERATION_LOG` 的 `HideComment`） | |
| C5 | Hidden | Visible | Admin | `reason` 選填 | `COMMENT_MODERATION_LOG` 的 `Restore`（Q-09；R-10） | 恢復被隱藏的留言（BR-58） |

- Deleted 是終止狀態：留言者本人刪除的留言（C3）不能恢復。
- 評價不是 Published 時，底下的留言不對外顯示，但留言本身的狀態不變。

## 4 成績資料（`GRADE_REPORT`）

轉移摘要：Admin 投稿一律直接成為 Published；其他人送出時依該班次是否已有 Published，直接成為 Published 或 Pending；Pending → Published（核准）或 Rejected（退回）；Published → Rejected（下架）。

| 編號 | 從 | 到 | 誰可觸發 | 條件 | 記錄 | 其他效果 |
|---|---|---|---|---|---|---|
| G1a | （新建） | Published | 非 Admin 的註冊使用者、`system`（匯入） | 班次為 Active（BR-59，匯入時也要檢查）；送出時該班次沒有 Published 的成績資料（BR-38，以 T-03 鎖定保證只有一份） | — | `reviewer_id`、`reviewed_at` 為空 |
| G1b | （新建） | Pending | 同上 | 班次為 Active；送出時該班次已有 Published | — | |
| G1c | （新建） | Published | Admin | 班次為 Active；不論該班次是否已有 Published（Q-04） | — | `reviewer_id` 為投稿的 Admin 自己，`reviewed_at = submitted_at` |
| G2 | Pending | Published | Admin | 不是投稿者本人（R-13） | —（成績不寫管理紀錄） | `reviewer_id`、`reviewed_at = now()` |
| G3 | Pending | Rejected | Admin | 不是投稿者本人（R-13） | — | 同 G2 |
| G4 | Published | Rejected | Admin | 有誤的已公開資料（G-09） | — | 同 G2（覆寫） |

- **投稿送出後不能修改或撤回（11/12 定案，Q-03）**。BR-06 是限制（只能改自己的），不要求提供修改；`GRADE_REPORT` 也沒有可當版本的修改時間欄位，若允許修改，Admin 審核時無法偵測內容已被換掉。資料有誤時重新投稿，由 Admin 退回舊的一份。
- Admin 不得審核自己投稿的成績（R-13，與 BR-22 一致），回 403 `self_review`。Admin 自己投稿時直接公開（G1c），不會進入 Pending；但使用者投稿時還不是 Admin、之後才被設為 Admin（API-58）時，他的投稿可能仍在 Pending，G2、G3 的條件會擋下他審核自己的這份投稿。
- 下架（G4）不是審核，Admin 可以下架任何已公開的成績，包括自己投稿的（比照評價：Admin 不能核准自己的評價，但可以隱藏）。
- Rejected 是終止狀態。
- 一個班次的 Published 都被下架後，下一份送出的成績又會符合 G1a，直接公開；已在 Pending 的資料不會自動公開。
- 成績的審核以 `reviewer_id`、`reviewed_at` 記錄，不寫 `MODERATION_LOG`（G-03）。

## 5 站外文章（`EXTERNAL_ARTICLE`）

| 編號 | 從 | 到 | 誰可觸發 | 條件 | 記錄 | 其他效果 |
|---|---|---|---|---|---|---|
| A1 | （新建） | Active | 爬蟲、Admin | 標準化後的網址未收錄（BR-25） | — | |
| A2 | Active | Broken | Admin | 原文連結失效 | — | 評價維持原狀態，前臺標示「原文連結失效」 |
| A3 | Broken | Active | Admin | 連結恢復 | — | |
| A4 | Active、Broken | Removed | Admin | `reason` 必填 | 該文章每份 Published 的站外評價各一筆 `Hide`（E4） | 連帶隱藏評價（BR-57） |
| A5 | Removed | Active | Admin | | — | 不自動恢復 A4 隱藏的評價；需要時逐份用 E5 恢復 |

- 文章本身的狀態變更沒有對應的評價，所以不寫 `MODERATION_LOG`；只有 A4 連帶隱藏的評價會寫。
- 「待處理」不是一種狀態：Active 或 Broken、且沒有任何未刪除的站外評價的文章，就列在 Admin 的待處理清單（B02，BR-56）。

## 6 帳號（`app_user.account_status`）

| 編號 | 從 | 到 | 誰可觸發 | 條件 | 記錄 | 其他效果 |
|---|---|---|---|---|---|---|
| U1 | （新建） | Active | 訪客註冊 | username、email 未被佔用（含已刪除帳號，BR-48） | — | |
| U2 | Active | Suspended | Admin | 對象不是自己、不是 `system` | —（Q-06） | 下一次請求起無法使用需登入的功能（BR-04）；若對象是 Admin，等同解除其管理權限（BR-46） |
| U3 | Suspended | Active | Admin | 對象不是 `system` | —（Q-06） | |
| U4 | Active | Deleted | 本人 | 驗證目前密碼 | — | 清除登入 cookie；內容保留，作者顯示「已刪除的使用者」 |

- Deleted 是終止狀態。
- 授予 Admin（新增 `ADMIN` 列）：由 Admin 對 Active 的註冊使用者執行；已是 Admin 回 409。本期不提供解除（BR-46）。這個動作也沒有對應的評價，不寫 `MODERATION_LOG`（Q-06）。

## 7 主檔（`DEPARTMENT`、`INSTRUCTOR`、`COURSE`、`COURSE_OFFERING`）

11/12 補充修訂新增（R-01；刪除前提依 R-11 定案；BR-49、BR-59）。主檔不做硬刪除，以狀態欄位表示刪除或停開。

| 編號 | 表 | 從 | 到 | 誰可觸發 | 條件 | 記錄 | 其他效果 |
|---|---|---|---|---|---|---|---|
| M1 | 四張主檔 | （新建） | Active | Admin；P4 匯入 | 參照的主檔都是 Active：教師的系所（可空）、課程的系所、班次的課程與授課教師（BR-59） | — | |
| M2 | `DEPARTMENT` | Active | Deleted | Admin | 沒有 Active 的課程屬於這個系所 | — | 不出現在 M01；教師的 `dept_code` 不變 |
| M3 | `DEPARTMENT` | Deleted | Active | Admin | | — | |
| M4 | `INSTRUCTOR` | Active | Deleted | Admin | 沒有參與任何班次（`OFFERING_INSTRUCTOR` 沒有這位教師的列，不論班次狀態） | — | 不出現在 M02 |
| M5 | `INSTRUCTOR` | Deleted | Active | Admin | 所屬系所為空或 Active | — | |
| M6 | `COURSE` | Active | Deleted | Admin | 沒有任何班次（不論狀態）、`merged_into` 為空、沒有其他課程併入本課 | — | 課程頁對訪客與一般使用者回 404，不出現在搜尋 |
| M7 | `COURSE` | Deleted | Active | Admin | 開設系所為 Active | — | |
| M8 | `COURSE_OFFERING` | Active | Cancelled | Admin | | — | 歷年班次標示「已停開」；不能再發表評價、建立站外評價、投稿成績或移入評價（BR-59）；不計入「有開課」的判斷（`query_catalog.md` 通用要求 14） |
| M9 | `COURSE_OFFERING` | Cancelled | Active | Admin | 所屬課程為 Active | — | |

- 主檔的狀態變更沒有對應的評價，不寫 `MODERATION_LOG`（比照 Q-06 的帳號管理）。
- 非 Active 的主檔不能修改其他欄位，要先恢復（回 409 `state_conflict`）。
- 已併入他課的舊課程（`merged_into` 不為空）維持 Active，供舊課名導向使用（BR-43），所以不能刪除；整併的來源與目標都必須是 Active。
- 刪除前提只檢查目前的資料；前提之所以限制在「沒有參與任何班次」「沒有任何班次」，是因為班次、評價與成績不會被刪除，被刪除的主檔若仍被引用，歷史資料就會指向一筆不顯示的資料。

