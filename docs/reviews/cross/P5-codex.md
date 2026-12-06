# J17 交叉審查：P5 API 與交易

結果：FAIL
階段：P5
commit：535865f4a02213f892ba27c355e20dc3648dd216

審查者：SuperYoruko（Codex 交叉審查）
任務：Refs #19

原始程式審查基準為 `d10ee598087122c3232883649c84b4dd74a55b71`。兩次基準更新只新增並修訂藍圖 §3.0.23（`docs/plan/roadmap.md:459–469`），及在 `docs/spec/api_spec.md:558` 補充 API-60 未設定 MongoDB 時的 501 說明。P9-2 維持原裁決，P9-3～P9-5 涉及 API-60 說明、N02 驗證順序及 P6 歷史文件，與本報告的發現或建議無衝突。兩版的受審程式、SQL、migration、測試與相關規格行為一致。本輪僅比對版本與引用，未重新執行驗證。

## 審查範圍

依 J17 審查 T-01～T-07、寫入交易原子性、API 權限與匿名評價。對照 `docs/spec/transactions.md`、`docs/spec/api_spec.md`、`docs/spec/state_machines.md`、P5-r1～r3 及藍圖裁決，並核對前端到 API-45 的待審退回與公開成績下架請求。

FAIL 的依據是 P5-01 已重現的操作意圖落差，PostgreSQL 併發交錯尚未驗證。P5-02 是已重現的測試斷言缺口，P5-03 是靜態分析疑慮。

## 逐項查核

| 項目 | 結果 | 依據（檔案:行號） |
|---|---|---|
| T-01 按讚與收藏 | 靜態符合。以唯一鍵及 `ON CONFLICT DO NOTHING` 處理重複操作，只有實際新增或刪除讚才在同一交易增減計數。 | `docs/spec/transactions.md:38,74,133`、`backend/app/writes/remarks.py:144–180,381–426`、`backend/tests/api/test_concurrency.py:63–98` |
| T-02 兩位 Admin 審同一筆 | 評價路徑靜態符合。成績同時核准有既有測試，待審退回遇到先完成的核准有操作意圖落差，見 P5-01。 | `docs/spec/transactions.md:39,81,89`、`backend/app/writes/remarks.py:477–508`、`backend/app/writes/grades.py:118–149`、`backend/tests/api/test_concurrency.py:106–160` |
| T-03 同班次首筆成績 | 靜態符合。投稿與審核共用班次列鎖，一般使用者取得鎖後才查是否已有 Published。Admin 投稿直接公開符合 G1c。 | `docs/spec/state_machines.md:71–76`、`backend/app/writes/grades.py:13–39,80–125`、`backend/tests/api/test_concurrency.py:168–212` |
| T-04 作者修改與 Admin 審核 | 靜態符合。兩條路徑鎖同一評價並比對版本。作者先改時舊版審核回 `stale_version`，審核先完成時作者修改依規格回到 Pending。 | `docs/spec/state_machines.md:15–19`、`backend/app/writes/remarks.py:118–135,329–362,477–508`、`backend/tests/api/test_concurrency.py:220–265` |
| T-05 課程整併與新評價 | 指定情境靜態符合。整併鎖課程與來源班次，寫 `Move` 後才搬移；新評價先鎖班次。單筆移動與整併的相鄰情境見 P5-03。 | `docs/spec/transactions.md:42,90`、`backend/app/writes/master.py:122–157,598–643`、`backend/app/writes/remarks.py:17–21,295–321,619–651`、`backend/tests/api/test_concurrency.py:277–424` |
| T-06 狀態與管理紀錄 | 抽查的狀態、紀錄及關聯寫入共用交易，事件於提交後送出。已有寫入紀錄失敗的回滾測試，併發斷言缺口見 P5-02。 | `docs/spec/transactions.md:43`、`backend/app/db.py:190–212`、`backend/app/writes/remarks.py:511–558,659–681`、`backend/app/writes/articles.py:87–119`、`backend/tests/api/test_concurrency.py:432–481` |
| T-07 摘要版本與失效 | 靜態符合。S01 同次取得時間及版本，W-27 以版本為條件，更新零列即丟棄。既有測試含同版雙工作、失效提交前讀取及失效提交後讀取。 | `docs/spec/transactions.md:44–46,163–175`、`backend/app/sql/queries/S01.sql:381–389`、`backend/app/writes/summary.py:11–24,43–63`、`backend/app/jobs.py:161–191`、`backend/tests/api/test_concurrency.py:495–546` |
| 權限 | 抽查路徑以 A02 判定帳號狀態，再檢查 Admin 資格或資源所有權。評價與 Pending 成績有自審限制。 | `backend/app/auth.py:80–145`、`backend/app/api/admin.py:100–117,433–456`、`backend/app/writes/remarks.py:324–326,445–462,487–493`、`backend/app/writes/grades.py:125–133` |
| 匿名評價 | 抽查列表、單篇、收藏、管理佇列與 SSE，未見匿名作者 ID、帳號或電子郵件直接輸出。`is_mine`／`is_own` 依當前身分計算。SSE 的評價及課程代號與事件時序可觀察，符合既定格式。 | `docs/spec/api_spec.md:105–110,562–581`、`backend/app/sql/queries/U04.sql:174–183`、`backend/app/sql/queries/U05.sql:102–111,181–187`、`backend/app/sql/queries/U08.sql:114–121`、`backend/app/sql/queries/B01.sql:127–145`、`backend/app/api/common.py:129–163`、`backend/app/api/stream.py:18–44` |

