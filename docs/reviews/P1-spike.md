# P1 實測結果

> 由 `scripts/spike/p1_spike.py` 於 2026-11-12T23:40:39+08:00 產生；PostgreSQL 18.6 (ac70818)。重跑指令見該檔開頭。
> 量測對象是 Neon 的 test branch，所有物件建立在 schema `p1_spike`，量測後已刪除。

## 1 容量（藍圖 3.4、D-07）

與 `REMARK_LIKE` 相同結構：(`user_id`, `remark_id`) 主鍵，另加 `remark_id` 索引。

| 項目 | 數值 |
|---|---|
| 筆數 | 1,000,000 |
| `COPY` 時間 | 2.11 秒 |
| 建立 `remark_id` 索引時間 | 0.64 秒 |
| 資料（heap） | 49.8 MB |
| 索引（主鍵＋`remark_id`） | 48.5 MB |
| 合計 | 98.3 MB |
| 每筆含索引 | 103.1 bytes（藍圖估 120 bytes） |
| 推估 3,000,000 筆 | 294.9 MB（免費版上限 1 GB） |
| 量測當下整個資料庫 | 105.7 MB |

## 2 延遲

同一條連線連續執行不讀表的語句，暖機一次後取樣；連線時間另外量 5 次。

| 端點 | 第一次連線 | 連線中位數 | 來回中位數 | 來回 p95 | 取樣數 |
|---|---|---|---|---|---|
| pooled（-pooler） | 516.7 ms | 501.3 ms | 80.74 ms | 83.38 ms | 50 |
| direct | 516.4 ms | 511.03 ms | 80.54 ms | 80.96 ms | 50 |

「第一次連線」包含 Neon 閒置後的冷啟動（若當時已喚醒則不含）。

## 3 `pg_trgm` 對中文的效果（G-18）

資料庫 locale：collate `C.UTF-8`、ctype `C.UTF-8`、編碼 `UTF8`。合成課名 20,000 筆，GIN（`gin_trgm_ops`）索引 0.48 MB。

`show_trgm` 的結果（空陣列表示 `pg_trgm` 在這個 locale 下不處理中文字）：

- `微積`：3 個 trigram
- `微積分`：4 個 trigram

部分比對（`LIKE '%關鍵字%'`）：

| 關鍵字 | 字數 | 命中筆數 | 無索引 | 有 GIN trgm 索引 | 計畫是否用到索引 |
|---|---|---|---|---|---|
| 微積 | 2 | 433 | 2.1 ms | 1.89 ms | 否 |
| 微積分 | 3 | 433 | 1.88 ms | 0.27 ms | 是 |
| 資料 | 2 | 795 | 1.72 ms | 1.95 ms | 否 |
| 資料庫 | 3 | 395 | 1.6 ms | 0.27 ms | 是 |
| 資料庫管理 | 5 | 395 | 1.65 ms | 0.29 ms | 是 |
| 機率 | 2 | 417 | 1.83 ms | 1.77 ms | 否 |
| 經濟學原理 | 5 | 423 | 1.89 ms | 0.31 ms | 是 |

相似度比對（`%` 運算子，預設門檻，依相似度取前 20）：

| 關鍵字 | 回傳筆數 | 執行時間 | 計畫是否用到索引 |
|---|---|---|---|
| 微積 | 20 | 0.57 ms | 是 |
| 微積分 | 20 | 0.49 ms | 是 |
| 資料 | 7 | 0.51 ms | 是 |
| 資料庫 | 20 | 1.22 ms | 是 |
| 資料庫管理 | 20 | 1.13 ms | 是 |
| 機率 | 20 | 0.58 ms | 是 |
| 經濟學原理 | 20 | 0.99 ms | 是 |

## 4 原始數據

