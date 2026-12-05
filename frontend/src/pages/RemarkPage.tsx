// P-04 單篇評價：全文、分數、標籤、留言（API-15、19～25、38、63）。
// 作者看得到「修改」「撤回」；Admin 看得到被隱藏的留言（標示「已隱藏」）與「隱藏」「恢復」按鈕。
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api } from "../api/endpoints";
import { fieldErrors, isApiError } from "../api/errors";
import { keys } from "../api/keys";
import { REMARK_STATUS } from "../api/labels";
import type { CommentItem, RemarkDetail } from "../api/types";
import { useLoginPathHere, useViewer } from "../app/auth";
import { status } from "../app/status";
import { Async, Skeleton } from "../components/Async";
import { ConfirmAction } from "../components/ConfirmAction";
import { FormError, TextArea, useErrorFocus } from "../components/forms";
import { InteractionButtons } from "../components/Interactions";
import { Flag, ScoreBoard } from "../components/ledger";
import { Author } from "../components/remarks";
import { formatDateTime, formatOffering } from "../lib/format";
import { useDocumentTitle } from "../lib/useDocumentTitle";
import { markOwn, useFreshIds } from "../lib/useFreshIds";
import { NotFoundPage } from "./StatusPages";

function CommentForm({ remarkId }: { remarkId: number }) {
  const client = useQueryClient();
  const [content, setContent] = useState("");
  const { ref, reportIf422 } = useErrorFocus();
  const send = useMutation({
    mutationFn: () => api.comment(remarkId, content.trim()),
    onError: reportIf422,
    onSuccess: (created) => {
      // 自己的留言重新讀取後出現時不當作 SSE 新增
      markOwn(created.comment_id);
      setContent("");
      status.notify("已送出留言");
      void client.invalidateQueries({ queryKey: keys.remarks.detail(remarkId) });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!content.trim()) return;
    send.mutate();
  };
  return (
    <form ref={ref} className="comment-form" onSubmit={submit}>
      <TextArea
        label="留言"
        rows={3}
        maxLength={1000}
        value={content}
        onChange={(e) => setContent(e.target.value)}
        error={fieldErrors(send.error).content}
        hint="最多 1000 字"
      />
      <FormError error={send.error && !fieldErrors(send.error).content ? send.error : null} />
      <button type="submit" className="button-primary" disabled={send.isPending || !content.trim()}>
        {send.isPending ? "送出中…" : "送出留言"}
      </button>
    </form>
  );
}

/** editing 由上層管理：同時只修改一則留言，修改時不顯示新留言的表單，畫面上只有一個主要動作（UI-9） */
function CommentRow({
  c,
  remarkId,
  isAdmin,
  editing,
  setEditing,
  fresh,
}: {
  c: CommentItem;
  remarkId: number;
  isAdmin: boolean;
  editing: boolean;
  setEditing: (on: boolean) => void;
  /** SSE 同步新增（3.0.18 UX-4） */
  fresh: boolean;
}) {
  const client = useQueryClient();
  const [draft, setDraft] = useState(c.content);
  const { ref, reportIf422 } = useErrorFocus();
  const refresh = () => void client.invalidateQueries({ queryKey: keys.remarks.detail(remarkId) });
  const edit = useMutation({
    mutationFn: () => api.editComment(c.comment_id, draft.trim()),
    onError: reportIf422,
    onSuccess: () => {
      setEditing(false);
      status.notify("已修改留言");
      refresh();
    },
  });
  return (
    <li className={`comment${c.status === "Hidden" ? " comment--hidden" : ""}${fresh ? " fresh" : ""}`}>
      <p className="comment__meta caption">
        <span className={c.user_display === "已刪除的使用者" ? "mute" : "user-text"}>{c.user_display}</span>
        {c.is_mine && "（我）"}・{formatDateTime(c.created_at)}
        {c.updated_at !== c.created_at && "（已編輯）"}
        {c.status === "Hidden" && (
          <>
            {" "}
            <Flag>已隱藏</Flag>
          </>
        )}
      </p>
      {editing ? (
        <form
          ref={ref}
          className="comment-form"
          onSubmit={(e) => {
            e.preventDefault();
            edit.mutate();
          }}
        >
          <TextArea label="修改留言" rows={3} maxLength={1000} value={draft} onChange={(e) => setDraft(e.target.value)} error={fieldErrors(edit.error).content} />
          <FormError error={edit.error && !fieldErrors(edit.error).content ? edit.error : null} />
          <div className="row-actions">
            <button type="submit" className="button-primary" disabled={edit.isPending || !draft.trim()}>
              {edit.isPending ? "儲存中…" : "儲存留言"}
            </button>
            <button type="button" className="button-secondary" onClick={() => setEditing(false)}>
              取消
            </button>
          </div>
        </form>
      ) : (
        <p className="comment__body">{c.content}</p>
      )}
      {!editing && (c.is_mine || isAdmin) && (
        <div className="row-actions">
          {c.is_mine && c.status === "Visible" && (
            <button
              type="button"
              className="button-text"
              onClick={() => {
                setDraft(c.content);
                setEditing(true);
              }}
            >
              修改留言
            </button>
          )}
          {c.is_mine && (
            <ConfirmAction
              variant="text"
              label="刪除留言"
              title="刪除這則留言？"
              description="刪除後不能恢復。"
              danger
              onConfirm={async () => {
                await api.deleteComment(c.comment_id);
                status.notify("已刪除留言");
                refresh();
              }}
            />
          )}
          {isAdmin && c.status === "Visible" && (
            <ConfirmAction
              variant="text"
              label="隱藏留言"
              title="隱藏這則留言？"
              description="隱藏後只有業務經營者看得到，之後可以恢復；這個動作會記在管理紀錄。"
              reason="required"
              danger
              onConfirm={async (reason) => {
                await api.hideComment(c.comment_id, reason);
                status.notify("已隱藏留言");
                refresh();
              }}
            />
          )}
          {isAdmin && c.status === "Hidden" && (
            <ConfirmAction
              variant="text"
              label="恢復留言"
              title="恢復這則留言？"
              reason="optional"
              onConfirm={async (reason) => {
                await api.restoreComment(c.comment_id, reason || undefined);
                status.notify("已恢復留言");
                refresh();
              }}
            />
          )}
        </div>
      )}
    </li>
  );
}

function RemarkBody({ remark }: { remark: RemarkDetail }) {
  const viewer = useViewer();
  const navigate = useNavigate();
  const login = useLoginPathHere();
  const client = useQueryClient();
  const [editingId, setEditingId] = useState<number | null>(null);
  const comments = new Map(remark.comments.map((c) => [c.comment_id, c]));
  const fresh = useFreshIds(
    `remark-${remark.remark_id}`,
    remark.comments.map((c) => c.comment_id),
    (id) => `新留言：${comments.get(id)?.content.slice(0, 60) ?? ""}`,
  );
  const a = remark.article;
  const avg = { ...remark.scores };
  const courseLink = `/courses/${encodeURIComponent(remark.course_code)}?from=remark`;

  return (
    <article className="remark-page">
      <p className="caption">
        <Link to={courseLink}>
          <span className="mono">{remark.course_code}</span> {remark.course_name}
        </Link>
        ・{formatOffering(remark.offering)}
      </p>
      <h1 className="page-title">{remark.kind === "internal" ? "站內評價" : "站外評價"}</h1>
      <p className="remark-page__flags">
        {remark.status !== "Published" && <Flag>{REMARK_STATUS[remark.status]}</Flag>}
        {remark.is_ai_generated && <Flag>此評價由 AI 生成</Flag>}
        {a?.link_status === "Broken" && <Flag>原文連結失效</Flag>}
        {a?.link_status === "Removed" && <Flag>文章已下架</Flag>}
      </p>

      <div className="remark-page__scores">
        <ScoreBoard avg={avg} size="row" />
      </div>

      {remark.kind === "internal" ? (
        <div className="remark-page__content serif">{remark.content}</div>
      ) : (
        a && (
          <p className="remark-page__article">
            <span className="mono caption">{a.platform}</span>{" "}
            {a.link_status === "Active" ? (
              <a href={a.url} target="_blank" rel="noopener noreferrer">
                {a.title}
                <span aria-hidden="true"> ↗</span>
                <span className="visually-hidden">（另開新分頁）</span>
              </a>
            ) : (
              <span>{a.title}</span>
            )}
            <span className="caption">　本站只收錄連結與標題，全文請見原文。</span>
          </p>
        )
      )}

      <p className="review__meta caption num">
        {remark.author_display && (
          <>
            <Author remark={remark} />・
          </>
        )}
        {remark.published_at ? `${formatDateTime(remark.published_at)} 公開` : `最後修改 ${formatDateTime(remark.updated_at)}`}
        {remark.tags.length > 0 && <span className="review__tags">{remark.tags.map((t) => `＃${t}`).join(" ")}</span>}
      </p>

      <div className="row-actions">
        {remark.status === "Published" && <InteractionButtons remark={remark} />}
        {remark.is_mine && remark.status !== "Deleted" && remark.status !== "Hidden" && (
          <Link className="button-secondary" to={`/remarks/${remark.remark_id}/edit`}>
            修改評價
          </Link>
        )}
        {remark.is_mine && remark.status !== "Deleted" && (
          <ConfirmAction
            label="撤回評價"
            title="撤回這篇評價？"
            description="撤回後評價不再公開，也不能恢復。"
            danger
            onConfirm={async () => {
              await api.withdrawRemark(remark.remark_id);
              status.notify("已撤回評價");
              void client.invalidateQueries({ queryKey: keys.my.all });
              navigate("/me");
            }}
          />
        )}
      </div>

      <section className="comments" aria-labelledby="comments-title">
        <h2 id="comments-title" className="section-title">
          留言
          <span className="section-title__count">{remark.comments.filter((c) => c.status === "Visible").length} 則</span>
        </h2>
        {remark.comments.length === 0 ? (
          <p className="mute">還沒有留言。</p>
        ) : (
          <ol className="comment-list">
            {remark.comments.map((c) => (
              <CommentRow
                key={c.comment_id}
                c={c}
                remarkId={remark.remark_id}
                isAdmin={viewer.isAdmin}
                editing={editingId === c.comment_id}
                fresh={fresh.has(c.comment_id)}
                setEditing={(on) => setEditingId(on ? c.comment_id : null)}
              />
            ))}
          </ol>
        )}
        {remark.status === "Published" &&
          (viewer.user ? (
            editingId === null ? (
              <CommentForm remarkId={remark.remark_id} />
            ) : (
              <p className="caption">正在修改留言；儲存或取消後可以再留言。</p>
            )
          ) : (
            <p>
              <button type="button" className="button-secondary" onClick={() => navigate(login)}>
                登入後留言
              </button>
            </p>
          ))}
      </section>
    </article>
  );
}

export function RemarkPage() {
  const { remarkId = "" } = useParams();
  const id = Number(remarkId);
  const remark = useQuery({ queryKey: keys.remarks.detail(id), queryFn: () => api.remark(id), enabled: Number.isInteger(id) && id > 0 });
  useDocumentTitle(remark.data ? `${remark.data.course_name}的評價` : "評價");
  if (!Number.isInteger(id) || id <= 0 || (remark.isError && isApiError(remark.error) && remark.error.status === 404)) {
    return <NotFoundPage message="找不到這篇評價，可能已被撤回、隱藏，或尚未公開。" />;
  }
  return (
    <div className="page page--narrow">
      <Async query={remark} skeleton={<Skeleton lines={10} />}>
        {(data) => <RemarkBody remark={data} />}
      </Async>
    </div>
  );
}
