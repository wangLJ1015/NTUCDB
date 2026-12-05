// P-01 首頁：網站名稱、說明、搜尋框與系所目錄、發表評價與投稿成績的入口（藍圖 3.0.15、3.0.16）。
// 資料只用 API-07（M01）。
import { useQuery } from "@tanstack/react-query";
import { useId, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "../api/endpoints";
import { keys } from "../api/keys";
import type { DepartmentItem } from "../api/types";
import { loginPath, useViewer } from "../app/auth";
import { Async, Skeleton } from "../components/Async";
import { formatInt } from "../lib/format";
import { useDocumentTitle } from "../lib/useDocumentTitle";

function groupByCollege(items: DepartmentItem[]): [string, DepartmentItem[]][] {
  const groups = new Map<string, DepartmentItem[]>();
  for (const d of items) {
    if (d.status !== "Active") continue;
    groups.set(d.college_name, [...(groups.get(d.college_name) ?? []), d]);
  }
  return [...groups.entries()];
}

function HomeSearch() {
  const id = useId();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    navigate(`/search?${new URLSearchParams({ q: q.trim() })}`);
  };
  return (
    <form className="home-search" role="search" onSubmit={onSubmit}>
      <div className="field home-search__field">
        <label htmlFor={id}>課名、課號或舊課名</label>
        <input id={id} type="search" name="q" value={q} onChange={(e) => setQ(e.target.value)} enterKeyHint="search" autoComplete="off" />
      </div>
      <button type="submit" className="button-primary">
        搜尋課程
      </button>
    </form>
  );
}

function DepartmentDirectory({ departments }: { departments: DepartmentItem[] }) {
  const groups = groupByCollege(departments);
  if (groups.length === 0) return <p className="mute">目前還沒有系所資料。</p>;
  return (
    <div className="dept-directory">
      {groups.map(([college, list]) => (
        <section key={college} className="dept-group" aria-label={college}>
          <h3 className="dept-group__title">{college}</h3>
          <ul>
            {list.map((d) => (
              <li key={d.dept_code}>
                <Link className="dept-link" to={`/search?${new URLSearchParams({ dept: d.dept_code })}`}>
                  <span className="dept-link__name">{d.dept_name}</span>
                  <span className="leader__dots" aria-hidden="true" />
                  <span className="dept-link__count num mute">{formatInt(d.course_count)} 門</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

export function HomePage() {
  useDocumentTitle(null);
  const viewer = useViewer();
  const departments = useQuery({ queryKey: keys.departments.list({}), queryFn: () => api.departments() });
  const entry = (path: string) => (viewer.user ? path : loginPath(path));
  const deptCount = departments.data?.items.filter((d) => d.status === "Active").length;

  return (
    <div className="page home">
      <header className="home-hero">
        <h1 className="home-hero__title">NTUCDB 課程評價</h1>
        <p className="home-hero__lead">PTT、Dcard 與修課同學的評價，加上歷年成績分布，一門課一次看完。</p>
        <HomeSearch />
      </header>

      <div className="home-body">
        <section className="home-body__depts" aria-labelledby="dept-title">
          <h2 id="dept-title" className="section-title">
            系所目錄
            {deptCount !== undefined && <span className="section-title__count">{formatInt(deptCount)} 個系所</span>}
          </h2>
          <Async query={departments} skeleton={<Skeleton lines={8} />}>
            {(data) => <DepartmentDirectory departments={data.items} />}
          </Async>
        </section>

        <aside className="home-body__share" aria-labelledby="share-title">
          <h2 id="share-title" className="section-title">
            分享修課經驗
          </h2>
          <div className="share-entry">
            <p>修過的課，用四項分數加上幾句心得告訴學弟妹；可以匿名。</p>
            <Link className="button-primary" to={entry("/remarks/new")}>
              發表評價
            </Link>
          </div>
          <div className="share-entry">
            <p>拿到成績後，填上各等第的比例，幫大家看清楚給分。</p>
            <Link className="button-secondary" to={entry("/grades/new")}>
              投稿成績
            </Link>
          </div>
          {!viewer.user && <p className="caption">發表評價與投稿成績需要登入，尚未登入時會先到登入頁。</p>}
        </aside>
      </div>
    </div>
  );
}
