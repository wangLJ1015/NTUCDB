// 表單元件（藍圖 3.0.14 UI-9、UI-13）：標籤在輸入框上方、錯誤顯示在欄位旁、
// 四項分數用單選按鈕、離開前提示未儲存的內容。
import { useCallback, useEffect, useId, useRef, useState, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { useBlocker } from "react-router-dom";

import { errorText, isApiError } from "../api/errors";
import type { ScoreKey } from "../api/types";

interface FieldShellProps {
  label: string;
  error?: string;
  hint?: ReactNode;
  children: (ids: { id: string; describedBy: string | undefined; invalid: boolean }) => ReactNode;
  className?: string;
}

export function FieldShell({ label, error, hint, children, className }: FieldShellProps) {
  const id = useId();
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const describedBy = [hint ? hintId : "", error ? errorId : ""].filter(Boolean).join(" ") || undefined;
  return (
    <div className={className ? `field ${className}` : "field"}>
      <label htmlFor={id}>{label}</label>
      {children({ id, describedBy, invalid: Boolean(error) })}
      {hint && (
        <p id={hintId} className="field__hint caption">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} className="field__error">
          {error}
        </p>
      )}
    </div>
  );
}

type InputProps = Omit<InputHTMLAttributes<HTMLInputElement>, "id"> & { label: string; error?: string; hint?: ReactNode; fieldClass?: string };

export function TextField({ label, error, hint, fieldClass, ...rest }: InputProps) {
  return (
    <FieldShell label={label} error={error} hint={hint} className={fieldClass}>
      {({ id, describedBy, invalid }) => <input id={id} aria-describedby={describedBy} aria-invalid={invalid || undefined} {...rest} />}
    </FieldShell>
  );
}

type AreaProps = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "id"> & { label: string; error?: string; hint?: ReactNode; fieldClass?: string };

export function TextArea({ label, error, hint, fieldClass, ...rest }: AreaProps) {
  return (
    <FieldShell label={label} error={error} hint={hint} className={fieldClass}>
      {({ id, describedBy, invalid }) => <textarea id={id} aria-describedby={describedBy} aria-invalid={invalid || undefined} {...rest} />}
    </FieldShell>
  );
}

type SelectProps = Omit<SelectHTMLAttributes<HTMLSelectElement>, "id"> & { label: string; error?: string; hint?: ReactNode; fieldClass?: string };

export function SelectField({ label, error, hint, fieldClass, children, ...rest }: SelectProps) {
  return (
    <FieldShell label={label} error={error} hint={hint} className={fieldClass}>
      {({ id, describedBy, invalid }) => (
        <select id={id} aria-describedby={describedBy} aria-invalid={invalid || undefined} {...rest}>
          {children}
        </select>
      )}
    </FieldShell>
  );
}

export function Checkbox({ label, checked, onChange, hint }: { label: string; checked: boolean; onChange: (v: boolean) => void; hint?: ReactNode }) {
  const id = useId();
  return (
    <div className="checkbox">
      <input id={id} type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <label htmlFor={id}>{label}</label>
      {hint && <p className="caption checkbox__hint">{hint}</p>}
    </div>
  );
}

export const SCORE_FIELDS: { key: ScoreKey; label: string; hint: string }[] = [
  { key: "quality", label: "品質", hint: "課程內容與教學的整體品質，5 分最好" },
  { key: "coolness", label: "涼度", hint: "負擔程度：分數越高負擔越輕（5 分最輕鬆）" },
  { key: "sweetness", label: "甜度", hint: "給分寬鬆程度，5 分最甜" },
  { key: "substance", label: "扎實度", hint: "學到的東西多寡，5 分最扎實" },
];

/** 一項分數：1～5 的單選按鈕（BR-14；涼度的方向依 BR-15 說明） */
export function ScoreInput({
  label,
  hint,
  value,
  onChange,
  error,
}: {
  label: string;
  hint: string;
  value: number | null;
  onChange: (v: number) => void;
  error?: string;
}) {
  const name = useId();
  return (
    <fieldset className="score-input" aria-describedby={`${name}-hint${error ? ` ${name}-error` : ""}`}>
      <legend>{label}</legend>
      <p id={`${name}-hint`} className="caption">
        {hint}
      </p>
      <div className="score-input__options">
        {[1, 2, 3, 4, 5].map((n) => (
          <label key={n} className="score-input__option">
            <input type="radio" name={name} value={n} checked={value === n} onChange={() => onChange(n)} />
            <span className="num">{n}</span>
          </label>
        ))}
      </div>
      {error && (
        <p id={`${name}-error`} className="field__error">
          {error}
        </p>
      )}
    </fieldset>
  );
}

