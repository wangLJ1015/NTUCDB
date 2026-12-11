// 系所選擇：輸入文字即時篩選清單，再從清單選一個（ARIA 1.2 的 combobox 樣式）。
// 系所只有兩百多個，頁面已由 API-07 整份取得，篩選在前端完成，不另外呼叫 API。
// 選定的值仍是 dept_code；輸入的文字只用來篩選，沒有從清單選擇就離開時還原成目前選定的系所。
import { useEffect, useId, useState, type KeyboardEvent, type ReactNode } from "react";

import type { DepartmentItem } from "../api/types";
import { FieldShell } from "./forms";

const normalize = (s: string) => s.toLowerCase().replace(/臺/g, "台").replace(/\s+/g, "");

/** 依系所名稱、代碼或學院名稱篩選；名稱開頭相符的排在前面，其餘維持原本的順序 */
export function matchDepartments(items: DepartmentItem[], query: string): DepartmentItem[] {
  const q = normalize(query);
  if (!q) return items;
  const hits = items.filter((d) => [d.dept_name, d.dept_code, d.college_name].some((t) => normalize(t).includes(q)));
  const starts = hits.filter((d) => normalize(d.dept_name).startsWith(q));
  return [...starts, ...hits.filter((d) => !starts.includes(d))];
}

interface Option {
  code: string;
  name: string;
  detail?: string;
}

export function DeptCombobox({
  label,
  departments,
  value,
  onChange,
  emptyLabel,
  showCode = false,
  error,
  hint = "輸入系所名稱、代碼或學院，從清單選一個",
}: {
  label: string;
  departments: DepartmentItem[] | undefined;
  value: string;
  onChange: (code: string) => void;
  /** 不選系所時的選項文字（例如「全部系所」），同時當作輸入框的提示文字 */
  emptyLabel: string;
  showCode?: boolean;
  error?: string;
  hint?: ReactNode;
}) {
  const listId = useId();
  // query 為 null 表示沒有在輸入，輸入框顯示目前選定的系所
  const [query, setQuery] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);

  const items = departments ?? [];
  const selected = items.find((d) => d.dept_code === value);
  const selectedText = selected ? (showCode ? `${selected.dept_name}（${selected.dept_code}）` : selected.dept_name) : value;

  // 兩百多筆的字串比對，每次渲染重算即可
  const matched: Option[] = matchDepartments(items, query ?? "").map((d) => ({
    code: d.dept_code,
    name: d.dept_name,
    detail: showCode ? `${d.college_name}・${d.dept_code}` : d.college_name,
  }));
  const options: Option[] = query ? matched : [{ code: "", name: emptyLabel }, ...matched];

  const optionId = (i: number) => `${listId}-${i}`;

  useEffect(() => {
    if (open) document.getElementById(`${listId}-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [open, active, listId]);

  const close = () => {
    setOpen(false);
    setQuery(null);
  };
  const choose = (code: string) => {
    if (code !== value) onChange(code);
    close();
  };
  const openAt = (index: number) => {
    setOpen(true);
    setActive(Math.max(0, Math.min(index, options.length - 1)));
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      openAt(open ? active + 1 : Math.max(0, options.findIndex((o) => o.code === value)));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (open) openAt(active - 1);
    } else if (e.key === "Enter") {
      if (open && options[active]) {
        e.preventDefault();
        choose(options[active].code);
      }
    } else if (e.key === "Escape") {
      if (open || query !== null) {
        e.preventDefault();
        close();
      }
    }
  };

  return (
    <FieldShell label={label} error={error} hint={hint} className="combobox">
      {({ id, describedBy, invalid }) => (
        <>
          <input
            id={id}
            type="text"
            role="combobox"
            aria-expanded={open}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={open && options[active] ? optionId(active) : undefined}
            aria-describedby={describedBy}
            aria-invalid={invalid || undefined}
            autoComplete="off"
            enterKeyHint="done"
            placeholder={emptyLabel}
            value={query ?? (value ? selectedText : "")}
            // 取得焦點時全選，直接打字就取代目前的系所名稱
            onFocus={(e) => e.target.select()}
            onChange={(e) => {
              // 選定後焦點還在輸入框、接著打字時，文字會接在系所名稱後面；只取新打的部分當篩選
              const v = e.target.value;
              const shown = value ? selectedText : "";
              setQuery(query === null && shown && v.startsWith(shown) ? v.slice(shown.length) : v);
              setOpen(true);
              setActive(0);
            }}
            onClick={() => (open ? undefined : openAt(Math.max(0, options.findIndex((o) => o.code === value))))}
            onKeyDown={onKeyDown}
            onBlur={close}
          />
          <div id={listId} role="listbox" aria-label={label} className="combobox__list" hidden={!open}>
            {open &&
              (options.length === 0 ? (
                <p className="combobox__empty caption">找不到符合的系所</p>
              ) : (
                options.map((o, i) => (
                  <div
                    key={o.code || "__empty"}
                    id={optionId(i)}
                    role="option"
                    tabIndex={-1}
                    aria-selected={o.code === value}
                    className={i === active ? "combobox__option combobox__option--active" : "combobox__option"}
                    // mousedown 時就選定並阻止預設行為，輸入框不會先失去焦點而把清單關掉
                    onMouseDown={(e) => {
                      e.preventDefault();
                      choose(o.code);
                    }}
                  >
                    <span>{o.name}</span>
                    {o.detail && <span className="caption mute">{o.detail}</span>}
                  </div>
                ))
              ))}
          </div>
        </>
      )}
    </FieldShell>
  );
}
