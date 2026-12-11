// P-19 後臺：分析。X01～X05、N01、N02 各一個分頁，可調整參數，表格加圖表（API-60）。
// 畫面上只顯示 query_catalog.md 的分析名稱，不出現查詢代號；網址的查詢參數 q 仍用代號（藍圖 3.0.19 P8-5）。
// 參數與回傳欄位依 query_catalog.md 第 5 節；分頁與參數放在網址（UI-11）。
import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/endpoints";
import { keys } from "../../api/keys";
import type { AnalyticsId, AnalyticsResult, Term } from "../../api/types";
import { Async, Skeleton } from "../../components/Async";
import { DeptCombobox } from "../../components/DeptCombobox";
import { SelectField, TextField } from "../../components/forms";
import { useUrlParams } from "../../components/Pager";
import { formatDate, formatDateTime, formatDecimal, formatInt, formatTerm, taipeiDateInput } from "../../lib/format";
import { useDocumentTitle } from "../../lib/useDocumentTitle";

type Param = { name: string; label: string; type: "int" | "text" | "date" | "select" | "dept"; options?: [string, string][]; optional?: boolean; def: string };
interface Report {
  title: string;
  description: string;
  params: Param[];
  /**
   * 圖表：標籤欄與數值欄。positiveAccent：有正負的落差圖，正值的條用 accent、負值用灰色，
   * 數字另外標示正負號，條也依正負往左右延伸，不只靠顏色（3.0.19 P8-4）
   */
  chart: {
    label: (row: Row) => string;
    value: string;
    valueLabel: string;
    positiveAccent?: boolean;
    /** 同一列並列的補充說明 */
    detail?: (row: Row) => string;
    /** 圖表下方的說明 */
    note?: string;
  };
  /** 這份報表的欄位名稱與數值格式；沒有列出的欄位用共用的 COLUMN_LABELS 與 cell() */
  columns?: Record<string, { label: string; format?: (v: number) => string }>;
}
type Row = AnalyticsResult["items"][number];

// 日期參數的預設值依台北日期計算（P8-r6 建議 2）：台北 00:00～08:00 時 UTC 日期還是前一天
const today = new Date();
const daysAgo = (n: number) => taipeiDateInput(today, -n);
const tomorrow = taipeiDateInput(today, 1);

/** 0～1 的百分位差換成「+55 個百分位」「−20 個百分位」（3.0.20 P8-6；負號用 U+2212） */
function formatPercentileGap(v: number): string {
  const n = Math.round(v * 100);
  if (n > 0) return `+${formatInt(n)} 個百分位`;
  if (n < 0) return `−${formatInt(-n)} 個百分位`;
  return "0 個百分位";
}

/** 0～1 的百分位換成「高於 85% 的課」 */
function formatRankPct(v: number): string {
  return `高於 ${formatInt(Math.round(v * 100))}% 的課`;
}

