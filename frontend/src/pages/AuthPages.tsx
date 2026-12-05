// P-05 登入、P-06 註冊（API-02、API-01）。已登入時導回首頁；登入後回到原頁（pages.md 第 3 節）。
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";

import { USE_MOCK } from "../api/client";
import { api } from "../api/endpoints";
import { fieldErrors, isApiError } from "../api/errors";
import { keys } from "../api/keys";
import { safeNext, useViewer } from "../app/auth";
import { status } from "../app/status";
import { FormError, TextField, useErrorFocus } from "../components/forms";
import { QueryPending } from "../components/ledger";
import { useDocumentTitle } from "../lib/useDocumentTitle";

function useAfterLogin() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  return async () => {
    status.setSuspended(false);
    status.setA02Pending(false);
    await client.invalidateQueries();
    await client.fetchQuery({ queryKey: keys.me, queryFn: api.me });
    navigate(next, { replace: true });
  };
}

export function LoginPage() {
  useDocumentTitle("登入");
  const viewer = useViewer();
  const [params] = useSearchParams();
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const after = useAfterLogin();
  const { ref, reportIf422 } = useErrorFocus();
  const submit = useMutation({ mutationFn: () => api.login({ login: login.trim(), password }), onSuccess: after, onError: reportIf422 });

  if (viewer.user && !submit.isPending && !submit.isSuccess) return <Navigate to={safeNext(params.get("next"))} replace />;

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit.mutate();
  };
  const err = submit.error;
  const pending501 = isApiError(err) && err.status === 501;
  const fields = fieldErrors(err);

  return (
    <div className="page page--form">
      <h1 className="page-title">登入</h1>
      {params.get("next") && <p className="mute">這個功能需要登入，登入後會回到原本的頁面。</p>}
      {pending501 ? (
        <div className="query-pending" role="status">
          <p>
            登入功能等待 <span className="mono">A01</span> 完成
          </p>
        </div>
      ) : (
        <FormError error={err && !fields.login && !fields.password ? err : null} />
      )}
      <form ref={ref} className="stack-form" onSubmit={onSubmit} noValidate>
        <TextField label="帳號或信箱" name="login" autoComplete="username" value={login} onChange={(e) => setLogin(e.target.value)} error={fields.login} required />
        <TextField
          label="密碼"
          name="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={fields.password}
          required
        />
        <button type="submit" className="button-primary" disabled={submit.isPending || !login.trim() || !password}>
          {submit.isPending ? "登入中…" : "登入"}
        </button>
      </form>
      <p className="mute">
        還沒有帳號？<Link to={`/register${params.get("next") ? `?${new URLSearchParams({ next: params.get("next")! })}` : ""}`}>註冊</Link>
      </p>
      {USE_MOCK && (
        <p className="caption mock-hint">
          模擬資料模式：可以用 alice（註冊使用者）、admin_kuan 或 admin_mei（業務經營者）登入，密碼見 <span className="mono">src/mock/seed.ts</span> 的 MOCK_PASSWORD。
        </p>
      )}
    </div>
  );
}

export function RegisterPage() {
  useDocumentTitle("註冊");
  const viewer = useViewer();
  const [form, setForm] = useState({ username: "", email: "", password: "", confirm: "" });
  const [localError, setLocalError] = useState<Record<string, string>>({});
  const after = useAfterLogin();
  const { ref, report, reportIf422 } = useErrorFocus();
  const submit = useMutation({
    onError: reportIf422,
    mutationFn: () => api.register({ username: form.username.trim(), email: form.email.trim(), password: form.password }),
    onSuccess: async () => {
      status.notify("註冊完成，已為你登入");
      await after();
    },
  });

  if (viewer.user && !submit.isPending && !submit.isSuccess) return <Navigate to="/" replace />;

  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const errors: Record<string, string> = {};
    if (!/^\w{3,30}$/.test(form.username.trim())) errors.username = "3 到 30 個英數字或底線";
    if (form.password.length < 8) errors.password = "至少 8 個字元";
    else if (new TextEncoder().encode(form.password).length > 72) errors.password = "密碼太長（UTF-8 編碼後不能超過 72 bytes）";
    if (form.confirm !== form.password) errors.confirm = "兩次輸入的密碼不同";
    setLocalError(errors);
    if (Object.keys(errors).length === 0) submit.mutate();
    else report();
  };
  const fields = { ...fieldErrors(submit.error), ...localError };
  const pending501 = isApiError(submit.error) && submit.error.status === 501;

  return (
    <div className="page page--form">
      <h1 className="page-title">註冊</h1>
      <p className="mute">註冊後可以發表評價、留言、收藏、按讚與投稿成績。本站沒有「忘記密碼」，請記好密碼。</p>
      {pending501 && submit.error && isApiError(submit.error) && <QueryPending queryId={submit.error.queryId ?? "?"} />}
      <FormError error={submit.error && !pending501 && Object.keys(fieldErrors(submit.error)).length === 0 ? submit.error : null} />
      <form ref={ref} className="stack-form" onSubmit={onSubmit} noValidate>
        <TextField label="使用者名稱" autoComplete="username" value={form.username} onChange={set("username")} error={fields.username} hint="3 到 30 個英數字或底線，會顯示在非匿名的評價上" required />
        <TextField label="電子信箱" type="email" autoComplete="email" value={form.email} onChange={set("email")} error={fields.email} required />
        <TextField label="密碼" type="password" autoComplete="new-password" value={form.password} onChange={set("password")} error={fields.password} hint="至少 8 個字元" required />
        <TextField label="再輸入一次密碼" type="password" autoComplete="new-password" value={form.confirm} onChange={set("confirm")} error={fields.confirm} required />
        <button type="submit" className="button-primary" disabled={submit.isPending}>
          {submit.isPending ? "建立中…" : "建立帳號"}
        </button>
      </form>
      <p className="mute">
        已經有帳號？<Link to="/login">登入</Link>
      </p>
    </div>
  );
}
