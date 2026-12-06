結果：FAIL
階段：J17 修正（藍圖 3.0.24 J17-1～J17-3）
commit：11770d09206e3434d839ddc52fd2022d6e28c2cc

這次 FAIL 只因為關卡輸出不是在乾淨的工作目錄產生的（問題 1），不是程式有錯。J17-1～J17-3 的實作都符合藍圖 3.0.24 與規格，只需要在乾淨的工作目錄重跑關卡。

備註：協調者訊息在固定範本欄位之前多了一句開場指示（「請先讀 AGENTS.md 與 docs/roles/checker.md，再依其規定檢查」）。內容和角色規定相同，沒有影響判斷。

逐項查核
| 項目 | 結果 | 依據（檔案:行號） |
|---|---|---|
| 關卡：passed 為 true，commit 相符，base 為 1f110e6；1747 個測試全部通過、待完成 0；npm ci、前端建置、前端測試、端對端測試都通過 | 通過 | .gate/J17-fix.json:3-6、16-20 |
| 關卡：沒有未提交的變更 | 不通過：`uncommitted_changes` 為 true（見問題 1） | .gate/J17-fix.json:7；scripts/gate.py:861、915-916 |
| J17-1：API-45 必填 `expected_status`，只接受 Pending 或 Published；缺少或其他值回 422 | 通過 | backend/app/api/admin.py:429-432、452-460；backend/tests/api/test_grades.py:94-96 |
| J17-1：鎖定後讀到的狀態和 `expected_status` 不同時回 409 `state_conflict`，不會把退回待審的請求當成下架 | 通過 | backend/app/writes/grades.py:131-138；test_grades.py:84-88、92-93 |
| J17-1：核准一律以 Pending 為預期狀態（API-44，G2） | 通過 | admin.py:444-449；grades.py:147 |
| J17-1：`self_review` 只在 Pending（G2、G3）檢查，下架自己投稿的成績不受限（R-13、state_machines 第 4 節） | 通過 | grades.py:139-140；test_grades.py:101-117；docs/spec/state_machines.md:79-80 |
| J17-1：W-22 的順序是 AL-05 鎖班次、AL-07 鎖成績列、條件式 UPDATE（T-02） | 通過 | grades.py:20-26、35-40、56-61、131-151；docs/spec/transactions.md:39、89 |
| J17-1：併行測試。同時核准與退回同一份待審成績時恰好一方成功，輸家回 state_conflict，最終狀態和成功的一方一致，不會出現「先公開再被退回」；以 Published 下架照常成功 | 通過（另見建議 2） | backend/tests/api/test_concurrency.py:163-202 |
| J17-1：前端退回送 Pending、下架送 Published（畫面上顯示的狀態）；模擬後端行為一致 | 通過 | frontend/src/pages/admin/GradesPage.tsx:110-132；frontend/src/api/endpoints.ts:132-134；frontend/src/mock/server.ts:1161-1177 |
| J17-1：規格已同步（API-44、API-45、W-22），在 base 之前的 PR 修改，本 commit 沒有動規格 | 通過 | docs/spec/api_spec.md:463-469；transactions.md:89；.gate/J17-fix.json spec-lock pass |
| J17-2：`parse_extraction` 的錯誤訊息只含欄位名稱與型態，不串接原例外 | 通過（另見建議 3） | backend/etl/gemini.py:120-146 |
| J17-2：非重試的 HTTP 錯誤只帶狀態碼；429 的回應只用來判斷配額，不放進訊息 | 通過 | gemini.py:224-235 |
| J17-2：`run` 寫進日誌與 CSV `detail` 的例外訊息不再含模型或服務商的回應 | 通過 | backend/etl/articles.py:420-430；gemini.py 所有 GeminiError 訊息 |
| J17-2：用合成字串模擬模型回送正文（型態錯誤、HTTP 錯誤帶正文、成功但夾帶正文三種），測試確認日誌、CSV、Gemini 快取、資料庫寫入參數都沒有該字串 | 通過 | backend/tests/etl/test_load.py:605-682 |
| J17-3：T-06 依管理紀錄（log_id 順序）核對最終狀態；有成功的刪除時最終必為 Deleted，而且最後一筆紀錄是 Delete；紀錄筆數與成功回應相符 | 通過，斷言比原本嚴格，沒有放寬 | test_concurrency.py:474-504；state_machines.md:20-27 |
| H-01 查詢檔未被修改 | 通過 | .gate/J17-fix.json query-files pass |
| H-02 沒有 ORM | 通過 | .gate/J17-fix.json no-orm pass |
| H-03 沒有新增允許清單以外的 SELECT（grades.py 的 SELECT 都屬 AL-05、AL-06、AL-07） | 通過 | .gate/J17-fix.json:35-38；grades.py:13-40 |
| H-04 規格、角色檔與關卡腳本未變更 | 通過 | .gate/J17-fix.json spec-lock pass |
| H-05 沒有機密 | 通過 | .gate/J17-fix.json secrets pass |
| H-06、H-07 沒有硬刪除，也沒有 schema 變更 | 通過 | 改動只有狀態轉移與錯誤訊息；migrations 中找不到 expected_status |
| H-08 測試沒有放寬。test_grades 的 reject 呼叫補上 `expected_status` 是 J17-1 改 API 的必要調整；T-06 的斷言變得更嚴格 | 通過 | test_grades.py:84-117；test_concurrency.py:496-504 |
| H-14 文章全文不落地 | 通過 | articles.py:352-353；test_load.py:666-682 |
| H-15 commit 標題只寫做了什麼 | 通過（只看到標題） | 11770d0 標題 |
| H-09、H-10、H-11、H-12、H-13 | 無法以唯讀工具確認 PR 內容與 Issue 狀態；commit 內容沒有看到違反的地方 | — |
| 課程簡報對照：先以 FOR UPDATE 鎖列再檢查狀態，鎖持有到交易結束，避免 lost update；在 READ COMMITTED 下做手動併行控制 | 符合 | DB2-04_transCon p24（lost update）、p58（manual concurrency control）、p64（PostgreSQL 的 FOR UPDATE，提交時釋放）；grades.py:131-151 |
| 課程簡報對照：SQL injection | 符合，參數都用具名參數 | grades.py:13-61 |

