// 歷年成績分布（3.0.16）：每列一個學期，只列數字，不上色、不畫圖。
// 桌面是一張表；手機是一列共用的等第標頭，每個學期兩行（學期、教師、人數、A 以上、及格／十個數字）。
// 每個班次預設顯示最新一份成績，可由 choice 指定其他份，不合併計算（BR-39）。
import type { GradeKey, GradeReport, OfferingGrades } from "../api/types";
import { formatClass, formatInstructors, formatInt, formatPct, formatTerm } from "../lib/format";
import { aOrAbove, passRate } from "../lib/pct";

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

interface Row {
  key: number;
  term: string;
  teacher: string;
  classSize: number | null;
  report: GradeReport;
  aAbove: number | null;
  pass: number | null;
}

/** choice：班次 → 要顯示的那一份成績（BR-39 可切換其他份）；沒有指定時顯示最新一份 */
function toRows(grades: OfferingGrades[], choice: Record<number, number>): Row[] {
  return grades
    .map((g) => ({
      g,
      report: g.reports.find((r) => r.report_id === choice[g.offering.offering_id]) ?? g.reports.find((r) => r.is_latest) ?? g.reports[0],
    }))
    .filter((x): x is { g: OfferingGrades; report: GradeReport } => x.report !== undefined)
    .sort((a, b) => b.g.offering.academic_year - a.g.offering.academic_year || b.g.offering.term - a.g.offering.term)
    .map(({ g, report }) => ({
      key: g.offering.offering_id,
      term: [formatTerm(g.offering), formatClass(g.offering.class_code)].filter(Boolean).join(" "),
      teacher: formatInstructors(g.offering.instructors),
      classSize: report.class_size,
      report,
      aAbove: aOrAbove(report.pct.a_plus, report.pct.a, report.pct.a_minus),
      pass: passRate(report.pct.f),
    }));
}

/** 「—」表示來源沒有提供；報讀時念出文字 */
function Pct({ value, suffix = "" }: { value: number | null; suffix?: string }) {
  if (value === null) {
    return (
      <>
        <span aria-hidden="true">—</span>
        <span className="visually-hidden">沒有提供</span>
      </>
    );
  }
  return (
    <>
      {formatPct(value)}
      {suffix}
    </>
  );
}

function teacherLine(r: Row): string {
  return r.classSize === null ? r.teacher : `${r.teacher}・${formatInt(r.classSize)} 人`;
}

export function GradeTable({ grades, choice = {} }: { grades: OfferingGrades[]; choice?: Record<number, number> }) {
  const rows = toRows(grades, choice);
  if (rows.length === 0) return null;

  return (
    <div className="grade-table-wrap">
      {/* 桌面：一張表 */}
      <table className="grade-table num only-desktop">
        <caption className="visually-hidden">歷年成績分布，單位為百分比</caption>
        <thead>
          <tr>
            <th scope="col" className="grade-table__who">
              學期、教師
            </th>
            {GRADE_COLUMNS.map((c) => (
              <th scope="col" key={c.key}>
                {c.label}
              </th>
            ))}
            <th scope="col" className="grade-table__sumcol">
              A 以上
            </th>
            <th scope="col" className="grade-table__sumcol">
              及格
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row" className="grade-table__who">
                <span className="grade-term">{r.term}</span>
                <span className="grade-teacher">{teacherLine(r)}</span>
              </th>
              {GRADE_COLUMNS.map((c) => (
                <td key={c.key} className={r.report.pct[c.key] === null ? "is-missing" : undefined}>
                  <Pct value={r.report.pct[c.key]} />
                </td>
              ))}
              <td className={r.aAbove === null ? "grade-table__a is-missing" : "grade-table__a"}>
                <Pct value={r.aAbove} suffix="%" />
              </td>
              <td className={r.pass === null ? "grade-table__pass is-missing" : "grade-table__pass"}>
                <Pct value={r.pass} suffix="%" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {/* 手機：共用的等第標頭，每個學期兩行 */}
      <div className="grade-list only-mobile">
        <div className="grade-strip grade-strip--head" aria-hidden="true">
          {GRADE_COLUMNS.map((c) => (
            <span key={c.key}>{c.label}</span>
          ))}
        </div>
        <ol>
          {rows.map((r) => (
            <li key={r.key} className="grade-list__item">
              <p className="grade-list__head">
                <span className="grade-list__who">
                  <span className="grade-term">{r.term}</span>
                  <span className="grade-teacher">{teacherLine(r)}</span>
                </span>
                <span className="grade-list__sums num">
                  <span className={r.aAbove === null ? "grade-sum is-missing" : "grade-sum grade-sum--a"}>
                    <span className="grade-sum__label">A 以上</span>
                    <Pct value={r.aAbove} suffix="%" />
                  </span>
                  <span className={r.pass === null ? "grade-sum is-missing" : "grade-sum"}>
                    <span className="grade-sum__label">及格</span>
                    <Pct value={r.pass} suffix="%" />
                  </span>
                </span>
              </p>
              <dl className="grade-strip num">
                {GRADE_COLUMNS.map((c) => (
                  <div key={c.key} className={r.report.pct[c.key] === null ? "is-missing" : undefined}>
                    <dt className="visually-hidden">{c.label}</dt>
                    <dd>
                      <Pct value={r.report.pct[c.key]} />
                    </dd>
                  </div>
                ))}
              </dl>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
