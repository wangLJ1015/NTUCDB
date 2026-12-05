// P-11 帳號設定：修改密碼（API-05）、刪除帳號（API-06，二次確認並說明內容會保留，顯示為「已刪除的使用者」，BR-48）。
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useId, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { api } from "../api/endpoints";
import { errorText, fieldErrors } from "../api/errors";
import { keys } from "../api/keys";
import { useViewer } from "../app/auth";
import { status } from "../app/status";
import { FormError, TextField, useErrorFocus } from "../components/forms";
import { useDocumentTitle } from "../lib/useDocumentTitle";

function PasswordForm() {
  const [form, setForm] = useState({ current: "", next: "", confirm: "" });
  const [local, setLocal] = useState<Record<string, string>>({});
  const { ref, report, reportIf422 } = useErrorFocus();
  const change = useMutation({
    onError: reportIf422,
    mutationFn: () => api.changePassword({ current_password: form.current, new_password: form.next }),
    onSuccess: () => {
      setForm({ current: "", next: "", confirm: "" });
      status.notify("已修改密碼");
    },
  });
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errors: Record<string, string> = {};
    if (!form.current) errors.current_password = "請輸入目前的密碼";
    if (form.next.length < 8) errors.new_password = "至少 8 個字元";
    else if (new TextEncoder().encode(form.next).length > 72) errors.new_password = "密碼太長（UTF-8 編碼後不能超過 72 bytes）";
    if (form.confirm !== form.next) errors.confirm = "兩次輸入的新密碼不同";
    setLocal(errors);
    if (Object.keys(errors).length === 0) change.mutate();
    else report();
  };
  const errors = { ...fieldErrors(change.error), ...local };
  return (
    <form ref={ref} className="stack-form" onSubmit={onSubmit} noValidate>
      <TextField label="目前的密碼" type="password" autoComplete="current-password" value={form.current} onChange={(e) => setForm({ ...form, current: e.target.value })} error={errors.current_password} />
      <TextField label="新密碼" type="password" autoComplete="new-password" value={form.next} onChange={(e) => setForm({ ...form, next: e.target.value })} error={errors.new_password} hint="至少 8 個字元" />
      <TextField label="再輸入一次新密碼" type="password" autoComplete="new-password" value={form.confirm} onChange={(e) => setForm({ ...form, confirm: e.target.value })} error={errors.confirm} />
      <FormError error={change.error && Object.keys(fieldErrors(change.error)).length === 0 ? change.error : null} />
      <button type="submit" className="button-primary" disabled={change.isPending}>
        {change.isPending ? "修改中…" : "修改密碼"}
      </button>
    </form>
  );
}

function DeleteAccount() {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [password, setPassword] = useState("");
  const client = useQueryClient();
  const navigate = useNavigate();
  // 密碼錯誤時 API-06 回 422：密碼欄位晃動並取得焦點（3.0.18 UX-4、P8-r4 問題 1）
  const { ref: formRef, reportIf422 } = useErrorFocus();
  const remove = useMutation({
    mutationFn: () => api.deleteAccount({ password }),
    onError: reportIf422,
    onSuccess: () => {
      ref.current?.close();
      client.setQueryData(keys.me, { user: null });
      client.removeQueries({ queryKey: keys.my.all });
      status.notify("帳號已刪除");
      navigate("/", { replace: true });
    },
  });
  return (
    <>
      <p>刪除後無法再登入，也不能用同一個使用者名稱或信箱重新註冊。你發表的評價與留言會保留，作者顯示為「已刪除的使用者」。</p>
      <button
        type="button"
        className="button-secondary"
        onClick={() => {
          setPassword("");
          remove.reset();
          ref.current?.showModal();
        }}
      >
        刪除帳號
      </button>
      <dialog ref={ref} className="dialog" aria-labelledby={titleId}>
        <form
          ref={formRef}
          onSubmit={(e) => {
            e.preventDefault();
            remove.mutate();
          }}
        >
          <h2 id={titleId} className="dialog__title">
            確定要刪除帳號？
          </h2>
          <p>這個動作無法復原。評價與留言會保留，顯示為「已刪除的使用者」。請輸入密碼確認。</p>
          <TextField
            label="密碼"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            error={fieldErrors(remove.error).password}
          />
          {remove.error && !fieldErrors(remove.error).password && (
            <p className="form-error" role="alert">
              {errorText(remove.error)}
            </p>
          )}
          <div className="dialog__actions">
            <button type="submit" className="button-primary" disabled={!password || remove.isPending}>
              {remove.isPending ? "刪除中…" : "永久刪除帳號"}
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

export function SettingsPage() {
  useDocumentTitle("帳號設定");
  const viewer = useViewer();
  return (
    <div className="page page--form">
      <h1 className="page-title">帳號設定</h1>
      <p className="mute">
        <span className="user-text">{viewer.user?.username}</span>・{viewer.user?.email}
      </p>
      <section className="settings-section" aria-labelledby="pw-title">
        <h2 id="pw-title" className="section-title">
          修改密碼
        </h2>
        <PasswordForm />
      </section>
      <section className="settings-section settings-section--danger" aria-labelledby="del-title">
        <h2 id="del-title" className="section-title">
          刪除帳號
        </h2>
        <DeleteAccount />
      </section>
    </div>
  );
}
