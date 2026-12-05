// P-16 後臺：課程整併。輸入舊課號與新課號 → 顯示兩門課的基本資料與影響範圍（API-11、47）→ 填原因後確認執行（API-48）。
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/endpoints";
import { keys } from "../../api/keys";
import type { CourseDetail, MergeCounts, MergeResult } from "../../api/types";
import { Async, Skeleton } from "../../components/Async";
import { ConfirmAction } from "../../components/ConfirmAction";
import { TextField } from "../../components/forms";
import { Flag } from "../../components/ledger";
import { useUrlParams } from "../../components/Pager";
import { formatInt, formatOffering, formatTerm } from "../../lib/format";
import { useDocumentTitle } from "../../lib/useDocumentTitle";
import { useAdminAction } from "./common";

const COUNT_LABELS: [keyof MergeCounts, string][] = [
  ["internal_count", "站內評價"],
  ["external_count", "站外評價"],
  ["published_remark_count", "已公開評價"],
  ["grade_report_count", "成績資料"],
  ["comment_count", "留言"],
  ["like_count", "讚"],
];

function CourseCard({ title, course }: { title: string; course: CourseDetail }) {
  return (
    <div className="merge-card">
      <p className="eyebrow">{title}</p>
      <p className="merge-card__name">
        <span className="mono">{course.course_code}</span> {course.course_name}
      </p>
      <p className="caption">
        {course.dept.dept_name}・識別碼 <span className="mono">{course.course_identifier}</span>・{formatInt(course.credits)} 學分
        {course.last_offered && <>・最近開課 {formatTerm(course.last_offered)}</>}
      </p>
      <p className="queue-item__flags">
        {course.status === "Deleted" && <Flag>已刪除</Flag>}
        {course.redirect_to && <Flag>已併入 {course.redirect_to}</Flag>}
      </p>
    </div>
  );
}

function useCourse(code: string) {
  return useQuery({ queryKey: keys.courses.detail(code), queryFn: () => api.course(code, { referrer: "other" }), enabled: code !== "" });
}

function PairForm({ from, into, onApply }: { from: string; into: string; onApply: (from: string, into: string) => void }) {
  const [draft, setDraft] = useState({ from, into });
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    onApply(draft.from.trim().toUpperCase(), draft.into.trim().toUpperCase());
  };
  return (
    <form className="filter-row" onSubmit={onSubmit}>
      <TextField label="舊課號（來源）" value={draft.from} onChange={(e) => setDraft({ ...draft, from: e.target.value })} autoComplete="off" />
      <TextField label="新課號（目標）" value={draft.into} onChange={(e) => setDraft({ ...draft, into: e.target.value })} autoComplete="off" />
      <button type="submit" className="button-secondary" disabled={!draft.from.trim() || !draft.into.trim()}>
        預覽影響範圍
      </button>
    </form>
  );
}

export function AdminMergePage() {
  useDocumentTitle("課程整併");
  const [params, update] = useUrlParams();
  const from = params.get("from") ?? "";
  const into = params.get("into") ?? "";
  const [result, setResult] = useState<MergeResult | null>(null);
  const client = useQueryClient();
  const act = useAdminAction([keys.courses.all, keys.admin.remarksAll, keys.admin.logsAll]);
  const fromCourse = useCourse(from);
  const intoCourse = useCourse(into);
  const preview = useQuery({
    queryKey: keys.admin.mergePreview(from, into),
    queryFn: () => api.mergePreview(from, into),
    enabled: from !== "" && into !== "",
  });

  return (
    <>
      <h1 className="page-title">課程整併</h1>
      <p className="mute">官方給了新課號、但實際上只改課名時，把舊課程的班次、評價與成績移到新課程；舊課程保留並記錄併入哪門課（BR-43）。</p>
      {/* 網址改變時（例如按上一頁）以 key 重新建立，輸入框跟著更新（UI-11） */}
      <PairForm
        key={`${from}|${into}`}
        from={from}
        into={into}
        onApply={(f, i) => {
          setResult(null);
          update({ from: f, into: i });
        }}
      />

      {result && (
        <div className="form-note" role="status">
          <p>
            已把 <span className="mono">{result.from}</span> 併入 <span className="mono">{result.into}</span>：移動 {formatInt(result.moved_offering_count)} 個班次，記錄{" "}
            {formatInt(result.logged_remark_count)} 筆評價的管理紀錄。
          </p>
          <Link className="button-text" to={`/courses/${encodeURIComponent(result.into)}`}>
            查看新課程
          </Link>
        </div>
      )}

      {from && into && !result && (
        <div className="merge-grid">
          <Async query={fromCourse} skeleton={<Skeleton lines={3} />}>
            {(c) => <CourseCard title="舊課程（來源）" course={c} />}
          </Async>
          <Async query={intoCourse} skeleton={<Skeleton lines={3} />}>
            {(c) => <CourseCard title="新課程（目標）" course={c} />}
          </Async>
        </div>
      )}

      {from && into && !result && (
        <section aria-labelledby="impact-title">
          <h2 id="impact-title" className="section-title">
            影響範圍
          </h2>
          <Async query={preview} skeleton={<Skeleton lines={6} />}>
            {(p) => (
              <>
                <div className="table-scroll" role="region" aria-label="影響範圍">
                  <table className="data-table num">
                    <thead>
                      <tr>
                        <th scope="col">班次</th>
                        {COUNT_LABELS.map(([k, label]) => (
                          <th key={k} scope="col">
                            {label}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {p.offerings.map((o) => (
                        <tr key={o.offering_id}>
                          <th scope="row">{formatOffering(o)}</th>
                          {COUNT_LABELS.map(([k]) => (
                            <td key={k}>{formatInt(o[k])}</td>
                          ))}
                        </tr>
                      ))}
                      <tr className="data-table__total">
                        <th scope="row">合計</th>
                        {COUNT_LABELS.map(([k]) => (
                          <td key={k}>{formatInt(p.totals[k])}</td>
                        ))}
                      </tr>
                    </tbody>
                  </table>
                </div>
                <p className="caption">每份受影響的評價各記一筆「移動」的管理紀錄。兩門課在同一學期都有開課時不能整併。</p>
                <div className="row-actions">
                  <ConfirmAction
                    label="執行整併"
                    title={`把 ${p.from} 併入 ${p.into}？`}
                    description="整併後無法復原。舊課程的班次、評價與成績會移到新課程，搜尋舊課名時導向新課程。"
                    reason="required"
                    danger
                    onConfirm={async (reason) => {
                      const res = await act(() => api.merge(p.from, { into: p.into, reason }), "已完成整併");
                      if (res) {
                        setResult(res);
                        void client.invalidateQueries({ queryKey: keys.courses.searchAll });
                      }
                    }}
                  />
                </div>
              </>
            )}
          </Async>
        </section>
      )}
    </>
  );
}
