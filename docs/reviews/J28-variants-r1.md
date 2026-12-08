結果：PASS
階段：J28 替代寫法與量測（藍圖 3.0.28 P11-r2-1、P11-r2-2；3.0.31 J28-1、J28-2；tasks.md J28）
commit：11cb2348152edae500e24b38977540fc93c4677a

附註：
- 協調者的訊息開頭多了一句「你是本專案的檢查者。請先讀 AGENTS.md 與 docs/roles/checker.md，再依其規定檢查。」。這句不屬於固定範本的欄位，只是要我開始工作，判斷時沒有參考它。
- 我只有 Read、Grep、Glob，以下幾件事無法自己確認：commit 之間的 diff（包括 performance.md:448 所說「03526f7 之後只改文件與匯出的結果」）、Issue 與 PR 的狀態、協調者有沒有在 J28 Issue 留言（3.0.31「說明與審閱」）、`X02_preagg.sql` 是否真的由 wangLJ1015 本人撰寫，以及 performance.md:493、504 所說的合約測試與多組參數比對。替代寫法是否和原查詢等價，我是自己逐段比對 SQL 判斷的，另外對照了量測結果 JSON 裡的 `same_result`，沒有採信文件中的說法。
- 關卡輸出的 phase 寫 P11。J28 沒有登記自己的關卡，協調者沿用 P11 的關卡，artifacts 一項是 n/a。這和 J28-perf-r1 的處理方式相同，我認為可以接受。

