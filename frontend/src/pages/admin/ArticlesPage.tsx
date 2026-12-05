// P-13 後臺：站外文章。待處理清單與全部文章（API-39）；手動收錄（API-40）、改連結狀態（API-41）、
// 為文章指定班次建立站外評價（API-42）。只存連結與標題，不存全文（H-14）。
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/endpoints";
import { keys } from "../../api/keys";
import { LINK_STATUS } from "../../api/labels";
import type { ArticleItem, LinkStatus, OfferingLookupItem, Platform, ScoreKey } from "../../api/types";
import { Async, Skeleton } from "../../components/Async";
import { ActionButton } from "../../components/ActionButton";
import { ConfirmAction } from "../../components/ConfirmAction";
import { FormDialog } from "../../components/FormDialog";
import { Checkbox, ScoreInput, SCORE_FIELDS, SelectField, TextArea, TextField } from "../../components/forms";
import { Flag } from "../../components/ledger";
import { OfferingPicker } from "../../components/OfferingPicker";
import { Pager, useOffset, useUrlParams } from "../../components/Pager";
import { formatDateTime, formatInt, formatTerm } from "../../lib/format";
import { useDocumentTitle } from "../../lib/useDocumentTitle";
import { parseTags, useAdminAction } from "./common";

const LIMIT = 20;
const INVALIDATE = [keys.admin.articlesAll, keys.admin.remarksAll, keys.admin.logsAll];

function AddArticle() {
  const act = useAdminAction(INVALIDATE);
  const blank = { platform: "PTT" as Platform, url: "", title: "", posted_at: "", is_multi_course: false };
  const [form, setForm] = useState(blank);
  return (
    <FormDialog
      label="手動收錄文章"
      title="手動收錄站外文章"
      submitLabel="收錄文章"
      primary
      onOpen={() => setForm(blank)}
      validate={() => (!form.url.trim() ? "請填寫網址" : !form.title.trim() ? "請填寫標題" : null)}
      onSubmit={() =>
        act(
          () =>
            api.addArticle({
              platform: form.platform,
              url: form.url.trim(),
              title: form.title.trim(),
              posted_at: form.posted_at ? new Date(form.posted_at).toISOString() : null,
              is_multi_course: form.is_multi_course,
            }),
          "已收錄文章",
        )
      }
    >
      {(errors) => (
        <>
          <SelectField label="平台" value={form.platform} onChange={(e) => setForm({ ...form, platform: e.target.value as Platform })} error={errors.platform}>
            <option value="PTT">PTT</option>
            <option value="Dcard">Dcard</option>
          </SelectField>
          <TextField label="網址" type="url" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} error={errors.url} hint="PTT 或 Dcard 的文章網址" />
          <TextField label="標題" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} error={errors.title} />
          <TextField label="發文時間（選填）" type="datetime-local" value={form.posted_at} onChange={(e) => setForm({ ...form, posted_at: e.target.value })} error={errors.posted_at} />
          <Checkbox label="這篇文章評論多門課" checked={form.is_multi_course} onChange={(v) => setForm({ ...form, is_multi_course: v })} />
        </>
      )}
    </FormDialog>
  );
}

function CreateReview({ a }: { a: ArticleItem }) {
  const act = useAdminAction(INVALIDATE);
  const [offering, setOffering] = useState<OfferingLookupItem | null>(null);
  const [scores, setScores] = useState<Record<ScoreKey, number | null>>({ quality: null, coolness: null, sweetness: null, substance: null });
  const [tags, setTags] = useState("");
  const [reason, setReason] = useState("");
  return (
    <FormDialog
      label="建立站外評價"
      title={`為「${a.title}」建立站外評價`}
      submitLabel="建立站外評價"
      disabled={a.status === "Removed"}
      onOpen={() => {
        setOffering(null);
        setScores({ quality: null, coolness: null, sweetness: null, substance: null });
        setTags("");
        setReason("");
      }}
      validate={() => (!offering ? "請選擇班次" : Object.values(scores).some((v) => v === null) ? "請填四項分數" : null)}
      onSubmit={() =>
        act(
          () =>
            api.articleReview(a.article_id, {
              offering_id: offering!.offering_id,
              quality: scores.quality!,
              coolness: scores.coolness!,
              sweetness: scores.sweetness!,
              substance: scores.substance!,
              tags: parseTags(tags),
              reason: reason.trim() || undefined,
            }),
          "已建立站外評價",
        )
      }
    >
      {(errors) => (
        <>
          <OfferingPicker value={offering} onChange={setOffering} error={errors.offering_id} />
          <div className="score-inputs">
            {SCORE_FIELDS.map((f) => (
              <ScoreInput key={f.key} label={f.label} hint={f.hint} value={scores[f.key]} onChange={(v) => setScores({ ...scores, [f.key]: v })} />
            ))}
          </div>
          <TextField label="標籤（選填）" value={tags} onChange={(e) => setTags(e.target.value)} hint="以頓號或逗號分隔，最多 10 個" error={errors.tags} />
          <TextArea label="原因（選填）" rows={2} maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} />
        </>
      )}
    </FormDialog>
  );
}

