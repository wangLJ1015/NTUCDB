// P-12 後臺：評價管理。依狀態切換的佇列（API-29）；核准、退回、隱藏、恢復、刪除、移動（API-30～35）；
// 站外評價可改分數與標籤（API-36、37）；自己的評價停用核准與退回並說明（BR-22）。
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/endpoints";
import { keys } from "../../api/keys";
import { ACTIONS, REMARK_STATUS, SCORE_SOURCE } from "../../api/labels";
import type { AdminRemarkItem, OfferingLookupItem, RemarkKind, RemarkStatus, ScoreKey } from "../../api/types";
import { Async, Skeleton } from "../../components/Async";
import { ActionButton } from "../../components/ActionButton";
import { ConfirmAction } from "../../components/ConfirmAction";
import { FormDialog } from "../../components/FormDialog";
import { ScoreInput, SCORE_FIELDS, SelectField, TextArea, TextField } from "../../components/forms";
import { Flag } from "../../components/ledger";
import { OfferingPicker } from "../../components/OfferingPicker";
import { Pager, useOffset, useUrlParams } from "../../components/Pager";
import { scoreLine } from "../../components/remarks";
import { formatDateTime, formatOffering, formatScore } from "../../lib/format";
import { useDocumentTitle } from "../../lib/useDocumentTitle";
import { useListChanges } from "../../lib/useListChanges";
import { parseTags, useAdminAction } from "./common";

const LIMIT = 20;
const STATUSES: RemarkStatus[] = ["Pending", "Published", "Hidden", "Rejected", "Deleted"];

function MoveDialog({ r, act }: { r: AdminRemarkItem; act: ReturnType<typeof useAdminAction> }) {
  const [target, setTarget] = useState<OfferingLookupItem | null>(null);
  const [reason, setReason] = useState("");
  return (
    <FormDialog
      label="移動"
      title="移動到另一個班次"
      submitLabel="移動評價"
      onOpen={() => {
        setTarget(null);
        setReason("");
      }}
      validate={() => (!target ? "請選擇目標班次" : !reason.trim() ? "請填寫原因" : null)}
      onSubmit={() => act(() => api.move(r.remark_id, { target_offering_id: target!.offering_id, reason: reason.trim() }), "已移動評價")}
    >
      {(errors) => (
        <>
          <p className="caption">目前：{formatOffering(r.offering)}</p>
          <OfferingPicker value={target} onChange={setTarget} legend="目標班次" error={errors.target_offering_id} />
          <TextArea label="原因（必填）" rows={2} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} error={errors.reason} />
        </>
      )}
    </FormDialog>
  );
}

function ScoresDialog({ r, act }: { r: AdminRemarkItem; act: ReturnType<typeof useAdminAction> }) {
  const initial = { quality: r.scores.quality, coolness: r.scores.coolness, sweetness: r.scores.sweetness, substance: r.scores.substance };
  const [scores, setScores] = useState<Record<ScoreKey, number>>(initial);
  const [reason, setReason] = useState("");
  return (
    <FormDialog
      label="修改分數"
      title="修改站外評價的分數"
      submitLabel="儲存分數"
      onOpen={() => {
        setScores(initial);
        setReason("");
      }}
      onSubmit={() => act(() => api.editScores(r.remark_id, { ...scores, reason: reason.trim() || undefined }), "已修改分數")}
    >
      {() => (
        <>
          <p className="caption">修改後分數來源改為「業務經營者給定」，不再標示 AI 生成（BR-18）。</p>
          <div className="score-inputs">
            {SCORE_FIELDS.map((f) => (
              <ScoreInput key={f.key} label={f.label} hint={f.hint} value={scores[f.key]} onChange={(v) => setScores({ ...scores, [f.key]: v })} />
            ))}
          </div>
          <TextArea label="原因（選填）" rows={2} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
        </>
      )}
    </FormDialog>
  );
}

