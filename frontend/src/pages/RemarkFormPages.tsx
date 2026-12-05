// P-07 發表站內評價（API-09、08、16）與 P-08 修改評價（API-15、17）。
// 四項分數附涼度方向說明（BR-15）；送出後提示「審核通過後公開」；修改已公開的評價前提示需要重新審核（BR-23）。
// 修改時以載入時的 updated_at 當作 expected_updated_at（T-04），409 stale_version 時保留填寫中的內容。
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";

import { api } from "../api/endpoints";
import { fieldErrors, isApiError } from "../api/errors";
import { keys } from "../api/keys";
import type { OfferingLookupItem, RemarkDetail, RemarkInput, ScoreKey } from "../api/types";
import { status } from "../app/status";
import { Async, Skeleton } from "../components/Async";
import { Checkbox, FormError, ScoreInput, SCORE_FIELDS, TextArea, UnsavedPrompt } from "../components/forms";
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
  const navigate = useNavigate();
  const client = useQueryClient();
  const [offering, setOffering] = useState<OfferingLookupItem | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const create = useMutation({
    mutationFn: () => api.createRemark({ offering_id: offering!.offering_id, ...toInput(draft) }),
    onSuccess: () => {
      status.notify("已送出評價，審核通過後公開");
      void client.invalidateQueries({ queryKey: keys.my.all });
    },
  });
  // 送出成功、離開前提示解除後才換頁
  useEffect(() => {
    if (create.data) navigate(`/remarks/${create.data.remark_id}`, { replace: true });
  }, [create.data, navigate]);
  const dirty = !create.isSuccess && (draft.content.trim() !== "" || Object.values(draft.scores).some((v) => v !== null));

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errors = validate(draft);
    if (!offering) errors.offering_id = "請選擇班次";
    setLocalErrors(errors);
    if (Object.keys(errors).length === 0) create.mutate();
  };
  const errors = { ...fieldErrors(create.error), ...localErrors };

  return (
    <div className="page page--form">
      <h1 className="page-title">發表評價</h1>
      <p className="mute">所有評價都要經過業務經營者審核，通過後才會公開。</p>
      <form className="stack-form" onSubmit={onSubmit} noValidate>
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
      <UnsavedPrompt when={dirty} />
    </div>
  );
}

function EditForm({ remark }: { remark: RemarkDetail }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const initial: Draft = {
    scores: { quality: remark.scores.quality, coolness: remark.scores.coolness, sweetness: remark.scores.sweetness, substance: remark.scores.substance },
    content: remark.content ?? "",
    is_anonymous: remark.author_display === "匿名",
  };
  const [draft, setDraft] = useState<Draft>(initial);
  const [version, setVersion] = useState(remark.updated_at);
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: () => api.updateRemark(remark.remark_id, { expected_updated_at: version, ...toInput(draft) }),
    onSuccess: () => {
      status.notify("已儲存修改，審核通過後公開");
      void client.invalidateQueries({ queryKey: keys.remarks.detail(remark.remark_id) });
      void client.invalidateQueries({ queryKey: keys.my.all });
    },
  });
  useEffect(() => {
    if (save.isSuccess) navigate(`/remarks/${remark.remark_id}`, { replace: true });
  }, [save.isSuccess, navigate, remark.remark_id]);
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
  };
  const errors = { ...fieldErrors(save.error), ...localErrors };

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
      <form className="stack-form" onSubmit={onSubmit} noValidate>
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
      <UnsavedPrompt when={dirty} />
    </>
  );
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
