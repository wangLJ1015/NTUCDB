// 搜尋結果（P-02）預覽：以課程頁的帳冊風格延伸。條件全部放在網址參數（UI-11）。
// 比對與排序在這裡用模擬資料示範；正式比對由查詢 U01 負責。
import { useId, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Flag, QueryPending, Seal } from "../../components/ledger";
import { formatInt, formatScore, formatTerm } from "../../lib/format";
import { deptOptions, searchMock, type SearchMockItem } from "../../preview/mockData";
import { PreviewFrame } from "./PreviewFrame";

const SORTS = {
  avg_score: "平均分數高到低",
  remark_count: "評價數多到少",
  course_code: "課號",
} as const;
type SortKey = keyof typeof SORTS;

const MIN_AVG = ["", "3", "3.5", "4", "4.5"] as const;

interface Hit extends SearchMockItem {
  matched_old_name: string | null;
}

function search(q: string, dept: string, minAvg: number | null, sort: SortKey): Hit[] {
  const keyword = q.trim().toLowerCase();
  const hits: Hit[] = [];
  for (const item of searchMock) {
    if (dept && item.dept_code !== dept) continue;
    if (minAvg !== null && (item.avg.avg_score === null || item.avg.avg_score < minAvg)) continue;
    if (!keyword) {
      hits.push({ ...item, matched_old_name: null });
      continue;
    }
    if (item.course_name.toLowerCase().includes(keyword) || item.course_code.toLowerCase().includes(keyword)) {
      hits.push({ ...item, matched_old_name: null });
      continue;
    }
    const old = item.old_names.find((n) => n.toLowerCase().includes(keyword));
    if (old) hits.push({ ...item, matched_old_name: old });
  }
  const byAvg = (h: Hit) => h.avg.avg_score ?? -1;
  return hits.sort((a, b) => {
    if (sort === "course_code") return a.course_code.localeCompare(b.course_code);
    if (sort === "remark_count") return b.internal_count + b.external_count - (a.internal_count + a.external_count);
    return byAvg(b) - byAvg(a);
  });
}

function ResultRow({ hit }: { hit: Hit }) {
  const to = hit.preview_case ? `/preview/course?case=${hit.preview_case}` : `/courses/${hit.course_code}`;
  const count = hit.internal_count + hit.external_count;
  return (
    <li className="result">
      <div className="result__main">
        <h2 className="result__name">
          <Link className="result__link" to={to}>
            {hit.course_name}
          </Link>
        </h2>
        {(hit.matched_old_name || !hit.is_recently_offered) && (
          <p className="result__flags">
            {hit.matched_old_name && <Flag tone="mute">原課名：{hit.matched_old_name}</Flag>}
            {!hit.is_recently_offered && <Flag>近期未開課</Flag>}
          </p>
        )}
        <p className="result__meta caption">
          <span className="mono">{hit.course_code}</span>　<span className="mono">{hit.course_identifier}</span>　{hit.dept_name}，
          {formatInt(hit.credits)} 學分
          {hit.last_offered && <>，最近開課 {formatTerm(hit.last_offered)}</>}
        </p>
        {hit.top_tags.length > 0 && <p className="result__tags caption">{hit.top_tags.map((t) => `＃${t}`).join(" ")}</p>}
      </div>
      <dl className="result__scores num">
        {(
          [
            ["品質", hit.avg.quality],
            ["涼度", hit.avg.coolness],
            ["甜度", hit.avg.sweetness],
            ["扎實度", hit.avg.substance],
          ] as const
        ).map(([label, value]) => (
          <div key={label} className="result__score">
            <dt>{label}</dt>
            <dd>{formatScore(value)}</dd>
          </div>
        ))}
      </dl>
      <div className="result__seal">
        <Seal value={hit.avg.avg_score} size="row" />
        <p className="caption num">
          {count === 0 ? "尚無評價" : `站內 ${formatInt(hit.internal_count)}、站外 ${formatInt(hit.external_count)}`}
        </p>
      </div>
    </li>
  );
}

/** 關鍵字表單；網址的 q 改變時（例如按上一頁）以 key 重新建立，輸入框跟著更新 */
function SearchForm({ initial, onSearch }: { initial: string; onSearch: (q: string) => void }) {
  const [draft, setDraft] = useState(initial);
  const id = useId();
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    onSearch(draft.trim());
  };
  return (
    <form className="search-form" role="search" onSubmit={onSubmit}>
      <div className="field search-form__field">
        <label htmlFor={id}>課名、課號或舊課名</label>
        <input
          id={id}
          type="search"
          name="q"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          enterKeyHint="search"
          autoComplete="off"
        />
      </div>
      <button type="submit" className="button-primary">
        搜尋課程
      </button>
    </form>
  );
}