```json
{
  "measured_at": "2026-11-12T23:40:39+08:00",
  "latency": [
    {
      "endpoint": "pooled（-pooler）",
      "first_connect_ms": 516.7,
      "connect_median_ms": 501.3,
      "roundtrip_median_ms": 80.74,
      "roundtrip_p95_ms": 83.38,
      "rounds": 50
    },
    {
      "endpoint": "direct",
      "first_connect_ms": 516.4,
      "connect_median_ms": 511.03,
      "roundtrip_median_ms": 80.54,
      "roundtrip_p95_ms": 80.96,
      "rounds": 50
    }
  ],
  "server_version": "18.6 (ac70818)",
  "capacity": {
    "rows": 1000000,
    "copy_seconds": 2.11,
    "index_seconds": 0.64,
    "heap_mb": 49.8,
    "indexes_mb": 48.5,
    "total_mb": 98.3,
    "bytes_per_row": 103.1,
    "projected_mb_at_target": 294.9,
    "database_mb_during_spike": 105.7
  },
  "trgm": {
    "locale": {
      "collate": "C.UTF-8",
      "ctype": "C.UTF-8",
      "encoding": "UTF8"
    },
    "rows": 20000,
    "show_trgm": {
      "微積": [
        "0xc52a10",
        "0xfb0c3d",
        "0x0ad458"
      ],
      "微積分": [
        "0xa0156d",
        "0xc52a10",
        "0x0ad458",
        "0x0e8ee1"
      ]
    },
    "like": {
      "微積": {
        "seq_scan": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 2.1,
          "client_median_ms": 83.35,
          "rows": 433
        },
        "gin_trgm": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 1.89,
          "client_median_ms": 86.18,
          "rows": 433
        }
      },
      "微積分": {
        "seq_scan": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 1.88,
          "client_median_ms": 83.12,
          "rows": 433
        },
        "gin_trgm": {
          "uses_trgm_index": true,
          "top_node": "Bitmap Heap Scan",
          "execution_ms": 0.27,
          "client_median_ms": 81.67,
          "rows": 433
        }
      },
      "資料": {
        "seq_scan": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 1.72,
          "client_median_ms": 83.41,
          "rows": 795
        },
        "gin_trgm": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 1.95,
          "client_median_ms": 85.99,
          "rows": 795
        }
      },
      "資料庫": {
        "seq_scan": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 1.6,
          "client_median_ms": 83.03,
          "rows": 395
        },
        "gin_trgm": {
          "uses_trgm_index": true,
          "top_node": "Bitmap Heap Scan",
          "execution_ms": 0.27,
          "client_median_ms": 81.46,
          "rows": 395
        }
      },
      "資料庫管理": {
        "seq_scan": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 1.65,
          "client_median_ms": 83.06,
          "rows": 395
        },
        "gin_trgm": {
          "uses_trgm_index": true,
          "top_node": "Bitmap Heap Scan",
          "execution_ms": 0.29,
          "client_median_ms": 81.55,
          "rows": 395
        }
      },
      "機率": {
        "seq_scan": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 1.83,
          "client_median_ms": 83.26,
          "rows": 417
        },
        "gin_trgm": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 1.77,
          "client_median_ms": 86.41,
          "rows": 417
        }
      },
      "經濟學原理": {
        "seq_scan": {
          "uses_trgm_index": false,
          "top_node": "Seq Scan",
          "execution_ms": 1.89,
          "client_median_ms": 83.47,
          "rows": 423
        },
        "gin_trgm": {
          "uses_trgm_index": true,
          "top_node": "Bitmap Heap Scan",
          "execution_ms": 0.31,
          "client_median_ms": 81.51,
          "rows": 423
        }
      }
    },
    "similarity": {
      "微積": {
        "uses_trgm_index": true,
        "top_node": "Limit",
        "execution_ms": 0.57,
        "client_median_ms": 81.91,
        "rows": 20
      },
      "微積分": {
        "uses_trgm_index": true,
        "top_node": "Limit",
        "execution_ms": 0.49,
        "client_median_ms": 81.92,
        "rows": 20
      },
      "資料": {
        "uses_trgm_index": true,
        "top_node": "Limit",
        "execution_ms": 0.51,
        "client_median_ms": 81.85,
        "rows": 7
      },
      "資料庫": {
        "uses_trgm_index": true,
        "top_node": "Limit",
        "execution_ms": 1.22,
        "client_median_ms": 82.01,
        "rows": 20
      },
      "資料庫管理": {
        "uses_trgm_index": true,
        "top_node": "Limit",
        "execution_ms": 1.13,
        "client_median_ms": 82.46,
        "rows": 20
      },
      "機率": {
        "uses_trgm_index": true,
        "top_node": "Limit",
        "execution_ms": 0.58,
        "client_median_ms": 81.96,
        "rows": 20
      },
      "經濟學原理": {
        "uses_trgm_index": true,
        "top_node": "Limit",
        "execution_ms": 0.99,
        "client_median_ms": 82.46,
        "rows": 20
      }
    },
    "index_mb": 0.48
  }
}
```

