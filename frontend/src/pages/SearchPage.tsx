// P-02 搜尋結果：篩選條件（關鍵字、系所、教師、學期、標籤、分數門檻）、排序、結果列表（API-10、07、08）。
// 條件、排序與分頁都放在網址的查詢參數（UI-11）。舊課名命中時標示「原課名：…」。
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api } from "../api/endpoints";
import { keys } from "../api/keys";
import type { CourseSearchItem, CourseSort } from "../api/types";
import { Async, Skeleton } from "../components/Async";
import { Expand } from "../components/ClampText";
import { SelectField, TextField } from "../components/forms";
import { Flag, ScoreBoard } from "../components/ledger";
import { Pager, useUrlParams } from "../components/Pager";
import { formatInt, formatTerm, TERM_LABEL } from "../lib/format";
import { recentTerms } from "../lib/term";
import { useDebounced } from "../lib/useDebounced";
import { useDocumentTitle } from "../lib/useDocumentTitle";

const LIMIT = 20;

const SORTS: Record<CourseSort, string> = {
  avg_score: "平均分數",
  quality: "品質",
  coolness: "涼度（越高越輕鬆）",
  sweetness: "甜度",
  substance: "扎實度",
  remark_count: "評價數",
  course_code: "課號",
};

const MIN_OPTIONS = ["", "3", "3.5", "4", "4.5"];
const SCORE_FILTERS = [
  ["min_avg", "平均分數至少"],
  ["min_quality", "品質至少"],
  ["min_coolness", "涼度至少"],
  ["min_sweetness", "甜度至少"],
  ["min_substance", "扎實度至少"],
] as const;

function ResultRow({ hit, searchEventId }: { hit: CourseSearchItem; searchEventId: string | null }) {
  const qs = new URLSearchParams({ from: "search", ...(searchEventId ? { sid: searchEventId } : {}) });
  const count = hit.internal_count + hit.external_count;
  return (
    <li className="result">
      <div className="result__main">
        <h3 className="result__name">
          <Link className="result__link" to={`/courses/${encodeURIComponent(hit.course_code)}?${qs}`}>
            {hit.course_name}
          </Link>
        </h3>
        {(hit.matched_old_name || !hit.is_recently_offered) && (
          <p className="result__flags">
            {hit.matched_old_name && <Flag>原課名：{hit.matched_old_name}</Flag>}
            {!hit.is_recently_offered && <Flag>近期未開課</Flag>}
          </p>
        )}
        <p className="result__meta caption num">
          <span className="mono">{hit.course_code}</span>・{hit.dept_name}・{formatInt(hit.credits)} 學分
          {hit.last_offered && <>・最近開課 {formatTerm(hit.last_offered)}</>}
          {count > 0 && (
            <>
              ・站內 {formatInt(hit.internal_count)}、站外 {formatInt(hit.external_count)}
            </>
          )}
        </p>
        {hit.top_tags.length > 0 && <p className="result__tags caption">{hit.top_tags.map((t) => `＃${t}`).join(" ")}</p>}
      </div>
      <div className="result__scores">
        <ScoreBoard avg={hit.avg} size="row" />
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
        <input id={id} type="search" name="q" value={draft} onChange={(e) => setDraft(e.target.value)} enterKeyHint="search" autoComplete="off" />
      </div>
      <button type="submit" className="button-primary">
        搜尋課程
      </button>
    </form>
  );
}

/** 教師篩選：輸入姓名 → 從 API-08 的結果選一位；選定的教師 id 與姓名放在網址 */
function InstructorFilter({ id, name, onChange }: { id: string; name: string; onChange: (id: string, name: string) => void }) {
  const [draft, setDraft] = useState("");
  const q = useDebounced(draft.trim(), 300);
  const found = useQuery({
    queryKey: keys.instructors.search({ q, limit: 8 }),
    queryFn: () => api.instructors({ q, limit: 8 }),
    enabled: q.length > 0 && !id,
  });
  if (id) {
    return (
      <div className="field">
        <span className="field__label">教師</span>
        <p className="selected-chip">
          <span>{name || `教師 ${id}`}</span>
          <button type="button" className="button-text" onClick={() => onChange("", "")}>
            清除教師
          </button>
        </p>
      </div>
    );
  }
  return (
    <div className="instructor-filter">
      <TextField label="教師" value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" hint="輸入姓名後從下方選一位" />
      {q && (
        <Async query={found} skeleton={<Skeleton lines={2} />}>
          {(data) =>
            data.items.length === 0 ? (
              <p className="caption">找不到這位教師。</p>
            ) : (
              <ul className="instructor-filter__list">
                {data.items.map((i) => (
                  <li key={i.instructor_id}>
                    <button type="button" className="button-text" onClick={() => onChange(String(i.instructor_id), i.instructor_name)}>
                      {i.instructor_name}
                      {i.dept_name && <span className="caption">（{i.dept_name}）</span>}
                    </button>
                  </li>
                ))}
              </ul>
            )
          }
        </Async>
      )}
    </div>
  );
}

