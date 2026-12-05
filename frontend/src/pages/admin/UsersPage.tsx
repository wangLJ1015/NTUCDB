// P-18 後臺：帳號管理。輸入 username 後停權、恢復或設為 Admin（API-57、58）。
// 本期沒有使用者列表，也不提供解除 Admin（BR-46）。
import { useState } from "react";

import { api } from "../../api/endpoints";
import { TextField } from "../../components/forms";
import { ConfirmAction } from "../../components/ConfirmAction";
import { useDocumentTitle } from "../../lib/useDocumentTitle";
import { useAdminAction } from "./common";

const STATUS_TEXT: Record<string, string> = { Active: "使用中", Suspended: "已停權", Deleted: "已刪除" };

export function AdminUsersPage() {
  useDocumentTitle("帳號管理");
  const [username, setUsername] = useState("");
  const [last, setLast] = useState<string | null>(null);
  const act = useAdminAction([]);
  const name = username.trim();

  return (
    <>
      <h1 className="page-title">帳號管理</h1>
      <p className="mute">輸入使用者名稱後選擇動作。停權的帳號無法登入與使用任何需要登入的功能；本期不提供解除 Admin，需要時把該帳號停權。</p>
      <div className="stack-form page--form">
        <TextField label="使用者名稱" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="off" />
        <div className="row-actions">
          <ConfirmAction
            label="停權"
            title={`停權 ${name}？`}
            description="停權後這個帳號立即無法使用需要登入的功能，之後可以恢復。"
            danger
            disabled={!name}
            onConfirm={async () => {
              const res = await act(() => api.userStatus(name, "Suspended"), `已停權 ${name}`);
              if (res) setLast(`${res.username}：${STATUS_TEXT[res.account_status] ?? res.account_status}`);
            }}
          />
          <ConfirmAction
            label="恢復"
            title={`恢復 ${name}？`}
            disabled={!name}
            onConfirm={async () => {
              const res = await act(() => api.userStatus(name, "Active"), `已恢復 ${name}`);
              if (res) setLast(`${res.username}：${STATUS_TEXT[res.account_status] ?? res.account_status}`);
            }}
          />
          <ConfirmAction
            label="設為 Admin"
            title={`把 ${name} 設為業務經營者？`}
            description="本期不提供解除 Admin，請確認對象正確。"
            disabled={!name}
            onConfirm={async () => {
              const res = await act(() => api.makeAdmin(name), `已把 ${name} 設為業務經營者`);
              if (res) setLast(`${name}：已設為業務經營者`);
            }}
          />
        </div>
        {last && (
          <p className="form-note" role="status">
            最近一次操作：<span className="user-text">{last}</span>
          </p>
        )}
      </div>
    </>
  );
}