## 5 結論與待決定事項

本節由實作者依上面的數據撰寫，不是腳本產生的；重跑腳本會覆寫整個檔案，重跑後要把本節補回。

### 5.1 容量

- 100 萬筆含索引 98.3 MB，每筆 103.1 bytes，低於藍圖估的 120 bytes。
- 依此推估 300 萬筆約 295 MB，在 Neon 免費版 1 GB 上限內，藍圖 3.4 的資料量規劃不需要調整。
- 這個數字只量了一張兩個整數欄位的表。評價、留言等有文字欄位的表每筆會大得多，P2 建完 schema、P11 放大資料前要再量一次。

### 5.2 延遲

- 每次來回約 80 ms，pooled 與 direct 沒有差別。
- 建立一條新連線約 500 ms，所以後端必須用連線池，不能每個請求各開一條連線（目前的 `backend/app/db.py` 已是連線池）。
- 一個 API 內每多一次資料庫來回就多 80 ms。交易要盡量減少來回次數，查詢要一次取回需要的資料，不要在迴圈裡逐筆查。
- 這次量測沒有遇到冷啟動（第一次連線與之後相同）。Neon 閒置後喚醒的時間沒有量到，Demo 前要先打一次健康檢查喚醒。

### 5.3 中文搜尋（G-18）

實測到的事實：

- 這個資料庫的 locale 是 `C.UTF-8`，`pg_trgm` 會處理中文字（`show_trgm` 不是空陣列）。
- 部分比對在關鍵字三個字以上時用得到 GIN trigram 索引，執行時間從約 1.8 ms 降到約 0.3 ms。
- 部分比對在關鍵字兩個字時用不到索引，退回循序掃描。兩萬筆時循序掃描約 2 ms。
- 相似度比對都用得到索引，但對短關鍵字會漏掉結果：「資料」用部分比對命中 795 筆，用相似度（預設門檻）只回 7 筆。
- 兩萬筆的課名表上，各種做法在資料庫內的執行時間都在 2 ms 以內，遠小於 80 ms 的網路來回。課程表的實際規模是數萬筆，搜尋的回應時間由網路決定，不是由比對方式決定。

U01 要求 2 的比對方式有三個選項，由 wangLJ1015 決定後寫進 `docs/spec/query_catalog.md`：

| 選項 | 做法 | 優點 | 缺點 |
|---|---|---|---|
| A | 只用部分比對，加 GIN trigram 索引 | 結果完整且好解釋：課名包含關鍵字就命中。三個字以上用得到索引 | 兩個字以下循序掃描（實測約 2 ms，可以接受）。打錯字找不到 |
| B | 只用相似度比對 | 都用得到索引，容許錯字，可依相似度排序 | 短關鍵字漏掉大量結果（「資料」795 筆只回 7 筆），使用者會以為課不存在 |
| C | 部分比對決定是否命中，相似度只用來排序 | 結果與 A 一樣完整，排序較貼近關鍵字 | 查詢較複雜，排序規則要另外寫進規格並測試 |

實作者的建議是 A：規格目前已暫定部分比對，實測顯示它在這個資料量下沒有效能問題，而 B 的漏結果會直接影響使用者。要不要為排序採用 C，可以等 P3 寫 U01 時再決定。

### 5.4 留在 test branch 上的東西

- schema `p1_spike` 與其中的 100 萬筆資料已刪除，量測後資料庫大小回到 7.6 MB。
- 擴充套件 `pg_trgm` 仍留在 test branch（腳本以 `CREATE EXTENSION IF NOT EXISTS` 啟用，沒有移除）。P2 的 migration 若採用 trigram 索引本來就需要它；不需要的話可以手動移除。
- 實測沒有連到 `DATABASE_URL` 與 `DATABASE_URL_DIRECT` 指向的 branch。