function TagsDialog({ r, act }: { r: AdminRemarkItem; act: ReturnType<typeof useAdminAction> }) {
  const [text, setText] = useState(r.tags.join("、"));
  const [reason, setReason] = useState("");
  return (
    <FormDialog
      label="修改標籤"
      title="修改站外評價的標籤"
      submitLabel="儲存標籤"
      onOpen={() => {
        setText(r.tags.join("、"));
        setReason("");
      }}
      validate={() => {
        const tags = parseTags(text);
        if (tags.length > 10) return "最多 10 個標籤";
        if (tags.some((t) => t.length > 30)) return "每個標籤最多 30 個字";
        return null;
      }}
      onSubmit={() => act(() => api.editTags(r.remark_id, { tags: parseTags(text), reason: reason.trim() || undefined }), "已修改標籤")}
    >
      {(errors) => (
        <>
          <TextField label="標籤" value={text} onChange={(e) => setText(e.target.value)} hint="以頓號或逗號分隔，最多 10 個，每個最多 30 字" error={errors.tags} />
          <TextArea label="原因（選填）" rows={2} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
        </>
      )}
    </FormDialog>
  );
}

function QueueItem({ r, fresh }: { r: AdminRemarkItem; fresh: boolean }) {
  const act = useAdminAction([keys.admin.remarksAll, keys.admin.logsAll], "remark");
  return (
    <li className={fresh ? "queue-item fresh" : "queue-item"}>
      <div className="queue-item__head">
        <p>
          <Link to={`/courses/${encodeURIComponent(r.course_code)}`}>
            <span className="mono">{r.course_code}</span> {r.course_name}
          </Link>
          <span className="caption">・{formatOffering(r.offering)}</span>
        </p>
        <p className="queue-item__flags">
          <Flag>{REMARK_STATUS[r.status]}</Flag>
          <Flag>{r.kind === "internal" ? "站內" : "站外"}</Flag>
          {r.is_ai_generated && <Flag>此評價由 AI 生成</Flag>}
          {r.is_own && <Flag>我發表的</Flag>}
          {r.article?.link_status === "Broken" && <Flag>原文連結失效</Flag>}
        </p>
      </div>
      {r.kind === "internal" ? (
        <p className="queue-item__content serif">{r.content}</p>
      ) : (
        r.article && (
          <p className="queue-item__content">
            <span className="mono caption">{r.article.platform}</span>{" "}
            <a href={r.article.url} target="_blank" rel="noopener noreferrer">
              {r.article.title}
              <span aria-hidden="true"> ↗</span>
              <span className="visually-hidden">（另開新分頁）</span>
            </a>
          </p>
        )
      )}
      <p className="caption num">
        {r.author_display && <>作者 {r.author_display}・</>}
        {scoreLine(r.scores)}・平均 {formatScore(r.scores.avg_score)}・分數來源 {SCORE_SOURCE[r.score_source]}
        {r.tags.length > 0 && <>・{r.tags.map((t) => `＃${t}`).join(" ")}</>}
      </p>
      <p className="caption">
        {formatDateTime(r.created_at)} 建立
        {r.last_log && (
          <>
            ・最近一次：{ACTIONS[r.last_log.action] ?? r.last_log.action}（{formatDateTime(r.last_log.action_at)}）
            {r.last_log.reason && `，原因：${r.last_log.reason}`}
          </>
        )}
      </p>
      <div className="queue-item__actions">
        {r.status === "Pending" && (
          <div className="row-actions">
            <ActionButton
              primary
              pendingLabel="核准中…"
              disabled={r.is_own}
              onClick={() => act(() => api.approve(r.remark_id, { expected_updated_at: r.updated_at }), "已核准，評價已公開", { inline: true, handles: r.remark_id })}
            >
              核准
            </ActionButton>
            <ConfirmAction
              label="退回"
              title="退回這篇評價？"
              description="作者可以修改後重新送審。"
              reason="required"
              disabled={r.is_own}
              onConfirm={(reason) => act(() => api.reject(r.remark_id, { expected_updated_at: r.updated_at, reason }), "已退回評價", { handles: r.remark_id })}
            />
            {r.is_own && <p className="caption">不能審核自己的評價，請由其他業務經營者審核。</p>}
          </div>
        )}
        <div className="row-actions row-actions--secondary">
          {r.status === "Hidden" && (
            <ConfirmAction
              label="恢復"
              title="恢復這篇評價？"
              description="恢復後回到已公開。"
              reason="optional"
              onConfirm={(reason) => act(() => api.restore(r.remark_id, reason || undefined), "已恢復評價", { handles: r.remark_id })}
            />
          )}
          {r.kind === "external" && r.status !== "Deleted" && (
            <>
              <ScoresDialog r={r} act={act} />
              <TagsDialog r={r} act={act} />
            </>
          )}
          {r.status !== "Deleted" && <MoveDialog r={r} act={act} />}
          {r.status === "Published" && (
            <ConfirmAction
              label="隱藏"
              title="隱藏這篇評價？"
              description="隱藏後不再公開，之後可以恢復。"
              reason="required"
              danger
              onConfirm={(reason) => act(() => api.hide(r.remark_id, reason), "已隱藏評價", { handles: r.remark_id })}
            />
          )}
          {r.status !== "Deleted" && (
            <ConfirmAction
              label="刪除"
              title="刪除這篇評價？"
              description="刪除後不能恢復。"
              reason="required"
              danger
              onConfirm={(reason) => act(() => api.adminDelete(r.remark_id, reason), "已刪除評價", { handles: r.remark_id })}
            />
          )}
        </div>
      </div>
    </li>
  );
}