/** 表單上方的整體錯誤（409、500 等）；欄位錯誤另外顯示在欄位旁 */
export function FormError({ error, children }: { error: unknown; children?: ReactNode }) {
  if (!error) return null;
  return (
    <div className="form-error" role="alert">
      <p>{errorText(error)}</p>
      {children}
    </div>
  );
}

/** 表單有未送出的內容時，離開頁面前提示（UI-13） */
export function UnsavedPrompt({ when }: { when: boolean }) {
  const blocker = useBlocker(({ currentLocation, nextLocation }) => when && currentLocation.pathname !== nextLocation.pathname);
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    if (!when) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [when]);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (blocker.state === "blocked" && !dialog.open) dialog.showModal();
    if (blocker.state !== "blocked" && dialog.open) dialog.close();
  }, [blocker.state]);

  return (
    <dialog ref={ref} className="dialog" aria-labelledby="unsaved-title" onCancel={() => blocker.reset?.()}>
      <h2 id="unsaved-title" className="dialog__title">
        還有尚未送出的內容
      </h2>
      <p>離開這一頁後，剛才填寫的內容不會保留。</p>
      <div className="dialog__actions">
        <button type="button" className="button-primary" onClick={() => blocker.reset?.()}>
          留在這一頁
        </button>
        <button type="button" className="button-secondary" onClick={() => blocker.proceed?.()}>
          放棄內容並離開
        </button>
      </div>
    </dialog>
  );
}

/** 欄位的外框：晃動的對象 */
const FIELD_CONTAINER = ".field, .score-input, .picker, .pct-grid, .checkbox";
/** 出錯的標記，依文件順序取第一個 */
const ERROR_MARK = '[aria-invalid="true"], .field__error, .form-error';

/** 重新播放晃動：先移除 class 並強制重排，動畫才會從頭開始 */
function shake(el: HTMLElement) {
  el.classList.remove("shake");
  void el.offsetWidth;
  el.classList.add("shake");
  el.addEventListener("animationend", () => el.classList.remove("shake"), { once: true });
}

/** 送出後等待錯誤出現在畫面上的最長時間；超過就放棄，避免之後不相干的錯誤觸發晃動 */
const PENDING_LIMIT_MS = 2000;

/**
 * 送出時驗證失敗（前端檢查或 422）：第一個出錯的欄位左右晃動一次，焦點移到該欄位（藍圖 3.0.18 UX-4）。
 * 訊息本來就顯示在欄位旁。只在送出時觸發，離開欄位時不晃動。
 * 用法：ref 掛在 form 上；前端檢查沒過時呼叫 report()，mutation 的 onError 呼叫 reportIf422(error)。
 *
 * useMutation 的 onError 比 mutation.error 寫進狀態更早執行，呼叫當下畫面上還沒有錯誤（P8-r3 建議 3），
 * 所以這裡只記下「有一次送出失敗待處理」，每次渲染後檢查，等錯誤真的出現在畫面上才晃動並移動焦點。
 */
export function useErrorFocus<T extends HTMLElement = HTMLFormElement>() {
  const ref = useRef<T>(null);
  const pendingSince = useRef<number | null>(null);
  const [, setAttempt] = useState(0);

  // 每次渲染後執行：mutation 的錯誤狀態更新會讓元件重新渲染，那時就找得到出錯的欄位
  useEffect(() => {
    const root = ref.current;
    const since = pendingSince.current;
    if (since === null || !root) return;
    if (Date.now() - since > PENDING_LIMIT_MS) {
      pendingSince.current = null;
      return;
    }
    const mark = root.querySelector<HTMLElement>(ERROR_MARK);
    if (!mark) return;
    pendingSince.current = null;
    const container = mark.closest<HTMLElement>(FIELD_CONTAINER) ?? mark;
    const target =
      (mark.matches("input, select, textarea") ? mark : null) ??
      container.querySelector<HTMLElement>('[aria-invalid="true"]') ??
      container.querySelector<HTMLElement>("input:not([type=radio]):not([type=checkbox]), textarea") ??
      container.querySelector<HTMLElement>("input, select, textarea");
    shake(container);
    if (target) {
      target.focus();
    } else {
      if (!mark.hasAttribute("tabindex")) mark.setAttribute("tabindex", "-1");
      mark.focus();
    }
  });

  const report = useCallback(() => {
    pendingSince.current = Date.now();
    setAttempt((n) => n + 1);
  }, []);
  const reportIf422 = useCallback(
    (error: Error) => {
      if (isApiError(error) && error.status === 422) report();
    },
    [report],
  );
  return { ref, report, reportIf422 };
}