function TagsFilter({ tags, onChange }: { tags: string[]; onChange: (tags: string[]) => void }) {
  const [draft, setDraft] = useState("");
  const add = (e: FormEvent) => {
    e.preventDefault();
    const t = draft.trim();
    if (t && !tags.includes(t)) onChange([...tags, t]);
    setDraft("");
  };
  return (
    <form className="tags-filter" onSubmit={add}>
      <TextField label="標籤（需全部符合）" value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" />
      <button type="submit" className="button-secondary">
        加入標籤
      </button>
      {tags.length > 0 && (
        <ul className="tag-chips" aria-label="已選的標籤">
          {tags.map((t) => (
            <li key={t}>
              <button type="button" className="chip-button" onClick={() => onChange(tags.filter((x) => x !== t))}>
                ＃{t}
                <span className="visually-hidden">，移除這個標籤</span>
                <span aria-hidden="true"> ×</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </form>
  );
}

export function SearchPage() {
  const [params, update, setParams] = useUrlParams();
  const q = params.get("q") ?? "";
  const dept = params.get("dept") ?? "";
  const instructor = params.get("instructor") ?? "";
  const instructorName = params.get("instructor_name") ?? "";
  const term = params.get("term") ?? "";
  const tags = params.getAll("tags");
  const sortParam = params.get("sort") ?? "avg_score";
  const sort: CourseSort = sortParam in SORTS ? (sortParam as CourseSort) : "avg_score";
  const order = params.get("order") === "asc" ? "asc" : "desc";
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const mins = Object.fromEntries(SCORE_FILTERS.map(([k]) => [k, params.get(k) ?? ""]));
  useDocumentTitle(q ? `「${q}」的搜尋結果` : "搜尋課程");

  const [year, termNo] = term.split("-").map(Number);
  const filters = {
    q: q || undefined,
    dept_code: dept || undefined,
    instructor_id: instructor || undefined,
    academic_year: year || undefined,
    term: termNo || undefined,
    tags,
    ...Object.fromEntries(Object.entries(mins).filter(([, v]) => v !== "")),
    sort,
    order,
    limit: LIMIT,
    offset,
  };
  const results = useQuery({
    queryKey: keys.courses.search(filters),
    queryFn: () => api.searchCourses(filters),
    placeholderData: keepPreviousData,
  });
  const departments = useQuery({ queryKey: keys.departments.list({}), queryFn: () => api.departments() });

  const filtersActive = Boolean(dept || instructor || term || tags.length > 0 || Object.values(mins).some(Boolean));
  const clearFilters = () =>
    update({ dept: null, instructor: null, instructor_name: null, term: null, tags: null, ...Object.fromEntries(SCORE_FILTERS.map(([k]) => [k, null])) });
  const setTags = (next: string[]) =>
    setParams(() => {
      const p = new URLSearchParams(window.location.search);
      p.delete("tags");
      p.delete("offset");
      next.forEach((t) => p.append("tags", t));
      return p;
    });

  const filterPanel = (
    <div className="filters">
      <SelectField label="系所" value={dept} onChange={(e) => update({ dept: e.target.value })}>
        <option value="">全部系所</option>
        {departments.data?.items
          .filter((d) => d.status === "Active")
          .map((d) => (
            <option key={d.dept_code} value={d.dept_code}>
              {d.dept_name}
            </option>
          ))}
      </SelectField>
      <InstructorFilter id={instructor} name={instructorName} onChange={(id, name) => update({ instructor: id, instructor_name: name })} />
      <SelectField label="開課學期" value={term} onChange={(e) => update({ term: e.target.value })}>
        <option value="">不限</option>
        {recentTerms(8).map((t) => (
          <option key={formatTerm(t)} value={`${t.academic_year}-${t.term}`}>
            {t.academic_year} 學年度{TERM_LABEL[t.term]}
          </option>
        ))}
      </SelectField>
      <TagsFilter tags={tags} onChange={setTags} />
      {SCORE_FILTERS.map(([key, label]) => (
        <SelectField key={key} label={label} value={mins[key]} onChange={(e) => update({ [key]: e.target.value })}>
          {MIN_OPTIONS.map((v) => (
            <option key={v} value={v}>
              {v === "" ? "不限" : `${v} 分`}
            </option>
          ))}
        </SelectField>
      ))}
      <SelectField label="排序依據" value={sort} onChange={(e) => update({ sort: e.target.value })}>
        {(Object.keys(SORTS) as CourseSort[]).map((k) => (
          <option key={k} value={k}>
            {SORTS[k]}
          </option>
        ))}
      </SelectField>
      <SelectField label="順序" value={order} onChange={(e) => update({ order: e.target.value === "desc" ? null : e.target.value })}>
        <option value="desc">{sort === "course_code" ? "Z 到 A" : "高到低"}</option>
        <option value="asc">{sort === "course_code" ? "A 到 Z" : "低到高"}</option>
      </SelectField>
      {filtersActive && (
        <button type="button" className="button-text" onClick={clearFilters}>
          清除篩選條件
        </button>
      )}
    </div>
  );

  return (
    <div className="page search-page">
      <header className="search-head">
        <h1 className="search-head__title">搜尋課程</h1>
        <SearchForm key={q} initial={q} onSearch={(keyword) => update({ q: keyword })} />
      </header>

      <div className="search-body">
        <aside className="search-body__filters only-desktop" aria-label="篩選與排序">
          <h2 className="eyebrow">篩選與排序</h2>
          {filterPanel}
        </aside>
        {/* 手機版：篩選與排序面板以 grid-template-rows 展開與收合（3.0.18 UX-3） */}
        <div className="search-body__filters-mobile only-mobile">
          <button type="button" className="filters-toggle" aria-expanded={filtersOpen} aria-controls="filters-mobile" onClick={() => setFiltersOpen((v) => !v)}>
            <span>
              篩選與排序
              {filtersActive && <span className="caption">（已套用條件）</span>}
            </span>
            <span className="filters-toggle__state" aria-hidden="true">
              {filtersOpen ? "收合 ▴" : "展開 ▾"}
            </span>
          </button>
          <Expand id="filters-mobile" open={filtersOpen}>
            <div className="search-body__filters-panel">{filterPanel}</div>
          </Expand>
        </div>

        <section className="search-body__results" aria-labelledby="results-title">
          <h2 id="results-title" className="section-title" aria-live="polite">
            {q ? <span className="user-text">「{q}」的結果</span> : "全部課程"}
            {results.data && (
              <span className="section-title__count">
                {results.data.has_more || offset > 0 ? `第 ${formatInt(offset + 1)}～${formatInt(offset + results.data.items.length)} 門` : `${formatInt(results.data.items.length)} 門課`}
              </span>
            )}
          </h2>
          <Async query={results} skeleton={<Skeleton lines={10} />}>
            {(data) =>
              data.items.length === 0 ? (
                <div className="empty empty--search">
                  <p>{q ? `找不到符合「${q}」的課程。` : "沒有符合篩選條件的課程。"}</p>
                  <p className="mute">
                    可以試試較短的關鍵字、只輸入課號，或用改名前的舊課名搜尋；
                    {filtersActive ? "目前還有篩選條件，清除後結果可能會變多。" : "也可以先瀏覽全部課程。"}
                  </p>
                  <p className="empty__actions">
                    {filtersActive ? (
                      <button type="button" className="button-text" onClick={clearFilters}>
                        清除篩選條件
                      </button>
                    ) : (
                      <Link className="button-text" to="/search">
                        瀏覽全部課程
                      </Link>
                    )}
                  </p>
                </div>
              ) : (
                <>
                  <ol className="results">
                    {data.items.map((h) => (
                      <ResultRow key={h.course_code} hit={h} searchEventId={data.search_event_id} />
                    ))}
                  </ol>
                  <Pager offset={offset} limit={LIMIT} hasMore={data.has_more} />
                </>
              )
            }
          </Async>
        </section>
      </div>
    </div>
  );
}