問題
| 編號 | 嚴重度 | 檔案:行號 | 違反的規格或規則 | 說明 |
|---|---|---|---|---|
| 1 | 必須修正 | .gate/J17-fix.json:7 | docs/roles/checker.md 檢查方式第 3 點（確認這個 commit 的關卡通過）；scripts/gate.py:915-916 | 關卡輸出的 `uncommitted_changes` 為 true。關卡腳本本身說明這時「結果不只反映該 commit」。`.gate/`、`frontend/test-results/`、`.e2e/` 等關卡產物都已列在 .gitignore（.gitignore:14、27-28、41），所以這裡的未提交變更不是關卡產生的。1747 個測試（含新的 T-02 併行測試與 H-14 測試）可能跑在和 11770d0 不同的內容上，檢查者無法確認這個 commit 本身通過關卡。歷輪檢查（例如 docs/reviews/P9-r2.md:22、P8-r7.md:10）都把「沒有未提交的變更」列為關卡通過的條件。應在 11770d0、沒有未提交變更的工作目錄重跑關卡，得到 passed 為 true 且 uncommitted_changes 為 false 的輸出；程式碼不需要修改。 |
| 2 | 建議 | backend/tests/api/test_concurrency.py:163-190 | 藍圖 3.0.24 J17-1；docs/reviews/cross/P5-codex.md:42（建議固定交錯） | 同時核准與退回的測試是用 Barrier 同時送出的競賽測試。測試的斷言是對的，但不能保證 20 輪中一定出現「核准先拿到鎖並提交、退回在 AL-05 等鎖後才讀到 Published」這個 J17-1 要防止的交錯；順序固定時，它可能每輪都是同一方先拿到鎖。邏輯本身有循序測試涵蓋（test_grades.py:84-88）。建議比照同檔 T-03、T-05 的「指定交錯」做法，另加一個確定會經過鎖等待的測試：另一條連線持有班次鎖並把成績核准，退回請求被擋住，對方提交後退回回 409，成績維持 Published。 |
| 3 | 建議 | backend/etl/gemini.py:134、146 | 藍圖 3.0.24 J17-2（「錯誤訊息只留欄位名稱、型態與 HTTP 狀態碼，`detail` 不含任何模型或服務商的回應」） | 分數超出 1–5 時，錯誤訊息仍帶模型回傳的分數值（`{scores}`），docstring 卻寫「不含模型輸出的任何內容」。這些值已經轉成整數，不可能帶出文章內文，對 H-14 沒有實際風險；但按字面和裁決不一致，docstring 的說法也不精確。由 wangLJ1015 決定：訊息改成只寫哪個欄位超出範圍，或接受整數值並修正 docstring 的說法。 |
