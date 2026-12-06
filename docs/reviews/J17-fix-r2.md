結果：PASS
階段：J17 修正（藍圖 3.0.24 J17-1～J17-3；關卡輸出的 phase 欄位為 P9）
commit：e4042bb596d86265e67355e42f34e0a8368e4ccc

輸入說明
- 前幾輪報告的路徑 `C:\Project\NTUCDB\docs\reviews\J17-fix-r1.md` 在檢查目錄之外，檢查目錄內也沒有 `docs/reviews/J17*`。依規定只讀檢查目錄內的檔案，所以這份報告沒有讀。因此無法逐條確認第一輪的問題是否都已修正，以下是依規格重新做的完整檢查。從測試內容看得到兩處修正：T-02 補了指定交錯測試（docstring 註明 r1 建議 2），分數超出範圍的錯誤訊息改為只寫欄位名稱。這兩處都已修正，但不能據此判定第一輪的其他項目。
- 協調者的訊息開頭多了一句「請先讀 AGENTS.md 與 docs/roles/checker.md，再依其規定檢查」，不屬於固定範本的欄位。這句只要求照角色檔做事，不影響判斷，在此註明。

逐項查核
| 項目 | 結果 | 依據（檔案:行號） |
|---|---|---|
| 關卡全部通過、沒有跳過的測試（共 1748 個，通過 1748、待完成 0；前端建置、前端測試、端對端測試都通過） | 通過 | C:\Project\NTUCDB\.claude\worktrees\check-j17-r2\.gate\J17-fix.json:9-21 |
| 關卡的 query-boundary、query-files、no-orm、spec-lock、secrets、isolation 全部 pass；commit 與受檢 commit 相同，沒有未提交的變更 | 通過 | .gate\J17-fix.json:4,7,23-111 |
| J17-1 規格：API-45 必填 `expected_status`（Pending 或 Published）；狀態不同時回 409 `state_conflict`；缺少或不合法時回 422；`self_review` 只在退回或核准 Pending 時檢查 | 規格已同步 | docs\spec\api_spec.md:463-469；docs\spec\transactions.md:89 |
| J17-1 API 層：`GradeRejectBody.expected_status` 型別為 `Literal["Pending","Published"]` 且必填；核准固定以 Pending 作為預期狀態 | 通過 | backend\app\api\admin.py:429-460 |
| J17-1 寫入交易 W-22：先鎖班次（AL-05），再鎖成績列（AL-07），然後比對 `current != expected_status` 並回 409；R-13 只在 Pending 時檢查；條件式 UPDATE 用 `from_status` 再確認一次狀態 | 通過 | backend\app\writes\grades.py:20-40,56-61,118-156 |
| J17-1 前端：「退回」送 Pending、「下架成績」送 Published，與畫面上顯示的狀態一致；模擬後端的行為與真後端相同（先 422，再 404、409、403） | 通過 | frontend\src\api\endpoints.ts:133-134；frontend\src\pages\admin\GradesPage.tsx:110-132；frontend\src\mock\server.ts:1161-1177；frontend\e2e\admin.spec.ts:55-69 |
| J17-1 併行測試：同時核准與退回同一份待審成績，20 輪都是恰好一方成功、輸的一方回 `state_conflict`；核准成功時最終狀態必為 Published，不會出現「先公開再被退回」 | 通過 | backend\tests\api\test_concurrency.py:163-190 |
| J17-1 以 Published 下架照常成功 | 通過 | backend\tests\api\test_concurrency.py:191-202；backend\tests\api\test_grades.py:89-91 |
| J17-1 指定交錯：核准交易持有鎖時，退回請求會被擋住；核准提交後，退回回 409，成績仍是 Published，reviewer 為核准者 | 通過 | backend\tests\api\test_concurrency.py:205-242 |
| J17-1 單元流程：已核准的成績以 Pending 退回時回 409、狀態不變；狀態已變時兩種 expected 都回 409；四種缺少或不合法的 body 都回 422；R-13 擋自己投稿的 Pending 成績（核准與退回都擋），自己已公開的成績可以下架 | 通過 | backend\tests\api\test_grades.py:84-96,101-117 |
| J17-2 `parse_extraction` 的錯誤訊息只有欄位名稱與型態（`from None`，不串接原例外）；超出範圍時只列欄位名稱，不帶值 | 通過 | backend\etl\gemini.py:120-154 |
| J17-2 非重試的 HTTP 錯誤只帶狀態碼；服務商的回應只用來判斷是否為每日配額 | 通過 | backend\etl\gemini.py:227-238 |
| J17-2 `run` 寫進 `detail` 的 `str(exc)[:200]` 與 `logger.exception` 來自上述例外，不含模型或服務商的回應 | 通過 | backend\etl\articles.py:420-430 |
| J17-2 測試：用合成字串模擬模型回送正文，確認日誌（caplog）、CSV、Gemini 快取、資料庫寫入參數都沒有該字串；失敗時不寫快取；不在清單中的標籤不會落地 | 通過 | backend\tests\etl\test_load.py:605-682；backend\tests\etl\test_rules.py:280-343 |
| J17-3 T-06：依管理紀錄（`ORDER BY log_id`）的最後一筆核對最終狀態；有成功的刪除時，最終必為 Deleted 且最後一筆紀錄是 Delete；紀錄筆數與成功的回應數相同 | 通過 | backend\tests\api\test_concurrency.py:514-544 |
| H-01 查詢檔標記之間的內容沒有被 agent 修改 | 通過 | .gate\J17-fix.json:73-81 |
| H-02 沒有 ORM 或 query builder | 通過 | .gate\J17-fix.json:82-88 |
| H-03 `grades.py` 中的 SELECT 都列在允許清單上（AL-05、AL-06、AL-07）；測試只讀狀態做斷言，沒有重做 query_catalog 的查詢 | 通過 | .gate\J17-fix.json:35-38；backend\app\writes\grades.py:13-40 |
| H-04 規格、角色檔、藍圖、gate.py 在本次變更中沒有被修改（API-45、W-22 的規格修改已在 base 中） | 通過 | .gate\J17-fix.json:89-95 |
| H-05 沒有提交機密 | 通過 | .gate\J17-fix.json:96-104 |
| H-06 沒有硬刪除；下架用 status 改為 Rejected | 通過 | backend\app\writes\grades.py:56-61,147 |
| H-07 schema 沒有變更 | 通過 | 本次變更沒有涉及 migration |
| H-08 沒有放寬或跳過測試；T-06 的斷言收緊；舊的退回測試因規格改為必填 `expected_status` 而更新 | 通過 | backend\tests\api\test_concurrency.py:536-544；backend\tests\api\test_grades.py:84-96 |
| H-11、H-12、H-13 沒有修改其他組員的產出；依賴的 #111 已合併；本次不涉及人工標註 | 通過 | 藍圖 3.0.24（docs\plan\roadmap.md:484） |
| H-14 錯誤訊息、日誌、CSV、快取都不含正文或模型回應 | 通過 | 同 J17-2 各項 |
| H-15 commit 標題只寫做了什麼（只能看到 git status 中的標題；PR 說明不在檢查目錄內，無法檢查） | 通過（範圍有限） | 受檢 commit e4042bb 的標題 |
| 簡報對照：PostgreSQL 預設 read committed 不防 lost update，所以以 `FOR UPDATE` 鎖列，鎖持有到交易結束（strict 2PL）；本次修正讓請求帶上預期狀態，補上「鎖後讀到的狀態被誤解為另一個動作」的漏洞，與簡報的 lost update 情境一致 | 符合 | .course\slides\DB2-04_transCon p24（lost update）、p54-55（隔離等級）、p71-74（2PL 與 strict 2PL） |

問題
沒有「必須修正」的項目，也沒有建議。
