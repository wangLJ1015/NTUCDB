// 在對話框中填表的動作（移動評價、修改分數與標籤、建立站外評價等）。
// 送出失敗時保留填寫的內容並把錯誤顯示在對話框內（UI-9）。
import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";

import { errorText, fieldErrors } from "../api/errors";
import { useErrorFocus } from "./forms";

interface FormDialogProps {
  label: string;
  title: string;
  submitLabel: string;
  disabled?: boolean;
  primary?: boolean;
  /** 每次打開時呼叫，用來重設欄位 */
  onOpen?: () => void;
  /** 回傳錯誤訊息表示前端檢查沒過，不送出 */
  validate?: () => string | null;
  onSubmit: () => Promise<unknown>;
  children: (fieldErrors: Record<string, string>) => ReactNode;
}

export function FormDialog({ label, title, submitLabel, disabled, primary, onOpen, validate, onSubmit, children }: FormDialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [error, setError] = useState<unknown>(null);
  const [local, setLocal] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const { ref: formRef, report, reportIf422 } = useErrorFocus();

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const problem = validate?.() ?? null;
    setLocal(problem);
    if (problem) return report();
    setPending(true);
    setError(null);
    try {
      await onSubmit();
      ref.current?.close();
    } catch (err) {
      setError(err);
      if (err instanceof Error) reportIf422(err);
    } finally {
      setPending(false);
    }
  };

  const fields = fieldErrors(error);
  return (
    <>
      <button
        type="button"
        className={primary ? "button-primary" : "button-secondary"}
        disabled={disabled}
        onClick={() => {
          setError(null);
          setLocal(null);
          onOpen?.();
          ref.current?.showModal();
        }}
      >
        {label}
      </button>
      <dialog ref={ref} className="dialog dialog--wide" aria-labelledby={titleId}>
        <form ref={formRef} className="stack-form" onSubmit={submit} noValidate>
          <h2 id={titleId} className="dialog__title">
            {title}
          </h2>
          {children(fields)}
          {Boolean(local || (error && Object.keys(fields).length === 0)) && (
            <p className="form-error" role="alert">
              {local ?? errorText(error)}
            </p>
          )}
          <div className="dialog__actions">
            <button type="submit" className="button-primary" disabled={pending}>
              {pending ? "處理中…" : submitLabel}
            </button>
            <button type="button" className="button-secondary" onClick={() => ref.current?.close()}>
              取消
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