逐項查核
| 項目 | 結果 | 依據（檔案:行號） |
|---|---|---|
| 關卡輸出：passed=true、uncommitted_changes=false、commit 和指定的 SHA 相同（base cdc5256 是含 3.0.31 的 main） | 通過 | .gate/J28-variants.json:3-7 |
| 關卡：1768 個測試全部通過、待完成 0；npm ci、前端建置、前端測試、E2E 都通過 | 通過 | .gate/J28-variants.json:16-20 |
| 關卡：query-boundary、query-files（27 個、空白 0）、no-orm、spec-lock、secrets、isolation 都通過 | 通過 | .gate/J28-variants.json:23-111 |
| P11-r2-1：4.3、4.4 節的 U04 原因改成和執行計畫一致。內容包括：PHIM7005 只有 1 個班次；planner 估 2 個班次、每班 17 列，實際有 8,351 列；所以選了 Bitmap Heap Scan，接著做 top-N heapsort；internal_review 的 join 在 LIMIT 之前。我逐行對照了引用的計畫行號 | 已修正 | performance.md:321-325,346；plans/U04-top-newest__I2.txt:33-35,43,55,59；plans/U04-top-newest__baseline.txt:55-61,65；plans/U04-top-newest-p100__I2__U04_keyset.txt:55,59 |
| P11-r2-2：6.1 節把 like_count 更新的成本寫成四次量測的範圍：35.3～40.2 ms，約 +30～50%。我核對了 35.5/27.4、38.0/27.4、35.3/26.8、40.2/26.8，數字正確 | 已修正（J28 新量的寫入數字沒有列入，見建議 1） | performance.md:355-359,388 |
| J28-perf-r1 的兩項建議：依 3.0.30 不修；perf_conninfo 只讀設定檔本身的機制還在 | 維持 | scripts/perf.py:614-662 |
| 3.0.31 J28-1：U01 的替代寫法放在 scripts/perf_variants/，U01.sql 沒有被改 | 通過 | scripts/perf_variants/U01_page_tags.sql；.gate/J28-variants.json:74-80 |
| J28-1 的「結果與順序完全相同」（我自己比對）：分數先依班次小計再加總，總和 ÷ 評價數，和 AVG 相同；avg_score 等於四項總和 ÷ (4×n)，是精確有理數，最後才四捨五入，符合 query_catalog 通用要求 6。四項分數都是 Not Null，所以不會有 AVG 略過空值的差別。internal_count = 評價數 − 站外評價數，依據是 G-01 的 constraint trigger，migration 中確實存在，perfdata 也沒有停用 trigger。top_tags 的排序與前 5 個的規則相同，沒有標籤時是空陣列。標籤篩選用 @>：空陣列全部通過、含空值時全部不通過，和原本 NOT EXISTS 的語意相同。分數門檻、輸出欄位的順序與型態、ORDER BY 和 tie-break 都和原寫法相同 | 通過 | U01_page_tags.sql:86-149,168-205,290-414；U01.sql:123-204,340-375；data_dictionary.md:196-199,216；0002_triggers.sql:58-73 |
| 3.0.31 J28-2：X01 的替代寫法改為先算成績、再彙總評價。latest_grades 的 DISTINCT ON 和 tie-break 都相同；HAVING 的 sum(count) 等於 count(*)；參與百分位排名的課程集合不變；ranked_courses 之後的部分逐行相同；X01.sql 沒有被改 | 通過 | X01_graded_first.sql:24-111；X01.sql:37-127 |
| 量測工具在比速度之前，先確認替代寫法的結果和原查詢完全相同：2 組設定 × 11 個案例，兩個 JSON 各有 11 個 same_result=true，沒有 false | 通過 | scripts/perf.py:940-943；perf/j28/adopted.json、baseline.json（same_result） |
| 3.0.31「依執行計畫為什麼比較快」：7.3～7.5 節引用的計畫行號與數字我都逐一核對過，全部相符。U01：SubPlan loops=21；12,682 個班次、8,185 門課；One-Time Filter: false；44,771 列；外層篩掉 7,283 列。X01：1,244 門課、5,207 個班次、21,921 列、3,222 個班次。X02：138,035 列變成 12,682 列；= ANY 作為索引條件 | 通過 | performance.md:475-511；perf/j28/plans/U01-all__adopted__U01_page_tags.txt:57,71-85,96,106-107；U01-tags__adopted__U01_page_tags.txt:92,112-114,127-129；X01-both__adopted.txt:44,53；X01-both__adopted__X01_graded_first.txt:8,89,93,96,103；X02-all__adopted__X02_preagg.txt:14,35-38；X02-one__adopted__X02_preagg.txt:36 |
| 7.2 和 7.6 節的數字和 results.md 一致：22 列的 p95／中位數、變化百分比、頁數與 temp read 都相同；「最小～最大不重疊」的說法逐列成立；7.6 說只有 adopted 下 score-p10 和 typical 兩案例不重疊，也正確 | 通過 | performance.md:456-473,517-526；perf/j28/results.md:13-56 |
| 7.1 節「32 組的 shared hit 與用到的索引都和 P11 相同」：我抽查了 U04-likes-p10、U04-typical、U01-q、X02-one、X01、X02-all，都相同 | 通過 | perf/results.md:23-92；perf/j28/results.md |
| 量測資料可追溯：兩個 JSON 的 commit 都是 03526f7、dirty=false；峰值 499,974,144 bytes 和 1.4、7.1 節的說法一致 | 通過 | perf/j28/adopted.json:8-10,2449；baseline.json:6-8；performance.md:109,448-450 |
| P11 的結果沒有被覆蓋：J28 的結果另外匯出到 perf/j28/；--export-dir 只能指定在 docs/report/perf 之下 | 通過（缺少測試，見建議 3） | scripts/perf.py:1276-1280,1335-1339 |
| 3.0.31 的最後一句：README 註明兩項例外，並說明例外只限三個檔 | 通過 | scripts/perf_variants/README.md:10 |
| 6.3 與 7.7 節寫明替代寫法換進查詢檔之前，API 仍然執行原查詢，所以 U01 的結論對目前的系統仍成立 | 通過 | performance.md:407,529-533 |
| perf branch 的刪除：寫明由 wangLJ1015 在 J28 量完後刪除，實際刪除由 P12 確認（J28 的完成條件，不在本次 commit 的範圍內） | 通過 | performance.md:13,426；tasks.md:166,169 |
| H-01：查詢檔沒有被改；agent 寫的替代寫法只有 3.0.27 與 3.0.31 核准的三個檔，都放在 backend/app/sql/queries/ 以外 | 通過 | .gate/J28-variants.json:74-80；README.md:9-10；performance.md:432-437 |
| H-02、H-03：沒有 ORM；backend/app/ 中沒有允許清單以外的讀取；替代寫法不會被 API 執行，重做查詢功能這一點屬於 3.0.27、3.0.31 的例外 | 通過 | .gate/J28-variants.json:23-88；scripts/perf.py:356 |
| H-04：規格、計畫、角色檔與關卡腳本都沒有被改 | 通過 | .gate/J28-variants.json:90-95 |
| H-05：沒有機密 | 通過 | .gate/J28-variants.json:97-104 |
| H-06、H-07：沒有硬刪除，也沒有 schema 變更；寫入量測在交易中執行後 ROLLBACK | 通過 | scripts/perf.py:978-993 |
| H-08：測試數維持 1768，沒有看到放寬測試的跡象（無法看 diff） | 未發現違規 | .gate/J28-variants.json:16 |
| H-13、H-14：本次沒有人工標註，也沒有存文章全文 | 通過 | 無相關變更 |
| H-15：最近三個 commit 的訊息只寫做了什麼與為什麼 | 通過 | 11cb234、03526f7、006e762 的訊息 |
| H-09、H-10、H-12：需要 PR 與 Issue 的資訊 | 無法驗證 | 無 |
| 課程簡報：CTE 的 materialize 與 planner 的關係 | 大致符合：U01 替代寫法用 `results AS MATERIALIZED`，但 results 只被引用一次。這和簡報「只有重複使用才 materialize」的一般建議不同。文件寫了理由：當作最佳化屏障，避免 planner 低估列數後改用 nested loop。從計畫看，外層才篩選（第 127-129 行），理由成立；但支持這個理由的試寫數據沒有放進版控（見建議 2） | DB1-04_advancedSQL p30；U01_page_tags.sql:19-22,168 |
| 課程簡報：DBMS 自己決定執行順序，以及用 EXPLAIN 看查詢計畫 | 符合：7.3～7.5 節以 EXPLAIN 說明改寫的效果，也說明偏斜資料讓 planner 估錯列數的情形 | DB1-05_bridging p13-16 |
| 課程簡報：效能要求高時直接寫 SQL；避免 SQL injection | 符合：替代寫法是純 SQL，參數用具名參數 | DB2-05_implementation p25 |