const REPORTS: Record<AnalyticsId, Report> = {
  X01: {
    title: "評價甜度與實際高分比例的落差",
    description: "評價說甜、但實際 A 以上比例相對低的課程，或反過來的課程。口碑落差為正表示評價偏甜。",
    params: [
      { name: "min_remarks", label: "至少幾篇已公開評價", type: "int", def: "3" },
      { name: "dept_code", label: "系所（選填）", type: "dept", optional: true, def: "" },
      { name: "direction", label: "方向", type: "select", options: [["both", "兩者（依絕對值）"], ["over", "評價偏甜"], ["under", "評價偏嚴"]], def: "both" },
      { name: "limit", label: "列出幾門課", type: "int", def: "20" },
    ],
    chart: {
      label: (r) => `${r.course_code} ${r.course_name}`,
      value: "gap",
      valueLabel: "口碑落差（個百分位）",
      positiveAccent: true,
      detail: (r) =>
        [
          typeof r.sweetness_rank_pct === "number" && `甜度${formatRankPct(r.sweetness_rank_pct)}`,
          typeof r.high_grade_rank_pct === "number" && `A 以上比例${formatRankPct(r.high_grade_rank_pct)}`,
        ]
          .filter(Boolean)
          .join("・"),
      note: "在符合條件的課程中，分別依甜度與 A 以上比例排名；口碑落差為正，表示評價說它甜的程度超過它實際給分的程度，為負表示實際給分比口碑更甜。",
    },
    // 3.0.20 P8-6：gap 在畫面上稱「口碑落差」，以個百分位表示；兩個排名以「高於 N% 的課」表示
    columns: {
      gap: { label: "口碑落差", format: formatPercentileGap },
      sweetness_rank_pct: { label: "甜度排名", format: formatRankPct },
      high_grade_rank_pct: { label: "A 以上比例排名", format: formatRankPct },
    },
  },
  X02: {
    title: "教師跨學期品質趨勢",
    description:
      "用來判斷某位教師的舊評價是否仍代表現況（例如教法改變後品質分數明顯上升或下降），不作為教師排名。列出每位教師每學期的品質平均、與前一學期的差、三學期移動平均與累積平均。",
    params: [
      { name: "instructor_id", label: "教師代號（選填）", type: "int", optional: true, def: "" },
      { name: "dept_code", label: "系所（選填）", type: "dept", optional: true, def: "" },
      { name: "min_remarks", label: "每學期至少幾篇評價", type: "int", def: "3" },
      { name: "limit", label: "列出幾位教師", type: "int", def: "10" },
    ],
    chart: {
      // 學期與全站一致用 formatTerm，暑期顯示為「113-暑」（P8-r6 建議 4）
      label: (r) => `${r.instructor_name} ${formatTerm({ academic_year: Number(r.academic_year), term: Number(r.term) as Term })}`,
      value: "avg_quality",
      valueLabel: "品質平均",
    },
  },
  X03: {
    title: "各系所評價覆蓋率與互動量",
    description: "期間內有開課的課程中，有已公開評價的比例，以及讚、留言、收藏的互動量。",
    params: [
      { name: "from_year", label: "起始學年度", type: "int", def: "113" },
      { name: "to_year", label: "結束學年度", type: "int", def: "114" },
      { name: "college_name", label: "學院（選填）", type: "text", optional: true, def: "" },
    ],
    chart: { label: (r) => String(r.dept_name), value: "coverage_ratio", valueLabel: "覆蓋率" },
  },
  X04: {
    title: "審核時效與待審積壓",
    description: "依日或週統計評價與成績的審核數、核准率、時效中位數與第 90 百分位，以及區間結束時的待審數。",
    params: [
      { name: "from_time", label: "開始日期", type: "date", def: daysAgo(28) },
      { name: "to_time", label: "結束日期（不含）", type: "date", def: tomorrow },
      { name: "bucket", label: "區間", type: "select", options: [["week", "每週"], ["day", "每日"]], def: "week" },
    ],
    chart: {
      // 依台北日期顯示，與表格的「區間開始」一致；後端以 UTC 回傳時也不會早一天（P8-r6 問題 1）
      label: (r) => `${formatDate(String(r.period_start))} ${r.item_type === "remark" ? "評價" : "成績"}`,
      value: "backlog_at_end",
      valueLabel: "待審積壓",
    },
  },
  X05: {
    title: "標籤共現與分數關聯",
    description: "常一起出現的標籤組合（lift > 1 表示比隨機更常一起出現），以及帶有這組標籤的評價平均分數。",
    params: [
      { name: "min_pair_count", label: "至少共現幾次", type: "int", def: "2" },
      { name: "kind", label: "評價種類", type: "select", options: [["", "全部"], ["internal", "站內"], ["external", "站外"]], optional: true, def: "" },
      { name: "limit", label: "列出幾組", type: "int", def: "20" },
    ],
    chart: { label: (r) => `${r.tag_a}＋${r.tag_b}`, value: "lift", valueLabel: "lift" },
  },
  N01: {
    title: "零結果搜尋詞排行",
    description: "期間內常搜尋不到課程、最近一次仍查不到的關鍵字；可以用來補資料或調整搜尋。資料來自 MongoDB 的搜尋紀錄。",
    params: [
      { name: "since", label: "開始日期", type: "date", def: daysAgo(30) },
      { name: "until", label: "結束日期（不含）", type: "date", def: tomorrow },
      { name: "min_count", label: "至少幾次零結果", type: "int", def: "3" },
      { name: "limit", label: "列出幾個詞", type: "int", def: "20" },
    ],
    chart: { label: (r) => String(r.q_norm), value: "distinct_visitors", valueLabel: "不同訪客數" },
  },
  N02: {
    title: "高瀏覽但評價少的課程",
    description: "瀏覽的訪客多、已公開評價少的課程，適合優先邀請修課者評價。瀏覽紀錄來自 MongoDB，評價數來自關聯式資料庫。",
    params: [
      { name: "since", label: "瀏覽開始日期", type: "date", def: daysAgo(30) },
      { name: "until", label: "瀏覽結束日期（不含）", type: "date", def: tomorrow },
      { name: "top_n", label: "先取瀏覽最多的幾門", type: "int", def: "100" },
      { name: "max_remarks", label: "已公開評價至多幾篇", type: "int", def: "5" },
      { name: "recent_since", label: "近期評價的起算日", type: "date", def: daysAgo(180) },
      { name: "limit", label: "列出幾門課", type: "int", def: "20" },
    ],
    chart: { label: (r) => `${r.course_code} ${r.course_name}`, value: "distinct_visitors", valueLabel: "不同訪客數" },
  },
};