/** 播報用的摘要：站內取內文開頭，站外取文章標題 */
function excerpt(r: AdminRemarkItem | undefined): string {
  if (!r) return "";
  const text = r.kind === "internal" ? (r.content ?? "") : (r.article?.title ?? "");
  return `${r.course_code} ${text.length > 30 ? `${text.slice(0, 30)}…` : text}`;
}

export function AdminRemarksPage() {
  useDocumentTitle("評價管理");
  const [params, update] = useUrlParams();
  const offset = useOffset();
  const statusParam = params.get("status") as RemarkStatus | null;
  const st: RemarkStatus = statusParam && STATUSES.includes(statusParam) ? statusParam : "Pending";
  const kind = (params.get("kind") ?? "") as RemarkKind | "";
  const course = params.get("course") ?? "";
  const f = { status: st, kind: kind || undefined, course_code: course || undefined, limit: LIMIT, offset };
  const queue = useQuery({ queryKey: keys.admin.remarks(f), queryFn: () => api.adminRemarks(f), placeholderData: keepPreviousData });
  const shown = queue.data && !queue.isPlaceholderData ? queue.data : null;
  const fresh = useListChanges(
    "remark",
    JSON.stringify(f),
    shown && { ids: shown.items.map((r) => r.remark_id), hasMore: shown.has_more },
    {
      added: (ids) => `「${REMARK_STATUS[st]}」列表新增 ${ids.length} 份評價：${ids.map((id) => excerpt(shown?.items.find((r) => r.remark_id === id))).join("；")}`,
      removed: (n) => `${n} 份評價已不在「${REMARK_STATUS[st]}」列表，可能已由其他業務經營者處理`,
    },
  );

  return (
    <>
      <h1 className="page-title">評價管理</h1>
      <nav className="tabs tabs--sub" aria-label="評價狀態">
        {STATUSES.map((s) => (
          <Link key={s} to={`/admin/remarks?status=${s}`} aria-current={st === s ? "page" : undefined}>
            {REMARK_STATUS[s]}
          </Link>
        ))}
      </nav>
      <div className="filter-row">
        <SelectField label="種類" value={kind} onChange={(e) => update({ kind: e.target.value })}>
          <option value="">全部</option>
          <option value="internal">站內</option>
          <option value="external">站外</option>
        </SelectField>
        <CourseFilter key={course} value={course} onChange={(v) => update({ course: v })} />
      </div>
      <Async query={queue} skeleton={<Skeleton lines={10} />}>
        {(data) =>
          data.items.length === 0 ? (
            <p className="empty mute">{st === "Pending" ? "目前沒有待審的評價。" : `沒有「${REMARK_STATUS[st]}」的評價。`}</p>
          ) : (
            <>
              <ol className="queue">
                {data.items.map((r) => (
                  <QueueItem key={`${r.remark_id}-${r.updated_at}`} r={r} fresh={fresh.has(r.remark_id)} />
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

/** 課號篩選：按「套用」才更新網址 */
export function CourseFilter({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [draft, setDraft] = useState(value);
  return (
    <form
      className="inline-form"
      onSubmit={(e) => {
        e.preventDefault();
        onChange(draft.trim().toUpperCase());
      }}
    >
      <TextField label="課號" value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" />
      <button type="submit" className="button-secondary">
        套用課號
      </button>
    </form>
  );
}
