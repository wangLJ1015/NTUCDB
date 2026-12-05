// 選班次（P-07、P-09、P-12 移動、P-13 建立站外評價）：依序選學期 → 課程或教師 → 班次（API-09、API-08）。
// 只列 Active 課程的 Active 班次（BR-59）。
import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";

import { api } from "../api/endpoints";
import { keys } from "../api/keys";
import type { AcademicTerm, OfferingLookupItem, Term } from "../api/types";
import { formatOffering, formatTerm, TERM_LABEL } from "../lib/format";
import { recentTerms } from "../lib/term";
import { useDebounced } from "../lib/useDebounced";
import { Async, Skeleton } from "./Async";
import { SelectField, TextField } from "./forms";

interface OfferingPickerProps {
  value: OfferingLookupItem | null;
  onChange: (o: OfferingLookupItem | null) => void;
  /** 預先帶入的課號（例如從課程頁的「發表評價」進來） */
  initialCourse?: string;
  error?: string;
  legend?: string;
}

export function OfferingPicker({ value, onChange, initialCourse = "", error, legend = "選擇班次" }: OfferingPickerProps) {
  const terms = recentTerms(8);
  const [term, setTerm] = useState<AcademicTerm>(terms[0]);
  const [mode, setMode] = useState<"course" | "instructor">("course");
  const [keyword, setKeyword] = useState(initialCourse);
  const [instructorQ, setInstructorQ] = useState("");
  const [instructorId, setInstructorId] = useState<number | null>(null);
  const resultsId = useId();
  const modeName = useId();

  const q = useDebounced(keyword.trim(), 300);
  const iq = useDebounced(instructorQ.trim(), 300);

  const instructors = useQuery({
    queryKey: keys.instructors.search({ q: iq, limit: 10 }),
    queryFn: () => api.instructors({ q: iq, limit: 10 }),
    enabled: mode === "instructor" && iq.length > 0,
  });

  const filters =
    mode === "course"
      ? { academic_year: term.academic_year, term: term.term, ...(/^[A-Za-z]+\d/.test(q) ? { course_code: q.toUpperCase() } : { q }) }
      : { academic_year: term.academic_year, term: term.term, instructor_id: instructorId ?? undefined };
  const ready = mode === "course" ? q.length > 0 : instructorId !== null;
  const offerings = useQuery({
    queryKey: keys.offeringsLookup(filters),
    queryFn: () => api.offeringsLookup({ ...filters, limit: 30 }),
    enabled: ready,
  });

  const termKey = `${term.academic_year}-${term.term}`;

  return (
    <fieldset className="picker" aria-describedby={error ? `${resultsId}-error` : undefined}>
      <legend className="picker__legend">{legend}</legend>
      <div className="picker__row">
        <SelectField
          label="1. 學期"
          value={termKey}
          onChange={(e) => {
            const [y, t] = e.target.value.split("-").map(Number);
            setTerm({ academic_year: y, term: t as Term });
            onChange(null);
          }}
        >
          {terms.map((t) => (
            <option key={`${t.academic_year}-${t.term}`} value={`${t.academic_year}-${t.term}`}>
              {t.academic_year} 學年度{TERM_LABEL[t.term]}（{formatTerm(t)}）
            </option>
          ))}
        </SelectField>
        <div className="field">
          <span className="field__label" id={`${modeName}-label`}>
            2. 用什麼找
          </span>
          <div className="segmented" role="radiogroup" aria-labelledby={`${modeName}-label`}>
            {(["course", "instructor"] as const).map((m) => (
              <label key={m} className="segmented__option">
                <input type="radio" name={modeName} checked={mode === m} onChange={() => setMode(m)} />
                <span>{m === "course" ? "課名或課號" : "教師"}</span>
              </label>
            ))}
          </div>
        </div>
      </div>

      {mode === "course" ? (
        <TextField label="課名或課號" value={keyword} onChange={(e) => setKeyword(e.target.value)} autoComplete="off" />
      ) : (
        <>
          <TextField label="教師姓名" value={instructorQ} onChange={(e) => setInstructorQ(e.target.value)} autoComplete="off" />
          {iq && (
            <Async query={instructors} skeleton={<Skeleton lines={2} />}>
              {(data) =>
                data.items.length === 0 ? (
                  <p className="caption">找不到這位教師。</p>
                ) : (
                  <ul className="picker__choices" aria-label="教師">
                    {data.items.map((i) => (
                      <li key={i.instructor_id}>
                        <label className="choice">
                          <input
                            type="radio"
                            name={`${modeName}-instructor`}
                            checked={instructorId === i.instructor_id}
                            onChange={() => setInstructorId(i.instructor_id)}
                          />
                          <span>
                            {i.instructor_name}
                            {i.dept_name && <span className="caption">（{i.dept_name}）</span>}
                          </span>
                        </label>
                      </li>
                    ))}
                  </ul>
                )
              }
            </Async>
          )}
        </>
      )}

      <div id={resultsId} className="picker__results" aria-live="polite">
        <p className="field__label">3. 班次</p>
        {!ready ? (
          <p className="caption">先輸入{mode === "course" ? "課名或課號" : "教師並選擇一位"}，這裡會列出該學期的班次。</p>
        ) : (
          <Async query={offerings} skeleton={<Skeleton lines={3} />}>
            {(data) =>
              data.items.length === 0 ? (
                <p className="caption">{formatTerm(term)} 沒有符合的班次。可以換一個學期，或改用教師搜尋。</p>
              ) : (
                <ul className="picker__choices" aria-label="班次">
                  {data.items.map((o) => (
                    <li key={o.offering_id}>
                      <label className="choice">
                        <input
                          type="radio"
                          name={`${modeName}-offering`}
                          checked={value?.offering_id === o.offering_id}
                          onChange={() => onChange(o)}
                        />
                        <span>
                          <span className="mono">{o.course_code}</span> {o.course_name}
                          <span className="caption choice__sub">
                            {formatOffering(o)}・流水號 <span className="mono">{o.serial_no}</span>
                          </span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              )
            }
          </Async>
        )}
        {error && (
          <p id={`${resultsId}-error`} className="field__error">
            {error}
          </p>
        )}
      </div>
    </fieldset>
  );
}