function ArticleRow({ a }: { a: ArticleItem }) {
  const act = useAdminAction(INVALIDATE);
  const setStatus = (status: LinkStatus) => act(() => api.articleStatus(a.article_id, { status }), `已改為「${LINK_STATUS[status]}」`, { inline: true });
  return (
    <li className="queue-item">
      <div className="queue-item__head">
        <p>
          <span className="mono caption">{a.platform}</span>{" "}
          <a href={a.url} target="_blank" rel="noopener noreferrer">
            {a.title}
            <span aria-hidden="true"> ↗</span>
            <span className="visually-hidden">（另開新分頁）</span>
          </a>
        </p>
        <p className="queue-item__flags">
          <Flag>{LINK_STATUS[a.status]}</Flag>
          {a.is_pending && <Flag>待處理</Flag>}
          {a.is_multi_course && <Flag>多課文章</Flag>}
        </p>
      </div>
      <p className="caption num">
        {a.posted_at ? `${formatDateTime(a.posted_at)} 發文` : "沒有發文時間"}・{formatDateTime(a.crawled_at)} 收錄・站外評價 {formatInt(a.review_count)} 份
      </p>
      {a.reviewed_offerings.length > 0 && (
        <p className="caption">
          已評論：
          {a.reviewed_offerings.map((o, i) => (
            <span key={o.offering_id}>
              {i > 0 && "、"}
              <Link to={`/courses/${encodeURIComponent(o.course_code)}`}>
                <span className="mono">{o.course_code}</span> {formatTerm(o)}
              </Link>
            </span>
          ))}
        </p>
      )}
      <div className="row-actions">
        <CreateReview a={a} />
        {a.status === "Active" && <ActionButton onClick={() => setStatus("Broken")}>標為連結失效</ActionButton>}
        {a.status === "Broken" && <ActionButton onClick={() => setStatus("Active")}>標為連結正常</ActionButton>}
        {a.status === "Removed" && (
          <ConfirmAction
            label="恢復文章"
            title="恢復這篇已下架的文章？"
            description="文章恢復為連結正常。下架時一併隱藏的站外評價不會自動恢復，需要時到「評價管理」的「已隱藏」逐篇恢復。"
            onConfirm={() => act(() => api.articleStatus(a.article_id, { status: "Active" }), "已恢復文章")}
          />
        )}
        {a.status !== "Removed" && (
          <ConfirmAction
            label="下架文章"
            title="下架這篇文章？"
            description="由這篇文章產生的已公開站外評價會一併隱藏，每份各記一筆管理紀錄。"
            reason="required"
            danger
            onConfirm={(reason) => act(() => api.articleStatus(a.article_id, { status: "Removed", reason }), "已下架文章")}
          />
        )}
      </div>
    </li>
  );
}

/** 標題關鍵字；網址的 q 改變時（例如按上一頁）以 key 重新建立，輸入框跟著更新（UI-11） */
function TitleSearch({ q, onApply }: { q: string; onApply: (q: string) => void }) {
  const [draft, setDraft] = useState(q);
  return (
    <form
      className="inline-form"
      onSubmit={(e) => {
        e.preventDefault();
        onApply(draft.trim());
      }}
    >
      <TextField label="標題關鍵字" value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" />
      <button type="submit" className="button-secondary">
        搜尋標題
      </button>
    </form>
  );
}

export function AdminArticlesPage() {
  useDocumentTitle("站外文章");
  const [params, update] = useUrlParams();
  const offset = useOffset();
  const view = params.get("view") === "all" ? "all" : "pending";
  const st = (params.get("status") ?? "") as LinkStatus | "";
  const platform = (params.get("platform") ?? "") as Platform | "";
  const multi = params.get("multi") ?? "";
  const q = params.get("q") ?? "";
  const f = {
    pending_only: view === "pending",
    status: st || undefined,
    platform: platform || undefined,
    is_multi_course: multi === "" ? undefined : multi === "true",
    q: q || undefined,
    limit: LIMIT,
    offset,
  };
  const list = useQuery({ queryKey: keys.admin.articles(f), queryFn: () => api.articles(f), placeholderData: keepPreviousData });

  return (
    <>
      <div className="section-head">
        <h1 className="page-title">站外文章</h1>
        <AddArticle />
      </div>
      <nav className="tabs tabs--sub" aria-label="文章清單">
        <Link to="/admin/articles" aria-current={view === "pending" ? "page" : undefined}>
          待處理
        </Link>
        <Link to="/admin/articles?view=all" aria-current={view === "all" ? "page" : undefined}>
          全部文章
        </Link>
      </nav>
      <p className="caption">待處理：對不到班次、還沒有站外評價的文章（包括多課文章）。可以為它指定班次建立站外評價，或下架。</p>
      <div className="filter-row">
        <SelectField label="連結狀態" value={st} onChange={(e) => update({ status: e.target.value })}>
          <option value="">全部</option>
          {(Object.keys(LINK_STATUS) as LinkStatus[]).map((s) => (
            <option key={s} value={s}>
              {LINK_STATUS[s]}
            </option>
          ))}
        </SelectField>
        <SelectField label="平台" value={platform} onChange={(e) => update({ platform: e.target.value })}>
          <option value="">全部</option>
          <option value="PTT">PTT</option>
          <option value="Dcard">Dcard</option>
        </SelectField>
        <SelectField label="多課文章" value={multi} onChange={(e) => update({ multi: e.target.value })}>
          <option value="">不限</option>
          <option value="true">只看多課文章</option>
          <option value="false">只看單課文章</option>
        </SelectField>
        <TitleSearch key={q} q={q} onApply={(v) => update({ q: v })} />
      </div>
      <Async query={list} skeleton={<Skeleton lines={8} />}>
        {(data) =>
          data.items.length === 0 ? (
            <p className="empty mute">{view === "pending" ? "目前沒有待處理的文章。" : "沒有符合條件的文章。"}</p>
          ) : (
            <>
              <ol className="queue">
                {data.items.map((a) => (
                  <ArticleRow key={a.article_id} a={a} />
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
