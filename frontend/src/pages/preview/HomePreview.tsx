// 首頁（P-01）預覽：依藍圖 3.0.15「首頁」延伸帳冊風格。資料只用 API-07（M01）與靜態文字。
// 網址參數 case=pending 示範系所目錄等待查詢 M01。
import { useId, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import type { DepartmentItem } from "../../api/types";
import { QueryPending } from "../../components/ledger";
import { formatInt } from "../../lib/format";
import { departmentsMock } from "../../preview/mockData";
import { PreviewFrame } from "./PreviewFrame";

/** 訪客點選需要登入的入口時，導向登入頁並帶上原本要去的頁面（pages.md 第 3 節） */
function loginThen(path: string): string {
  return `/login?${new URLSearchParams({ next: path })}`;
}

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
    navigate(`/preview/search?${new URLSearchParams({ q: q.trim() })}`);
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
  return (
    <div className="dept-directory">
      {groupByCollege(departments).map(([college, list]) => (
        <section key={college} className="dept-group" aria-labelledby={`college-${college}`}>
          <h3 id={`college-${college}`} className="dept-group__title">
            {college}
          </h3>
          <ul>
            {list.map((d) => (
              <li key={d.dept_code}>
                <Link className="dept-link" to={`/preview/search?${new URLSearchParams({ q: "", dept: d.dept_code })}`}>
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

const SCORE_GUIDE: { name: string; text: string }[] = [
  { name: "品質", text: "整體值不值得修：教學、內容與安排的綜合感受。" },
  { name: "涼度", text: "負擔輕重。分數越高負擔越輕，5 分是最涼的課。" },
  { name: "甜度", text: "給分寬鬆程度。分數越高給分越甜。" },
  { name: "扎實度", text: "內容的份量與收穫。分數越高學到越多。" },
  { name: "平均", text: "四項分數的平均，由系統計算；課程頁的平均分數印章就是這個值。" },
];

const SOURCE_GUIDE: { name: string; text: string }[] = [
  { name: "站內評價", text: "註冊使用者發表，可以選擇匿名。審核通過後才公開。" },
  {
    name: "站外文章",
    text: "從 PTT 與 Dcard 收錄，只存標題與連結，不存全文。原文刪除或失效時標示「原文連結失效」。",
  },
  {
    name: "AI 生成的分數",
    text: "站外文章的四項分數由 AI 從原文判讀，標示「此評價由 AI 生成」；業務經營者修改過的分數不再標示。",
  },
  {
    name: "成績分布",
    text: "來自站內投稿、校方公布或論壇整理。每個班次的第一份直接公開，之後的投稿要經過審核；同一班次有多份時分開顯示，不合併計算。",
  },
];

export function HomePreview() {
  const [params] = useSearchParams();
  const pending = params.get("case") === "pending";
  const deptCount = departmentsMock.filter((d) => d.status === "Active").length;

  return (
    <PreviewFrame>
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
              {!pending && <span className="section-title__count">{formatInt(deptCount)} 個系所</span>}
            </h2>
            {pending ? <QueryPending queryId="M01" /> : <DepartmentDirectory departments={departmentsMock} />}
          </section>

          <aside className="home-body__share" aria-labelledby="share-title">
            <h2 id="share-title" className="section-title">
              分享修課經驗
            </h2>
            <div className="share-entry">
              <p>修過的課，用四項分數加上幾句心得告訴學弟妹；可以匿名。</p>
              <Link className="button-primary" to={loginThen("/remarks/new")}>
                發表評價
              </Link>
            </div>
            <div className="share-entry">
              <p>拿到成績後，填上各等第的比例，幫大家看清楚給分。</p>
              <Link className="button-secondary" to={loginThen("/grades/new")}>
                投稿成績
              </Link>
            </div>
            <p className="caption">發表評價與投稿成績需要登入，尚未登入時會先到登入頁。</p>
          </aside>
        </div>

        <div className="home-guides">
          <section aria-labelledby="score-guide-title">
            <h2 id="score-guide-title" className="section-title">
              分數怎麼看
            </h2>
            <p className="caption home-guides__lead">每份評價的四項分數都是 1 到 5 分。</p>
            <dl className="guide-list">
              {SCORE_GUIDE.map((g) => (
                <div key={g.name}>
                  <dt>{g.name}</dt>
                  <dd>{g.text}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section aria-labelledby="source-guide-title">
            <h2 id="source-guide-title" className="section-title">
              資料從哪來
            </h2>
            <dl className="guide-list">
              {SOURCE_GUIDE.map((g) => (
                <div key={g.name}>
                  <dt>{g.name}</dt>
                  <dd>{g.text}</dd>
                </div>
              ))}
            </dl>
          </section>
        </div>
      </div>
    </PreviewFrame>
  );
}