問題（沒有必須修正的項目，以下都是建議）
| 編號 | 嚴重度 | 檔案:行號 | 違反的規格或規則 | 說明 |
|---|---|---|---|---|
| 1 | 建議 | docs/report/performance.md:368,388；docs/report/perf/j28/results.md:64-67 | 3.0.27 P11-r1 建議 5、P11-r2 建議 2（不要只取對結論有利的那次量測） | J28 又量了一次寫入：W2 在 baseline 是 30.0 ms，在 adopted 是 38.1 ms，約 +27%，比 6.1 節寫的「四次量測約 +30～50%」的下限還低。performance.md 完全沒有提到 J28 的寫入數據，7.1 節只引用了這次的儲存量。建議在第 5 節或 6.1 節加上這第五次量測，或寫明 J28 的寫入數字不列入的理由，讓範圍和所有已提交的數據一致。不影響採用 I1 的結論。 |
| 2 | 建議 | docs/report/performance.md:488-489；scripts/perf_variants/U01_page_tags.sql:19-22,133-135 | 3.0.27 P11-r1 建議 5「試量數據若要引用，就放進版控」；DB1-04_advancedSQL p30 | 7.3 節第 4 點以試寫時的「21.7 秒、3,315 次 nested loop」作為使用 `results AS MATERIALIZED` 的依據；第 3 點也提到「只寫 tag = ANY(空值) 時會掃過整張表」，同樣是試寫時看到的計畫。但這些計畫和數據都不在版控中。MATERIALIZED 用在只引用一次的 CTE，和簡報的一般建議不同，所以這個理由更需要有證據。從已提交的計畫看，理由是成立的，但無法重現原先的反例。3.0.27 的這句話原本是針對 P11 的寫入量測，套用到 J28 是延伸，所以列為建議：可以把試寫的計畫放進 perf/j28/，或者把這兩句改寫成不依賴試寫數據的說法。由 wangLJ1015 裁決。 |
| 3 | 建議 | scripts/perf.py:1108-1131,1265-1299,1166；scripts/tests/test_perf.py | 3.0.27 P11-r1 建議 4（可重現性）；「長時間執行的檢查腳本」中的接續條件 | 用 `measure --config baseline --config adopted` 只量部分設定時，不會清掉 .perf/results/ 中其他設定（I1、I2、I3、no_like_remark_idx）的舊結果。cmd_export 會匯出所有存在的設定，也不檢查各設定的 commit 是否相同；results.md 的開頭只顯示第一個設定的 commit。所以照 7.1 節的兩行指令，在曾經跑過 P11 完整量測的目錄重做，perf/j28/ 會混進 P11（b49e0f8）的結果，標題卻寫成 J28 的 commit。這次實際匯出的內容只有 baseline 和 adopted，沒有發生這個問題。另外，新增的 `--export-dir`（包括限制在 docs/report/perf 之下）沒有對應的測試，測試數仍是 1768。建議在 export 時拒絕或標示 commit 不同的結果，或者只匯出指定的設定，並補上測試。P12 README 的重現步驟會用到這套工具。 |

相關檔案：
- C:\Project\NTUCDB\.claude\worktrees\check-j28-variants-r1\docs\report\performance.md
- C:\Project\NTUCDB\.claude\worktrees\check-j28-variants-r1\scripts\perf_variants\U01_page_tags.sql
- C:\Project\NTUCDB\.claude\worktrees\check-j28-variants-r1\scripts\perf_variants\X01_graded_first.sql
- C:\Project\NTUCDB\.claude\worktrees\check-j28-variants-r1\scripts\perf_variants\README.md
- C:\Project\NTUCDB\.claude\worktrees\check-j28-variants-r1\scripts\perf.py
- C:\Project\NTUCDB\.claude\worktrees\check-j28-variants-r1\docs\report\perf\j28\results.md
- C:\Project\NTUCDB\.claude\worktrees\check-j28-variants-r1\backend\app\sql\queries\U01.sql
- C:\Project\NTUCDB\.claude\worktrees\check-j28-variants-r1\backend\app\sql\queries\X01.sql
- C:\Project\NTUCDB\.claude\worktrees\check-j28-variants-r1\.gate\J28-variants.json
