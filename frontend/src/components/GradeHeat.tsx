// 歷年成績熱度：桌面是每學期一列的熱度表，手機是分段切換、一次一個學期（藍圖 3.0.15）。
// 每個班次顯示最新一份成績（BR-39）；比例的分階見 design/heat.ts。
import { useState } from "react";

import type { GradeKey, GradeReport, OfferingGrades } from "../api/types";
import { heatLevel, roundPct } from "../design/heat";
import { formatInstructors, formatInt, formatPct, formatTerm } from "../lib/format";

export const GRADE_COLUMNS: { key: GradeKey; label: string }[] = [
  { key: "a_plus", label: "A+" },
  { key: "a", label: "A" },
  { key: "a_minus", label: "A-" },
  { key: "b_plus", label: "B+" },
  { key: "b", label: "B" },
  { key: "b_minus", label: "B-" },
  { key: "c_plus", label: "C+" },
  { key: "c", label: "C" },
  { key: "c_minus", label: "C-" },
  { key: "f", label: "F" },
];

/** A 以上 = A+、A、A-；三者有任一項沒有資料時不計算。以各格的顯示值相加，和畫面上的數字一致 */
function aOrAbove(report: GradeReport): number | null {
  const parts = [report.pct.a_plus, report.pct.a, report.pct.a_minus];
  return parts.some((p) => p === null) ? null : roundPct(parts.reduce<number>((sum, p) => sum + roundPct(p ?? 0), 0));
}

function pctText(value: number | null): string {
  return value === null ? "—" : formatPct(value);
}

interface Row {
  key: number;
  term: string;
  teacher: string;
  report: GradeReport;
  aAbove: number | null;
}

function toRows(grades: OfferingGrades[]): Row[] {
  return grades
    .map((g) => ({ g, report: g.reports.find((r) => r.is_latest) ?? g.reports[0] }))
    .filter((x): x is { g: OfferingGrades; report: GradeReport } => x.report !== undefined)
    .sort((a, b) => b.g.offering.academic_year - a.g.offering.academic_year || b.g.offering.term - a.g.offering.term)
    .map(({ g, report }) => ({
      key: g.offering.offering_id,
      term: formatTerm(g.offering),
      teacher: formatInstructors(g.offering.instructors),
      report,
      aAbove: aOrAbove(report),
    }));
}

function HeatCell({ value, as: Tag }: { value: number | null; as: "td" | "span" }) {
  const level = heatLevel(value);
  return (
    <Tag className={`heat heat--${level}`}>
      {value === null ? (
        <>
          <span aria-hidden="true">—</span>
          <span className="visually-hidden">沒有資料</span>
        </>
      ) : (
        formatPct(value)
      )}
    </Tag>
  );
}

export function GradeHeat({ grades }: { grades: OfferingGrades[] }) {
  const rows = toRows(grades);
  const [selected, setSelected] = useState(0);
  if (rows.length === 0) return null;
  const current = rows[Math.min(selected, rows.length - 1)];
  const previous = rows[Math.min(selected, rows.length - 1) + 1];

  let trend = "";
  if (current.aAbove !== null && previous?.aAbove != null) {
    const diff = roundPct(current.aAbove - previous.aAbove);
    trend = diff === 0 ? "，與前一學期相同" : `，比前一學期${diff > 0 ? "多" : "少"} ${formatPct(Math.abs(diff))} 個百分點`;
  }
  const sizeText = current.report.class_size === null ? "人數未提供" : `${formatInt(current.report.class_size)} 人`;

  return (
    <div className="grade-heat">
      {/* 桌面：熱度表 */}
      <div className="grade-heat__table-wrap only-desktop">
        <table className="grade-table num">
          <caption className="visually-hidden">歷年成績分布，單位為百分比</caption>
          <thead>
            <tr>
              <th scope="col" className="grade-table__term">
                學期
              </th>
              {GRADE_COLUMNS.map((c) => (
                <th scope="col" key={c.key}>
                  {c.label}
                </th>
              ))}
              <th scope="col">A 以上</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <th scope="row" className="grade-table__term">
                  {r.term} {r.teacher}
                  <span className="mute">
                    ，{r.report.class_size === null ? "人數未提供" : `${formatInt(r.report.class_size)} 人`}
                  </span>
                </th>
                {GRADE_COLUMNS.map((c) => (
                  <HeatCell key={c.key} as="td" value={r.report.pct[c.key]} />
                ))}
                <td className="grade-table__total">{pctText(r.aAbove)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* 手機：分段切換 */}
      <div className="grade-heat__mobile only-mobile">
        <div className="segmented" role="group" aria-label="選擇學期">
          {rows.map((r, i) => (
            <button key={r.key} type="button" className="segmented__option" aria-pressed={i === selected} onClick={() => setSelected(i)}>
              <span className="segmented__term">{r.term}</span>
              <span className="segmented__teacher">{r.teacher}</span>
            </button>
          ))}
        </div>
        <div className="grade-heat__summary" aria-live="polite">
          <span className="mute">
            {current.teacher}，{sizeText}
            {trend}
          </span>
          <span className="grade-heat__total">
            <span className="mute">A 以上 </span>
            <b className="num">{current.aAbove === null ? "—" : `${formatPct(current.aAbove)}%`}</b>
          </span>
        </div>
        <dl className="heat-strip num">
          {GRADE_COLUMNS.map((c) => (
            <div key={c.key} className="heat-strip__item">
              <dt>{c.label}</dt>
              <dd>
                <HeatCell as="span" value={current.report.pct[c.key]} />
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}
