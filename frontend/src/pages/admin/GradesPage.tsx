// P-14 後臺：成績審核。待審成績與目前公開成績並排比對、差距提示（API-43）；核准、退回（API-44、45）；
// 自己投稿的成績停用並說明（R-13）；已公開成績可下架。
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api } from "../../api/endpoints";
import { keys } from "../../api/keys";
import { GRADE_STATUS } from "../../api/labels";
import type { AdminGradeItem, GradePct } from "../../api/types";
import { Async, Skeleton } from "../../components/Async";
import { ActionButton } from "../../components/ActionButton";
import { ConfirmAction } from "../../components/ConfirmAction";
import { GRADE_COLUMNS } from "../../components/GradeTable";
import { Flag } from "../../components/ledger";
import { Pager, useOffset, useUrlParams } from "../../components/Pager";
import { formatDateTime, formatDecimal, formatInt, formatOffering } from "../../lib/format";
import { useDocumentTitle } from "../../lib/useDocumentTitle";
import { useListChanges } from "../../lib/useListChanges";
import { CourseFilter } from "./RemarksPage";
import { useAdminAction } from "./common";

const LIMIT = 20;
/** 差距超過這個百分點時提示（只是提示，不擋審核） */
const DIFF_HINT = 10;

function PctCells({ pct }: { pct: GradePct }) {
  return (
    <>
      {GRADE_COLUMNS.map((c) => (
        <td key={c.key} className={pct[c.key] === null ? "is-missing" : undefined}>
          {pct[c.key] === null ? (
            <>
              <span aria-hidden="true">—</span>
              <span className="visually-hidden">沒有提供</span>
            </>
          ) : (
            formatDecimal(pct[c.key]!)
          )}
        </td>
      ))}
    </>
  );
}

function CompareTable({ g }: { g: AdminGradeItem }) {
  return (
    <div className="table-scroll" role="region" aria-label="成績比對">
      <table className="data-table num">
        <thead>
          <tr>
            <th scope="col">資料</th>
            <th scope="col">人數</th>
            {GRADE_COLUMNS.map((c) => (
              <th key={c.key} scope="col">
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">{g.status === "Pending" ? "這份投稿" : "這份成績"}</th>
            <td>{g.class_size === null ? "—" : formatInt(g.class_size)}</td>
            <PctCells pct={g.pct} />
          </tr>
          {g.current && g.current.report_id !== g.report_id && (
            <tr>
              <th scope="row">目前公開</th>
              <td>{g.current.class_size === null ? "—" : formatInt(g.current.class_size)}</td>
              <PctCells pct={g.current.pct} />
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

function GradeItem({ g, fresh }: { g: AdminGradeItem; fresh: boolean }) {
  const act = useAdminAction([keys.admin.gradesAll], "grade");
  return (
    <li className={fresh ? "queue-item fresh" : "queue-item"}>
      <div className="queue-item__head">
        <p>
          <Link to={`/courses/${encodeURIComponent(g.offering.course_code)}`}>
            <span className="mono">{g.offering.course_code}</span> {g.offering.course_name}
          </Link>
          <span className="caption">・{formatOffering(g.offering)}</span>
        </p>
        <p className="queue-item__flags">
          <Flag>{GRADE_STATUS[g.status]}</Flag>
          {g.is_own && <Flag>我投稿的</Flag>}
        </p>
      </div>
      <p className="caption">
        投稿者 <span className="user-text">{g.submitter_display}</span>・{formatDateTime(g.submitted_at)} 送出・這個班次已公開 {formatInt(g.published_count)} 份
      </p>
      <CompareTable g={g} />
      {g.status === "Pending" &&
        (g.current === null ? (
          <p className="caption">這個班次目前沒有公開的成績，可以直接比對來源。</p>
        ) : (
          g.max_abs_diff !== null && (
            <p className={g.max_abs_diff > DIFF_HINT ? "diff-hint diff-hint--large" : "diff-hint caption"}>
              與目前公開的成績最大差距 {formatDecimal(g.max_abs_diff)} 個百分點
              {g.max_abs_diff > DIFF_HINT && "，差距較大，請確認來源"}
            </p>
          )
        ))}
      <div className="row-actions">
        {g.status === "Pending" ? (
          <>
            <ActionButton primary pendingLabel="核准中…" disabled={g.is_own} onClick={() => act(() => api.approveGrade(g.report_id), "已核准，成績已公開", { inline: true, handles: g.report_id })}>
              核准
            </ActionButton>
            <ConfirmAction
              label="退回"
              title="退回這份成績？"
              reason="optional"
              disabled={g.is_own}
              onConfirm={(reason) => act(() => api.rejectGrade(g.report_id, "Pending", reason || undefined), "已退回成績", { handles: g.report_id })}
            />
            {g.is_own && <p className="caption">不能審核自己投稿的成績，請由其他業務經營者審核。</p>}
          </>
        ) : (
          g.status === "Published" && (
            <ConfirmAction
              label="下架成績"
              title="下架這份已公開的成績？"
              description="下架後狀態改為退回，課程頁不再顯示這份成績。"
              reason="optional"
              danger
              onConfirm={(reason) => act(() => api.rejectGrade(g.report_id, "Published", reason || undefined), "已下架成績", { handles: g.report_id })}
            />
          )
        )}
      </div>
    </li>
  );
}

export function AdminGradesPage() {
  useDocumentTitle("成績審核");
  const [params, update] = useUrlParams();
  const offset = useOffset();
  const st = params.get("status") === "Published" ? "Published" : "Pending";
  const course = params.get("course") ?? "";
  const f = { status: st, course_code: course || undefined, limit: LIMIT, offset } as const;
  const list = useQuery({ queryKey: keys.admin.grades(f), queryFn: () => api.adminGrades(f), placeholderData: keepPreviousData });
  const shown = list.data && !list.isPlaceholderData ? list.data : null;
  const label = st === "Pending" ? "待審" : "已公開";
  const fresh = useListChanges(
    "grade",
    JSON.stringify(f),
    shown && { ids: shown.items.map((g) => g.report_id), hasMore: shown.has_more },
    {
      added: (ids) =>
        `「${label}」列表新增 ${ids.length} 份成績：${ids
          .map((id) => shown?.items.find((g) => g.report_id === id))
          .map((g) => (g ? `${g.offering.course_code} ${formatOffering(g.offering)}` : ""))
          .join("；")}`,
      removed: (n) => `${n} 份成績已不在「${label}」列表，可能已由其他業務經營者處理`,
    },
  );
  return (
    <>
      <h1 className="page-title">成績審核</h1>
      <nav className="tabs tabs--sub" aria-label="成績狀態">
        <Link to="/admin/grades" aria-current={st === "Pending" ? "page" : undefined}>
          待審
        </Link>
        <Link to="/admin/grades?status=Published" aria-current={st === "Published" ? "page" : undefined}>
          已公開
        </Link>
      </nav>
      <div className="filter-row">
        <CourseFilter key={course} value={course} onChange={(v) => update({ course: v })} />
      </div>
      <Async query={list} skeleton={<Skeleton lines={8} />}>
        {(data) =>
          data.items.length === 0 ? (
            <p className="empty mute">{st === "Pending" ? "目前沒有待審的成績。" : "沒有已公開的成績。"}</p>
          ) : (
            <>
              <ol className="queue">
                {data.items.map((g) => (
                  <GradeItem key={g.report_id} g={g} fresh={fresh.has(g.report_id)} />
                ))}
              </ol>
              <Pager offset={offset} limit={LIMIT} hasMore={data.has_more} />
            </>
          )
        }
      </Async>
    </>
  );
}
