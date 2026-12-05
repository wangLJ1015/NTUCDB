// P-15 後臺：管理紀錄。評價與留言的管理紀錄列在一起（API-46，B04），
// 可依對象、Admin、動作、評價、留言、課程、時間篩選；條件放在網址（UI-11）。
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/endpoints";
import { keys } from "../../api/keys";
import { ACTIONS } from "../../api/labels";
import { Async, Skeleton } from "../../components/Async";
import { SelectField, TextField } from "../../components/forms";
import { Pager, useOffset, useUrlParams } from "../../components/Pager";
import { formatDateTime } from "../../lib/format";
import { useDocumentTitle } from "../../lib/useDocumentTitle";

const LIMIT = 30;
const TEXT_FILTERS = [
  ["admin_id", "Admin 代號", "number"],
  ["remark_id", "評價代號", "number"],
  ["comment_id", "留言代號", "number"],
  ["course_code", "課號", "text"],
  ["from", "起（含）", "date"],
  ["to", "迄（不含）", "date"],
] as const;

function TextFilters({ values, onApply }: { values: Record<string, string>; onApply: (v: Record<string, string>) => void }) {
  const [draft, setDraft] = useState(values);
  const apply = (e: FormEvent) => {
    e.preventDefault();
    onApply(Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, v.trim()])));
  };
  return (
    <form className="filter-row" onSubmit={apply}>
      {TEXT_FILTERS.map(([key, label, type]) => (
        <TextField
          key={key}
          label={label}
          type={type}
          inputMode={type === "number" ? "numeric" : undefined}
          value={draft[key]}
          onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
        />
      ))}
      <button type="submit" className="button-secondary">
        套用篩選
      </button>
    </form>
  );
}

export function AdminLogsPage() {
  useDocumentTitle("管理紀錄");
  const [params, update] = useUrlParams();
  const offset = useOffset();
  const targetType = params.get("target_type") ?? "";
  const action = params.get("action") ?? "";
  const values = Object.fromEntries(TEXT_FILTERS.map(([k]) => [k, params.get(k) ?? ""]));

  const f = {
    target_type: targetType || undefined,
    action: action || undefined,
    ...Object.fromEntries(
      Object.entries(values)
        .filter(([, v]) => v)
        .map(([k, v]) => [k, k === "from" || k === "to" ? new Date(`${v}T00:00:00+08:00`).toISOString() : v]),
    ),
    limit: LIMIT,
    offset,
  };
  const logs = useQuery({ queryKey: keys.admin.logs(f), queryFn: () => api.logs(f), placeholderData: keepPreviousData });

  return (
    <>
      <h1 className="page-title">管理紀錄</h1>
      <div className="filter-row">
        <SelectField label="對象" value={targetType} onChange={(e) => update({ target_type: e.target.value })}>
          <option value="">評價與留言</option>
          <option value="remark">評價</option>
          <option value="comment">留言</option>
        </SelectField>
        <SelectField label="動作" value={action} onChange={(e) => update({ action: e.target.value })}>
          <option value="">全部動作</option>
          {Object.entries(ACTIONS).map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </SelectField>
      </div>
      {/* 網址改變時（例如按上一頁）以 key 重新建立，輸入框跟著更新（UI-11） */}
      <TextFilters key={JSON.stringify(values)} values={values} onApply={(v) => update(v)} />
      <p className="caption">日期以台北時間計算。不記錄的動作：爬蟲自動建立站外評價、成績審核、停權與設為 Admin（BR-45）。</p>
      <Async query={logs} skeleton={<Skeleton lines={10} />}>
        {(data) =>
          data.items.length === 0 ? (
            <p className="empty mute">沒有符合條件的管理紀錄。</p>
          ) : (
            <>
              <div className="table-scroll" role="region" aria-label="管理紀錄">
                <table className="data-table data-table--text">
                  <thead>
                    <tr>
                      <th scope="col">時間</th>
                      <th scope="col">對象</th>
                      <th scope="col">動作</th>
                      <th scope="col">Admin</th>
                      <th scope="col">課程</th>
                      <th scope="col">原因</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((l) => (
                      <tr key={`${l.target_type}-${l.log_id}`}>
                        <td className="num">{formatDateTime(l.action_at)}</td>
                        <td>
                          <Link to={`/remarks/${l.remark.remark_id}`}>
                            {l.target_type === "remark" ? `${l.remark.kind === "internal" ? "站內" : "站外"}評價 ${l.remark.remark_id}` : `留言 ${l.comment_id}（評價 ${l.remark.remark_id}）`}
                          </Link>
                        </td>
                        <td>{ACTIONS[l.action] ?? l.action}</td>
                        <td className="user-text">{l.admin.username}</td>
                        <td>
                          <span className="mono">{l.remark.course_code}</span> {l.remark.course_name}
                        </td>
                        <td className="overflow-text">{l.reason ?? <span className="mute">—</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager offset={offset} limit={LIMIT} hasMore={data.has_more} />
            </>
          )
        }
      </Async>
    </>
  );
}
