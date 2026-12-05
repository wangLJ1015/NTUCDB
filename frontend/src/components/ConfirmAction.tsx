// 需要二次確認或填原因的動作（藍圖 3.0.14 UI-9）：刪除、下架、隱藏、停權等破壞性動作
// 與主要動作分開擺放，按下後先開確認視窗，原因必填時沒填不能送出。
import { useId, useRef, useState, type FormEvent } from "react";

import { errorText, fieldErrors } from "../api/errors";
import { useErrorFocus } from "./forms";

interface ConfirmActionProps {
  /** 觸發按鈕上的文字，例如「隱藏」 */
  label: string;
  /** 確認視窗的標題，例如「隱藏這篇評價？」 */
  title: string;
  description?: string;
  /** 確認按鈕上的文字；預設同 label */
  confirmLabel?: string;
  reason?: "required" | "optional" | "none";
  /** 破壞性動作：確認視窗另外提醒「確認後立即生效」；不另用顏色區分（accent 只留給分數） */
  danger?: boolean;
  disabled?: boolean;
  /** 觸發按鈕的樣式 */
  variant?: "secondary" | "text";
  onConfirm: (reason: string) => Promise<unknown>;
}

export function ConfirmAction({
  label,
  title,
  description,
  confirmLabel,
  reason = "none",
  danger = false,
  disabled = false,
  variant = "secondary",
  onConfirm,
}: ConfirmActionProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const reasonId = useId();
  const [text, setText] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const { ref: formRef, report, reportIf422 } = useErrorFocus();

  const open = () => {
    setText("");
    setError(null);
    ref.current?.showModal();
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (reason === "required" && !text.trim()) {
      setError(new Error("請填寫原因"));
      report();
      return;
    }
    setPending(true);
    setError(null);
    try {
      await onConfirm(text.trim());
      ref.current?.close();
    } catch (err) {
      setError(err);
      if (err instanceof Error) reportIf422(err);
    } finally {
      setPending(false);
    }
  };

  const reasonError = error instanceof Error && error.message === "請填寫原因" ? "請填寫原因" : fieldErrors(error).reason;
  const generalError = error && !reasonError ? errorText(error) : null;

  return (
    <>
      <button
        type="button"
        className={variant === "text" ? "button-text" : "button-secondary"}
        disabled={disabled}
        onClick={open}
      >
        {label}
      </button>
      <dialog ref={ref} className="dialog" aria-labelledby={titleId}>
        <form ref={formRef} onSubmit={submit}>
          <h2 id={titleId} className="dialog__title">
            {title}
          </h2>
          {description && <p>{description}</p>}
          {danger && <p className="caption">確認後立即生效。</p>}
          {reason !== "none" && (
            <div className="field">
              <label htmlFor={reasonId}>原因{reason === "required" ? "（必填）" : "（選填）"}</label>
              <textarea
                id={reasonId}
                rows={3}
                maxLength={200}
                value={text}
                onChange={(e) => setText(e.target.value)}
                aria-invalid={reasonError ? true : undefined}
                aria-describedby={reasonError ? `${reasonId}-error` : undefined}
              />
              {reasonError && (
                <p id={`${reasonId}-error`} className="field__error">
                  {reasonError}
                </p>
              )}
            </div>
          )}
          {generalError && (
            <p className="form-error" role="alert">
              {generalError}
            </p>
          )}
          <div className="dialog__actions">
            <button type="submit" className="button-primary" disabled={pending}>
              {pending ? "處理中…" : (confirmLabel ?? label)}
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
