// P-07 發表站內評價（API-09、08、16）與 P-08 修改評價（API-15、17）。
// 四項分數附涼度方向說明（BR-15）；送出後以確認區塊說明「審核通過後公開」與下一步（3.0.18 UX-4）；
// 修改已公開的評價前提示需要重新審核（BR-23）。驗證失敗時第一個出錯的欄位晃動並取得焦點。
// 修改時以載入時的 updated_at 當作 expected_updated_at（T-04），409 stale_version 時保留填寫中的內容。
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { api } from "../api/endpoints";
import { fieldErrors, isApiError } from "../api/errors";
import { keys } from "../api/keys";
import type { OfferingLookupItem, RemarkDetail, RemarkInput, ScoreKey } from "../api/types";
import { status } from "../app/status";
import { Async, Skeleton } from "../components/Async";
import { Confirmation, SubmitResult } from "../components/Confirmation";
import { Checkbox, FormError, ScoreInput, SCORE_FIELDS, TextArea, UnsavedPrompt, useErrorFocus } from "../components/forms";
import { OfferingPicker } from "../components/OfferingPicker";
import { formatOffering } from "../lib/format";
import { useDocumentTitle } from "../lib/useDocumentTitle";
import { ForbiddenPage, NotFoundPage } from "./StatusPages";

type Draft = { scores: Record<ScoreKey, number | null>; content: string; is_anonymous: boolean };

const EMPTY: Draft = { scores: { quality: null, coolness: null, sweetness: null, substance: null }, content: "", is_anonymous: false };

function validate(d: Draft): Record<string, string> {
  const errors: Record<string, string> = {};
  for (const f of SCORE_FIELDS) if (d.scores[f.key] === null) errors[f.key] = `請選擇${f.label}的分數`;
  if (!d.content.trim()) errors.content = "請寫下內文";
  else if (d.content.length > 5000) errors.content = "最多 5000 字";
  return errors;
}

function toInput(d: Draft): RemarkInput {
  return {
    quality: d.scores.quality!,
    coolness: d.scores.coolness!,
    sweetness: d.scores.sweetness!,
    substance: d.scores.substance!,
    content: d.content,
    is_anonymous: d.is_anonymous,
  };
}

function RemarkFields({ draft, setDraft, errors }: { draft: Draft; setDraft: (d: Draft) => void; errors: Record<string, string> }) {
  return (
    <>
      <div className="score-inputs">
        {SCORE_FIELDS.map((f) => (
          <ScoreInput
            key={f.key}
            label={f.label}
            hint={f.hint}
            value={draft.scores[f.key]}
            onChange={(v) => setDraft({ ...draft, scores: { ...draft.scores, [f.key]: v } })}
            error={errors[f.key]}
          />
        ))}
      </div>
      <TextArea
        label="內文"
        rows={8}
        maxLength={5000}
        value={draft.content}
        onChange={(e) => setDraft({ ...draft, content: e.target.value })}
        error={errors.content}
        hint={`上課方式、作業、考試與給分的經驗；最多 5000 字（目前 ${draft.content.length} 字）`}
      />
      <Checkbox
        label="匿名發表"
        checked={draft.is_anonymous}
        onChange={(v) => setDraft({ ...draft, is_anonymous: v })}
        hint="匿名時其他人只會看到「匿名」，業務經營者也看不到作者。"
      />
    </>
  );
}

export function RemarkNewPage() {
  useDocumentTitle("發表評價");
  const [params] = useSearchParams();
  const client = useQueryClient();
  const [offering, setOffering] = useState<OfferingLookupItem | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const { ref, report, reportIf422 } = useErrorFocus();
  const create = useMutation({
    mutationFn: () => api.createRemark({ offering_id: offering!.offering_id, ...toInput(draft) }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.my.all });
    },
    onError: reportIf422,
  });
  const dirty = !create.isSuccess && (draft.content.trim() !== "" || Object.values(draft.scores).some((v) => v !== null));

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errors = validate(draft);
    if (!offering) errors.offering_id = "請選擇班次";
    setLocalErrors(errors);
    if (Object.keys(errors).length === 0) create.mutate();
    else report();
  };
  const errors = { ...fieldErrors(create.error), ...localErrors };

  return (
    <div className="page page--form">
      <h1 className="page-title">發表評價</h1>
      <SubmitResult>
        {create.data && offering && (
          <Confirmation
            title="已送出評價"
            actions={
              <>
                <Link className="button-primary" to={`/courses/${encodeURIComponent(offering.course_code)}`}>
                  回到課程頁
                </Link>
                <Link className="button-secondary" to="/me?tab=remark">
                  到我的頁面看狀態
                </Link>
                <Link className="button-text" to={`/remarks/${create.data.remark_id}`}>
                  看這篇評價
                </Link>
              </>
            }
          >
            <p>已送出評價，審核通過後公開。審核前只有你看得到，狀態顯示為「待審」。</p>
            <p className="caption">
              <span className="mono">{offering.course_code}</span> {offering.course_name}・{formatOffering(offering)}
            </p>
          </Confirmation>
        )}
      </SubmitResult>
      {!create.isSuccess && (
        <>
          <p className="mute">所有評價都要經過業務經營者審核，通過後才會公開。</p>
          <form ref={ref} className="stack-form" onSubmit={onSubmit} noValidate>
            <OfferingPicker value={offering} onChange={setOffering} initialCourse={params.get("course") ?? ""} error={errors.offering_id} />
            {offering && (
              <p className="selected-summary" role="status">
                已選：<span className="mono">{offering.course_code}</span> {offering.course_name}・{formatOffering(offering)}
              </p>
            )}
            <RemarkFields draft={draft} setDraft={setDraft} errors={errors} />
            <FormError error={create.error && Object.keys(fieldErrors(create.error)).length === 0 ? create.error : null} />
            <button type="submit" className="button-primary" disabled={create.isPending}>
              {create.isPending ? "送出中…" : "發表評價"}
            </button>
          </form>
        </>
      )}
      <UnsavedPrompt when={dirty} />
    </div>
  );
}