## 問題

| 編號 | 嚴重度 | 檔案:行號 | 違反的規格或規則 | 說明 |
|---|---|---|---|---|
| P5-01 | 必須修正 | `frontend/src/pages/admin/GradesPage.tsx:110–132`、`frontend/src/api/endpoints.ts:130–133`、`frontend/src/api/client.ts:48–58`、`backend/app/api/admin.py:429–456`、`backend/app/writes/grades.py:56–60,118–149`、`backend/tests/api/test_concurrency.py:136–160` | T-02 後到審核應回 409，API-45 同時承接 G3 退回與 G4 下架。`docs/spec/transactions.md:39,89`、`docs/spec/api_spec.md:463–469`、`docs/spec/state_machines.md:74–80`。 | **已重現服務層分支。** 兩個按鈕皆只傳成績 ID 與選填 `reason`，均無意圖、預期狀態或版本。條件式更新以鎖後讀到的伺服器狀態為準，原待審退回在另一位 Admin 核准後可成為 G4 下架。 |
| P5-02 | 建議 | `backend/tests/api/test_concurrency.py:439–456` | T-06。`docs/spec/transactions.md:43`、`docs/spec/state_machines.md:20–27`。 | **已重現測試斷言缺口。** 成功回應有 `Hidden`、`Deleted`，錯誤的最終狀態 `Hidden` 仍可通過原斷言。 |
| P5-03 | 建議 | `backend/app/writes/master.py:150–156,621–632`、`backend/app/writes/remarks.py:24–33,561–581`、`backend/migrations/0001_schema.sql:272–273` | W-16 跨課移動評價時，來源課程的摘要應失效。`docs/spec/transactions.md:173–177`。 | **靜態疑慮。** 單筆移動在鎖評價的同一語句讀來源課號。若等待整併後仍使用等待前的班次資料，摘要失效與事件可能指向整併前的課程。 |

## 重現與驗收

- **P5-01。** 以記憶體替身執行原始 `grades.review`，先核准得到 Published，再退回仍得到 Rejected。隔離驗收應固定兩位 Admin 皆基於 Pending 操作、核准先提交的交錯，並核對明確針對已知 Published 的下架仍成功。請 wangLJ1015 裁決如何區分意圖。前端成功或收到衝突後才刷新 `frontend/src/pages/admin/common.ts:9–26`。
- **P5-02。** 將成功回應 Hidden、Deleted 和最終狀態 Hidden 代入原斷言。建議核對管理紀錄順序及成功刪除後的終止狀態。此為測試缺口。
- **P5-03。** 隔離驗證時讓整併寫 Move 並搬移班次後暫不提交，另一交易把評價移往第三門課。整併提交後核對實際移出課程是否失效及事件課號。此次未實測。

## 既有裁決與限制

- 沿用 AL-03、W-16／W-23 死結重試及 P5-8～P5-13。P5-r3 建議的 API-54 確定性交錯測試已存在。 `docs/spec/transactions.md:17,133,177`、`docs/plan/roadmap.md:218–224`、`docs/reviews/P5-r3.md:44`、`backend/tests/api/test_concurrency.py:613–647`。
- 原審查 SHA 的後端 CI 成功、關卡工作跳過。P5-r3 的關卡 PASS 屬報告記載的舊 SHA。本次沒有對交付 SHA 重跑 CI 或 PostgreSQL。API 測試 fixture 會清表及重種資料，後續寫入驗證應用一次性 PostgreSQL 18 和合成資料。`backend/tests/api/conftest.py:147–157`。

[原審查 SHA 的後端 CI](https://github.com/wangLJ1015/NTUCDB/actions/runs/47616798950/job/145978662187)
