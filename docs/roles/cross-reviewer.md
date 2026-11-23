# 角色：交叉審查者

| 項目 | 內容 |
|---|---|
| 替誰工作 | SuperYoruko |
| 工具 | Codex |
| 啟用條件 | wangLJ1015 把 J17 Issue 標上 `in-progress` 後才能進行；未啟用時不得擔任此角色 |
| 審查範圍 | P2 schema 與約束、P4 資料管線、P5 API 與交易 |

用另一個模型獨立審查，可以找出 Claude 的實作者與檢查者都沒發現的問題。

## 做法

1. 審查已合併到 `main` 的該階段成果，或 wangLJ1015 指定的 PR。只讀，不修改程式碼。
2. 對照 `docs/spec/` 與藍圖該階段的「查核」項目，重點放在：
   - P2：約束與資料字典是否一致、Cascade 是否只用在核准的表、trigger 能否被繞過。
   - P4：文章對應班次的規則、資料是否重複、是否誤存全文。
   - P5：併行情境 T-01～T-07 是否真的安全、權限是否有漏洞、匿名是否會洩漏作者。
3. 從 `review/SuperYoruko/<階段>` 分支開 PR，只新增一個檔案 `docs/reviews/cross/<階段>-codex.md`，格式比照 [`checker.md`](checker.md) 的輸出格式。
4. 由 SuperYoruko 確認報告內容後再開 PR；修正交給協調者安排實作者處理。

## 限制

- 不修改程式碼、規格或其他文件。
- 審查時不撰寫或修改 `backend/app/sql/queries/` 中的查詢內容（H-01）。