export function SearchPreview() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "資料庫";
  const dept = params.get("dept") ?? "";
  const minAvgParam = params.get("min_avg") ?? "";
  const sortParam = params.get("sort") ?? "avg_score";
  const sort: SortKey = sortParam in SORTS ? (sortParam as SortKey) : "avg_score";
  const pending = params.get("case") === "pending";
  const minAvg = minAvgParam === "" ? null : Number(minAvgParam);
  const ids = { dept: useId(), min: useId(), sort: useId() };

  const update = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value === "") next.delete(key);
      else next.set(key, value);
    }
    setParams(next);
  };

  const onSearch = (keyword: string) => {
    // 關鍵字清空時保留空字串，代表「全部課程」，不回到預設關鍵字
    const next = new URLSearchParams(params);
    next.set("q", keyword);
    setParams(next);
  };

  const hits = search(q, dept, minAvg, sort);
  const filtersActive = dept !== "" || minAvg !== null;

  const filters = (
    <div className="filters">
      <div className="field">
        <label htmlFor={ids.dept}>系所</label>
        <select id={ids.dept} value={dept} onChange={(e) => update({ dept: e.target.value })}>
          <option value="">全部系所</option>
          {deptOptions.map((d) => (
            <option key={d.dept_code} value={d.dept_code}>
              {d.dept_name}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor={ids.min}>平均分數至少</label>
        <select id={ids.min} value={minAvgParam} onChange={(e) => update({ min_avg: e.target.value })}>
          {MIN_AVG.map((v) => (
            <option key={v} value={v}>
              {v === "" ? "不限" : `${v} 分`}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor={ids.sort}>排序</label>
        <select id={ids.sort} value={sort} onChange={(e) => update({ sort: e.target.value })}>
          {(Object.keys(SORTS) as SortKey[]).map((k) => (
            <option key={k} value={k}>
              {SORTS[k]}
            </option>
          ))}
        </select>
      </div>
    </div>
  );

  return (
    <PreviewFrame>
      <div className="page search-page">
        <header className="search-head">
          <h1 className="search-head__title">搜尋課程</h1>
          <SearchForm key={q} initial={q} onSearch={onSearch} />
        </header>

        <div className="search-body">
          <aside className="search-body__filters only-desktop" aria-label="篩選與排序">
            <h2 className="eyebrow">篩選與排序</h2>
            {filters}
          </aside>
          <details className="search-body__filters-mobile only-mobile">
            <summary>
              <span>
                篩選與排序
                {filtersActive && <span className="caption">（已套用條件）</span>}
              </span>
              <span className="filters-toggle__state filters-toggle__state--closed" aria-hidden="true">
                展開 ▾
              </span>
              <span className="filters-toggle__state filters-toggle__state--open" aria-hidden="true">
                收合 ▴
              </span>
            </summary>
            {filters}
          </details>

          <section className="search-body__results" aria-labelledby="results-title">
            <h2 id="results-title" className="section-title" aria-live="polite">
              {pending ? "搜尋結果" : q ? <span className="user-text">「{q}」的結果</span> : "全部課程"}
              {!pending && <span className="section-title__count">{formatInt(hits.length)} 門課</span>}
            </h2>
            {pending ? (
              <QueryPending queryId="U01" />
            ) : hits.length === 0 ? (
              <div className="empty empty--search">
                <p>{q ? `找不到符合「${q}」的課程。` : "沒有符合篩選條件的課程。"}</p>
                <p className="mute">
                  可以試試較短的關鍵字、只輸入課號，或用改名前的舊課名搜尋；
                  {filtersActive ? "目前還有系所或分數門檻的條件，清除後結果可能會變多。" : "也可以先瀏覽全部課程。"}
                </p>
                <p className="empty__actions">
                  {filtersActive ? (
                    <button type="button" className="button-text" onClick={() => update({ dept: "", min_avg: "" })}>
                      清除篩選條件
                    </button>
                  ) : (
                    <Link className="button-text" to="/preview/search?q=">
                      瀏覽全部課程
                    </Link>
                  )}
                </p>
              </div>
            ) : (
              <ol className="results">
                {hits.map((h) => (
                  <ResultRow key={h.course_code} hit={h} />
                ))}
              </ol>
            )}
          </section>
        </div>
      </div>
    </PreviewFrame>
  );
}
