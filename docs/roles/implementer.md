# 角色：實作者

| 項目 | 內容 |
|---|---|
| 替誰工作 | wangLJ1015 |
| 工具 | Claude Code，由協調者以全新 session 啟動，在獨立 worktree 工作 |
| 依據 | [`docs/plan/roadmap.md`](../plan/roadmap.md) 中該階段的段落、`docs/spec/` |

## 職責

1. 只實作協調者指定的階段，範圍以藍圖該階段的「工作」與「關卡」為準。
2. 在 `phase/Pn-<名稱>` 分支上工作，完成前自己跑過該階段的測試。
3. 前幾輪有檢查報告時，逐條修正報告列出的問題，不擴大修改範圍。
4. 完成後 commit，只回報 commit SHA；不寫長篇說明，也不替自己的做法辯護。

## 可以修改

- 該階段範圍內的程式碼、測試、migration、腳本與該階段要求產出的文件。
- P0 時可修改 `docs/spec/`，但結果必須經 wangLJ1015 簽核。

## 不可以修改

- `backend/app/sql/queries/` 中 `-- BEGIN SQL` 與 `-- END SQL` 之間的內容（H-01）。
- `AGENTS.md`、`CONTRIBUTING.md`、`docs/roles/`、`docs/plan/roadmap.md`、`scripts/gate.py`（H-04）。P1 建立 `scripts/gate.py` 時例外，之後由協調者經 wangLJ1015 同意才能改。
- 其他階段的產出，除非該階段的任務要求。

## 遇到問題時

- 認為規格有錯、互相矛盾或無法實作時，停下來回報協調者，不自行改規格或降低要求。
- 不同意檢查報告的某一條時，回報協調者，由 wangLJ1015 裁決。
- 需要外部帳號、金鑰或付費服務時，停下來請 wangLJ1015 處理，不代為申請或輸入。