const COLUMN_LABELS: Record<string, string> = {
  course_code: "課號",
  course_name: "課名",
  dept_code: "系所代碼",
  dept_name: "系所",
  college_name: "學院",
  remark_count: "評價數",
  avg_sweetness: "甜度平均",
  sweetness_rank_pct: "甜度百分位",
  graded_offering_count: "有成績的班次",
  high_grade_pct: "A 以上（%）",
  high_grade_rank_pct: "A 以上百分位",
  gap: "口碑落差",
  instructor_id: "教師代號",
  instructor_name: "教師",
  academic_year: "學年度",
  term: "學期",
  avg_quality: "品質平均",
  prev_avg_quality: "前一學期",
  delta: "差",
  moving_avg_3: "三學期移動平均",
  cumulative_avg: "累積平均",
  course_count: "課程數",
  covered_course_count: "有評價的課程",
  coverage_ratio: "覆蓋率",
  internal_count: "站內",
  external_count: "站外",
  like_count: "讚",
  comment_count: "留言",
  bookmark_count: "收藏",
  interactions_per_remark: "每篇互動",
  coverage_rank: "名次",
  period_start: "區間開始",
  item_type: "種類",
  decided_count: "審核數",
  approved_count: "核准數",
  approve_rate: "核准率",
  median_latency_hours: "時效中位數（小時）",
  p90_latency_hours: "時效 P90（小時）",
  backlog_at_end: "期末待審",
  tag_a: "標籤 A",
  tag_b: "標籤 B",
  pair_count: "共現次數",
  tag_a_count: "A 次數",
  tag_b_count: "B 次數",
  lift: "lift",
  avg_score_with_pair: "共現平均分",
  avg_score_overall: "整體平均分",
  score_diff: "差",
  q_norm: "搜尋詞",
  zero_result_count: "零結果次數",
  search_count: "搜尋次數",
  zero_ratio: "零結果比例",
  distinct_visitors: "不同訪客",
  last_searched_at: "最近搜尋",
  last_result_count: "最近結果數",
  view_count: "瀏覽次數",
  published_remark_count: "已公開評價",
  recent_remark_count: "近期評價",
  visitors_per_remark: "每篇評價的訪客",
  rank: "名次",
};

function cell(key: string, v: Row[string]): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "boolean") return v ? "是" : "否";
  if (typeof v === "number") return Number.isInteger(v) ? formatInt(v) : formatDecimal(v);
  if (key === "item_type") return v === "remark" ? "評價" : v === "grade" ? "成績" : v;
  if (/^\d{4}-\d{2}-\d{2}T/.test(v)) return formatDateTime(v);
  return v;
}

/** 橫條圖：數值以條長呈現，旁邊另寫數字（不只靠圖形，UI-4）；負值往左 */
function BarChart({ rows, chart, columns }: { rows: Row[]; chart: Report["chart"]; columns?: Report["columns"] }) {
  const values = rows.map((r) => (typeof r[chart.value] === "number" ? (r[chart.value] as number) : 0));
  const max = Math.max(...values.map(Math.abs), 0) || 1;
  const hasNegative = values.some((v) => v < 0);
  const barClass = (v: number) =>
    v < 0 ? "bar-chart__bar bar-chart__bar--neg" : chart.positiveAccent && v > 0 ? "bar-chart__bar bar-chart__bar--accent" : "bar-chart__bar";
  /** 有正負的圖表，正值也寫出「+」，正負不只靠條的顏色與方向 */
  const format = columns?.[chart.value]?.format;
  const valueText = (r: Row, v: number) =>
    format && typeof r[chart.value] === "number" ? format(v) : `${hasNegative && v > 0 ? "+" : ""}${cell(chart.value, r[chart.value])}`;
  return (
    <figure className="bar-chart">
      <figcaption className="caption">{chart.valueLabel}</figcaption>
      <ul aria-hidden="true">
        {rows.slice(0, 15).map((r, i) => (
          <li key={i} className="bar-chart__row">
            {chart.detail ? (
              <span className="bar-chart__label bar-chart__label--detail">
                <span className="bar-chart__name">{chart.label(r)}</span>
                <span className="bar-chart__detail">{chart.detail(r)}</span>
              </span>
            ) : (
              <span className="bar-chart__label">{chart.label(r)}</span>
            )}
            <span className={hasNegative ? "bar-chart__track bar-chart__track--signed" : "bar-chart__track"}>
              <span
                className={barClass(values[i])}
                style={{ width: `${(Math.abs(values[i]) / max) * (hasNegative ? 50 : 100)}%` }}
              />
            </span>
            <span className="bar-chart__value num">{valueText(r, values[i])}</span>
          </li>
        ))}
      </ul>
      {chart.note && <p className="caption bar-chart__note">{chart.note}</p>}
    </figure>
  );
}

