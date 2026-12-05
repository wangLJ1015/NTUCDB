// P-09 投稿成績（API-09、26）：選班次，填十個等第比例與上課人數；即時顯示比例加總，超過 102% 不能送出（BR-37）；
// 送出後顯示是直接公開還是待審（BR-38：該班次第一份或 Admin 的投稿直接公開）。
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "../api/endpoints";
import { fieldErrors } from "../api/errors";
import { keys } from "../api/keys";
import type { GradeKey, GradePct, OfferingLookupItem } from "../api/types";
import { useViewer } from "../app/auth";
import { Confirmation, SubmitResult } from "../components/Confirmation";
import { FormError, TextField, UnsavedPrompt, useErrorFocus } from "../components/forms";
import { GRADE_COLUMNS } from "../components/GradeTable";
import { OfferingPicker } from "../components/OfferingPicker";
import { formatDecimal, formatOffering } from "../lib/format";
import { useDocumentTitle } from "../lib/useDocumentTitle";

const MAX_SUM = 102;
type PctDraft = Record<GradeKey, string>;
const EMPTY = Object.fromEntries(GRADE_COLUMNS.map((c) => [c.key, ""])) as PctDraft;

function parsePct(v: string): number | null {
  if (v.trim() === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : NaN;
}

export function GradeNewPage() {
  useDocumentTitle("投稿成績");
  const [params] = useSearchParams();
  const viewer = useViewer();
  const client = useQueryClient();
  const [offering, setOffering] = useState<OfferingLookupItem | null>(null);
  const [pct, setPct] = useState<PctDraft>(EMPTY);
  const [classSize, setClassSize] = useState("");
  const [localErrors, setLocalErrors] = useState<Record<string, string>>({});
  const { ref, report, reportIf422 } = useErrorFocus();

  const values = GRADE_COLUMNS.map((c) => parsePct(pct[c.key]));
  const filled = values.filter((v): v is number => v !== null);
  const sum = filled.reduce((s, v) => s + (Number.isNaN(v) ? 0 : v), 0);
  const overLimit = sum > MAX_SUM;

  const submit = useMutation({
    mutationFn: () =>
      api.submitGrade({
        offering_id: offering!.offering_id,
        class_size: classSize.trim() ? Number(classSize) : null,
        pct: Object.fromEntries(GRADE_COLUMNS.map((c) => [c.key, parsePct(pct[c.key])])) as GradePct,
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.my.all });
      if (offering) void client.invalidateQueries({ queryKey: keys.courses.grades(offering.course_code) });
    },
    onError: reportIf422,
  });

  const dirty = !submit.isSuccess && (filled.length > 0 || classSize.trim() !== "");

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errors: Record<string, string> = {};
    if (!offering) errors.offering_id = "請選擇班次";
    GRADE_COLUMNS.forEach((c, i) => {
      const v = values[i];
      if (v !== null && (Number.isNaN(v) || v < 0 || v > 100)) errors[`pct.${c.key}`] = "0 到 100";
    });
    if (filled.length === 0) errors.pct = "至少要填一個等第的比例";
    if (overLimit) errors.pct = `比例加總不能超過 ${MAX_SUM}%`;
    if (classSize.trim() && !(Number.isInteger(Number(classSize)) && Number(classSize) > 0)) errors.class_size = "上課人數必須是正整數";
    setLocalErrors(errors);
    if (Object.keys(errors).length === 0) submit.mutate();
    else report();
  };
  const errors = { ...fieldErrors(submit.error), ...localErrors };

  return (
    <div className="page page--form">
      <h1 className="page-title">投稿成績</h1>
      <SubmitResult>
        {submit.isSuccess && offering && (
          <Confirmation
            title={submit.data.status === "Published" ? "已收到成績投稿，已直接公開" : "已收到成績投稿，等待審核"}
            actions={
              <>
                <Link className="button-primary" to={`/courses/${encodeURIComponent(offering.course_code)}`}>
                  回到課程頁
                </Link>
                <Link className="button-secondary" to="/me?tab=grade">
                  看我的投稿
                </Link>
              </>
            }
          >
            <p>
              {submit.data.status === "Published"
                ? viewer.isAdmin
                  ? "業務經營者的投稿直接公開。"
                  : "這是這個班次的第一份成績資料，已直接公開。"
                : "這個班次已有公開的成績資料，這份需要業務經營者審核，通過後才會公開。"}
            </p>
            <p className="caption">
              <span className="mono">{offering.course_code}</span> {offering.course_name}・{formatOffering(offering)}
            </p>
          </Confirmation>
        )}
      </SubmitResult>
      {!submit.isSuccess && (
        <>
          <p className="mute">填寫各等第的人數比例（%），沒有資料的等第留白。投稿送出後不能修改或撤回，有誤時重新投稿。</p>
          <form ref={ref} className="stack-form" onSubmit={onSubmit} noValidate>
            <OfferingPicker value={offering} onChange={setOffering} initialCourse={params.get("course") ?? ""} error={errors.offering_id} />
            {offering && (
              <p className="selected-summary" role="status">
                已選：<span className="mono">{offering.course_code}</span> {offering.course_name}・{formatOffering(offering)}
              </p>
            )}
            <fieldset className="pct-grid" aria-describedby="pct-sum">
              <legend>各等第比例（%）</legend>
              {GRADE_COLUMNS.map((c) => (
                <TextField
                  key={c.key}
                  label={c.label}
                  type="number"
                  inputMode="decimal"
                  min={0}
                  max={100}
                  step={0.01}
                  value={pct[c.key]}
                  onChange={(e) => setPct({ ...pct, [c.key]: e.target.value })}
                  error={errors[`pct.${c.key}`]}
                />
              ))}
              {errors.pct && <p className="field__error pct-grid__error">{errors.pct}</p>}
            </fieldset>
            <p id="pct-sum" className={overLimit ? "pct-sum pct-sum--over" : "pct-sum"} aria-live="polite">
              已填 {filled.length} 個等第，加總 <span className="num">{formatDecimal(sum)}</span>%
              {overLimit ? `，超過 ${MAX_SUM}% 不能送出` : `（上限 ${MAX_SUM}%，容許四捨五入誤差）`}
            </p>
            <TextField
              label="上課人數（選填）"
              type="number"
              inputMode="numeric"
              min={1}
              value={classSize}
              onChange={(e) => setClassSize(e.target.value)}
              error={errors.class_size}
            />
            <FormError error={submit.error && Object.keys(fieldErrors(submit.error)).length === 0 ? submit.error : null} />
            <button type="submit" className="button-primary" disabled={submit.isPending || overLimit}>
              {submit.isPending ? "送出中…" : "投稿成績"}
            </button>
          </form>
        </>
      )}
      <UnsavedPrompt when={dirty} />
    </div>
  );
}