function EditForm({ remark }: { remark: RemarkDetail }) {
  const client = useQueryClient();
  const { ref, report, reportIf422 } = useErrorFocus();
  const initial: Draft = {
    scores: { quality: remark.scores.quality, coolness: remark.scores.coolness, sweetness: remark.scores.sweetness, substance: remark.scores.substance },
    content: remark.content ?? "",
    is_anonymous: remark.author_display === "匿名",
  };
  const [draft, setDraft] = useState<Draft>(initial);
  const [version, setVersion] = useState(remark.updated_at);
  // 儲存後重新讀取的狀態會變成待審，確認區塊依開啟時的狀態說明
  const [wasPublished] = useState(remark.status === "Published");
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: () => api.updateRemark(remark.remark_id, { expected_updated_at: version, ...toInput(draft) }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.remarks.detail(remark.remark_id) });
      void client.invalidateQueries({ queryKey: keys.my.all });
    },
    onError: reportIf422,
  });
  const dirty = !save.isSuccess && JSON.stringify(draft) !== JSON.stringify(initial);
  const stale = isApiError(save.error) && save.error.code === "stale_version";

  /** 重新載入最新版本的 updated_at，保留表單中填寫的內容 */
  const reload = async () => {
    const latest = await client.fetchQuery({ queryKey: keys.remarks.detail(remark.remark_id), queryFn: () => api.remark(remark.remark_id), staleTime: 0 });
    setVersion(latest.updated_at);
    save.reset();
    status.notify("已載入最新版本，你填寫的內容仍保留在表單中，確認後再儲存一次");
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errors = validate(draft);
    setLocalErrors(errors);
    if (Object.keys(errors).length === 0) save.mutate();
    else report();
  };
  const errors = { ...fieldErrors(save.error), ...localErrors };
  const courseLink = `/courses/${encodeURIComponent(remark.course_code)}`;

  return (
    <>
      <SubmitResult>
        {save.isSuccess && (
          <Confirmation
            title="已儲存修改"
            actions={
              <>
                <Link className="button-primary" to={`/remarks/${remark.remark_id}`}>
                  看這篇評價
                </Link>
                <Link className="button-secondary" to="/me?tab=remark">
                  到我的頁面看狀態
                </Link>
                <Link className="button-text" to={courseLink}>
                  回到課程頁
                </Link>
              </>
            }
          >
            <p>已儲存修改，審核通過後公開。審核前狀態顯示為「待審」{wasPublished && "，原本公開的內容會先下架"}。</p>
          </Confirmation>
        )}
      </SubmitResult>
      {!save.isSuccess && editFields()}
      <UnsavedPrompt when={dirty} />
    </>
  );

  // 一般函式（不是元件），重新渲染時不會重建表單，輸入框不失焦
  function editFields() {
    return (
      <>
        <p className="caption">
          <span className="mono">{remark.course_code}</span> {remark.course_name}・{formatOffering(remark.offering)}
        </p>
        {remark.status === "Published" && (
          <p className="form-note" role="note">
            修改後需重新審核，審核前不公開。
          </p>
        )}
        <form ref={ref} className="stack-form" onSubmit={onSubmit} noValidate>
          <RemarkFields draft={draft} setDraft={setDraft} errors={errors} />
          <FormError error={save.error && Object.keys(fieldErrors(save.error)).length === 0 ? save.error : null}>
            {stale && (
              <button type="button" className="button-secondary" onClick={() => void reload()}>
                重新載入
              </button>
            )}
          </FormError>
          <div className="row-actions">
            <button type="submit" className="button-primary" disabled={save.isPending}>
              {save.isPending ? "儲存中…" : "儲存修改"}
            </button>
            <Link className="button-secondary" to={`/remarks/${remark.remark_id}`}>
              取消
            </Link>
          </div>
        </form>
      </>
    );
  }
}

export function RemarkEditPage() {
  useDocumentTitle("修改評價");
  const { remarkId = "" } = useParams();
  const id = Number(remarkId);
  const remark = useQuery({ queryKey: keys.remarks.detail(id), queryFn: () => api.remark(id), staleTime: 0, enabled: id > 0 });
  if (remark.isError && isApiError(remark.error) && remark.error.status === 404) return <NotFoundPage message="找不到這篇評價。" />;
  if (remark.data && !remark.data.is_mine) return <ForbiddenPage message="只有作者可以修改這篇評價" />;
  if (remark.data && (remark.data.status === "Hidden" || remark.data.status === "Deleted" || remark.data.kind !== "internal")) {
    return <ForbiddenPage message="這篇評價目前不能修改" />;
  }
  return (
    <div className="page page--form">
      <h1 className="page-title">修改評價</h1>
      <Async query={remark} skeleton={<Skeleton lines={10} />}>
        {(data) => <EditForm remark={data} />}
      </Async>
    </div>
  );
}