function toApiParams(report: Report, values: Record<string, string>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const p of report.params) {
    const v = values[p.name] ?? p.def;
    if (v === "" && p.optional) continue;
    out[p.name] = p.type === "date" ? new Date(`${v}T00:00:00+08:00`).toISOString() : v;
  }
  return out;
}

function ParamForm({ report, current, onApply }: { report: Report; current: Record<string, string>; onApply: (v: Record<string, string>) => void }) {
  const [draft, setDraft] = useState(current);
  const hasDept = report.params.some((p) => p.type === "dept");
  const departments = useQuery({ queryKey: keys.departments.list({}), queryFn: () => api.departments(), enabled: hasDept });
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    onApply(draft);
  };
  return (
    <form className="filter-row" onSubmit={onSubmit}>
      {report.params.map((p) =>
        p.type === "dept" ? (
          <DeptCombobox
            key={p.name}
            label={p.label}
            emptyLabel="全部系所"
            departments={departments.data?.items}
            value={draft[p.name]}
            onChange={(code) => setDraft({ ...draft, [p.name]: code })}
            showCode
          />
        ) : p.type === "select" ? (
          <SelectField key={p.name} label={p.label} value={draft[p.name]} onChange={(e) => setDraft({ ...draft, [p.name]: e.target.value })}>
            {p.options!.map(([v, label]) => (
              <option key={v} value={v}>
                {label}
              </option>
            ))}
          </SelectField>
        ) : (
          <TextField
            key={p.name}
            label={p.label}
            type={p.type === "int" ? "number" : p.type === "date" ? "date" : "text"}
            inputMode={p.type === "int" ? "numeric" : undefined}
            value={draft[p.name]}
            onChange={(e) => setDraft({ ...draft, [p.name]: e.target.value })}
          />
        ),
      )}
      <button type="submit" className="button-primary">
        執行分析
      </button>
    </form>
  );
}

function ReportPanel({ id }: { id: AnalyticsId }) {
  const report = REPORTS[id];
  const [params, update] = useUrlParams();
  const current = Object.fromEntries(report.params.map((p) => [p.name, params.get(p.name) ?? p.def]));
  const apiParams = toApiParams(report, current);
  const result = useQuery({ queryKey: keys.admin.analytics(id, apiParams), queryFn: () => api.analytics(id, apiParams) });

  return (
    <>
      <h2 className="section-title">{report.title}</h2>
      <p className="mute">{report.description}</p>
      {/* 網址改變時（例如按上一頁）以 key 重新建立，輸入框跟著更新（UI-11） */}
      <ParamForm key={JSON.stringify(current)} report={report} current={current} onApply={(v) => update(v)} />
      <Async query={result} skeleton={<Skeleton lines={8} />} pendingName={report.title}>
        {(data) =>
          data.items.length === 0 ? (
            <p className="empty mute">這組參數沒有結果，可以放寬條件（例如降低門檻、拉長期間）。</p>
          ) : (
            <>
              <BarChart rows={data.items} chart={report.chart} columns={report.columns} />
              <div className="table-scroll" role="region" aria-label={`${report.title}的結果`}>
                <table className="data-table">
                  <thead>
                    <tr>
                      {Object.keys(data.items[0]).map((k) => (
                        <th key={k} scope="col">
                          {report.columns?.[k]?.label ?? COLUMN_LABELS[k] ?? k}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((row, i) => (
                      <tr key={i}>
                        {Object.entries(row).map(([k, v]) => (
                          <td key={k} className={typeof v === "number" ? "num" : "data-table__text"}>
                            {typeof v === "number" && report.columns?.[k]?.format ? report.columns[k].format!(v) : cell(k, v)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )
        }
      </Async>
    </>
  );
}

export function AdminAnalyticsPage() {
  useDocumentTitle("分析");
  const [params] = useUrlParams();
  const ids = Object.keys(REPORTS) as AnalyticsId[];
  const tabParam = params.get("q") as AnalyticsId | null;
  const id: AnalyticsId = tabParam && ids.includes(tabParam) ? tabParam : "X01";
  return (
    <>
      <h1 className="page-title">分析</h1>
      <nav className="tabs tabs--sub" aria-label="分析報表">
        {ids.map((k) => (
          <Link key={k} to={`/admin/analytics?q=${k}`} aria-current={id === k ? "page" : undefined}>
            {REPORTS[k].title}
          </Link>
        ))}
      </nav>
      <section className="tab-panel">
        <ReportPanel key={id} id={id} />
      </section>
    </>
  );
}
