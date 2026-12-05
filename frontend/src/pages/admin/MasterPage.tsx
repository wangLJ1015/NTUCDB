// P-17 後臺：主檔維護。分頁：系所、教師、課程、開課班次（API-49～56、59、64～67）。
// 系所、教師、課程可刪除與恢復，班次可停開與恢復；不符合前提時顯示 409 的原因（BR-49）。
// 列表可切換「顯示已刪除」（API-07、08 的 include_deleted）；課程可立即重新生成 AI 摘要（API-59）。
import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/endpoints";
import { keys } from "../../api/keys";
import type { CourseDetail, DepartmentItem, InstructorItem, OfferingItem, Term } from "../../api/types";
import { Async, Skeleton } from "../../components/Async";
import { ConfirmAction } from "../../components/ConfirmAction";
import { FormDialog } from "../../components/FormDialog";
import { Checkbox, SelectField, TextField } from "../../components/forms";
import { Flag } from "../../components/ledger";
import { useUrlParams } from "../../components/Pager";
import { formatDateTime, formatInstructors, formatInt, formatOffering, TERM_LABEL } from "../../lib/format";
import { useDocumentTitle } from "../../lib/useDocumentTitle";
import { useAdminAction } from "./common";

const TABS = [
  ["departments", "系所"],
  ["instructors", "教師"],
  ["courses", "課程"],
  ["offerings", "開課班次"],
] as const;
type Tab = (typeof TABS)[number][0];

function useDepartments(includeDeleted: boolean) {
  const f = { include_deleted: includeDeleted };
  return useQuery({ queryKey: keys.departments.list(f), queryFn: () => api.departments(f) });
}

function DeptSelect({ value, onChange, error, allowEmpty }: { value: string; onChange: (v: string) => void; error?: string; allowEmpty?: boolean }) {
  const depts = useDepartments(false);
  return (
    <SelectField label="系所" value={value} onChange={(e) => onChange(e.target.value)} error={error}>
      <option value="">{allowEmpty ? "沒有所屬系所" : "請選擇"}</option>
      {depts.data?.items.map((d) => (
        <option key={d.dept_code} value={d.dept_code}>
          {d.dept_name}（{d.dept_code}）
        </option>
      ))}
    </SelectField>
  );
}

function StatusToggle({
  deleted,
  noun,
  deleteLabel = "刪除",
  restoreLabel = "恢復",
  onChange,
}: {
  deleted: boolean;
  noun: string;
  deleteLabel?: string;
  restoreLabel?: string;
  onChange: () => Promise<unknown>;
}) {
  return deleted ? (
    <ConfirmAction label={restoreLabel} title={`${restoreLabel}這個${noun}？`} onConfirm={onChange} />
  ) : (
    <ConfirmAction
      label={deleteLabel}
      title={`${deleteLabel}這個${noun}？`}
      description="只改狀態，不會刪除資料；之後可以恢復。不符合前提時會說明原因。"
      danger
      onConfirm={onChange}
    />
  );
}

// ── 系所 ──
function DepartmentsTab({ showDeleted }: { showDeleted: boolean }) {
  const depts = useDepartments(showDeleted);
  const act = useAdminAction([keys.departments.all]);
  const [form, setForm] = useState({ dept_code: "", dept_name: "", college_name: "" });
  return (
    <>
      <div className="section-head">
        <h2 className="section-title">系所</h2>
        <FormDialog
          label="新增系所"
          title="新增系所"
          submitLabel="新增系所"
          primary
          onOpen={() => setForm({ dept_code: "", dept_name: "", college_name: "" })}
          validate={() => (Object.values(form).some((v) => !v.trim()) ? "三個欄位都必填" : null)}
          onSubmit={() => act(() => api.createDepartment(form), "已新增系所")}
        >
          {(errors) => (
            <>
              <TextField label="系所代碼" value={form.dept_code} onChange={(e) => setForm({ ...form, dept_code: e.target.value })} error={errors.dept_code} />
              <TextField label="系所名稱" value={form.dept_name} onChange={(e) => setForm({ ...form, dept_name: e.target.value })} error={errors.dept_name} />
              <TextField label="學院" value={form.college_name} onChange={(e) => setForm({ ...form, college_name: e.target.value })} error={errors.college_name} />
            </>
          )}
        </FormDialog>
      </div>
      <Async query={depts} skeleton={<Skeleton lines={8} />}>
        {(data) => (
          <ul className="master-list">
            {data.items.map((d) => (
              <DepartmentRow key={d.dept_code} d={d} act={act} />
            ))}
          </ul>
        )}
      </Async>
    </>
  );
}

function DepartmentRow({ d, act }: { d: DepartmentItem; act: ReturnType<typeof useAdminAction> }) {
  const [form, setForm] = useState({ dept_name: d.dept_name, college_name: d.college_name });
  const deleted = d.status === "Deleted";
  return (
    <li className="master-row">
      <div className="master-row__main">
        <p>
          <span className="mono">{d.dept_code}</span> {d.dept_name} {deleted && <Flag>已刪除</Flag>}
        </p>
        <p className="caption">
          {d.college_name}・使用中的課程 {formatInt(d.course_count)} 門
        </p>
      </div>
      <div className="row-actions">
        <FormDialog
          label="修改"
          title={`修改系所 ${d.dept_code}`}
          submitLabel="儲存系所"
          disabled={deleted}
          onOpen={() => setForm({ dept_name: d.dept_name, college_name: d.college_name })}
          onSubmit={() => act(() => api.updateDepartment(d.dept_code, form), "已修改系所")}
        >
          {(errors) => (
            <>
              <TextField label="系所名稱" value={form.dept_name} onChange={(e) => setForm({ ...form, dept_name: e.target.value })} error={errors.dept_name} />
              <TextField label="學院" value={form.college_name} onChange={(e) => setForm({ ...form, college_name: e.target.value })} error={errors.college_name} />
              <p className="caption">修改系所名稱不會讓 AI 摘要失效；需要時到「課程」分頁逐課重新生成。</p>
            </>
          )}
        </FormDialog>
        <StatusToggle
          deleted={deleted}
          noun="系所"
          onChange={() => act(() => api.departmentStatus(d.dept_code, deleted ? "Active" : "Deleted"), deleted ? "已恢復系所" : "已刪除系所")}
        />
      </div>
    </li>
  );
}

// ── 教師 ──
function InstructorsTab({ showDeleted, q, setQ }: { showDeleted: boolean; q: string; setQ: (v: string) => void }) {
  const [draft, setDraft] = useState(q);
  const act = useAdminAction([keys.instructors.all]);
  const f = { q, include_deleted: showDeleted, limit: 50 };
  const list = useQuery({ queryKey: keys.instructors.search(f), queryFn: () => api.instructors(f), enabled: q !== "" });
  const [form, setForm] = useState({ instructor_name: "", dept_code: "" });
  return (
    <>
      <div className="section-head">
        <h2 className="section-title">教師</h2>
        <FormDialog
          label="新增教師"
          title="新增教師"
          submitLabel="新增教師"
          primary
          onOpen={() => setForm({ instructor_name: "", dept_code: "" })}
          validate={() => (!form.instructor_name.trim() ? "請填寫姓名" : null)}
          onSubmit={() => act(() => api.createInstructor({ instructor_name: form.instructor_name.trim(), dept_code: form.dept_code || null }), "已新增教師")}
        >
          {(errors) => (
            <>
              <TextField label="姓名" value={form.instructor_name} onChange={(e) => setForm({ ...form, instructor_name: e.target.value })} error={errors.instructor_name} />
              <DeptSelect value={form.dept_code} onChange={(v) => setForm({ ...form, dept_code: v })} error={errors.dept_code} allowEmpty />
            </>
          )}
        </FormDialog>
      </div>
      <form
        className="inline-form"
        onSubmit={(e) => {
          e.preventDefault();
          setQ(draft.trim());
        }}
      >
        <TextField label="教師姓名" value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" />
        <button type="submit" className="button-secondary">
          搜尋教師
        </button>
      </form>
      {!q ? (
        <p className="caption">輸入姓名搜尋教師（API-08 只提供搜尋，沒有完整列表）。</p>
      ) : (
        <Async query={list} skeleton={<Skeleton lines={5} />}>
          {(data) =>
            data.items.length === 0 ? (
              <p className="mute">找不到符合的教師。</p>
            ) : (
              <ul className="master-list">
                {data.items.map((i) => (
                  <InstructorRow key={i.instructor_id} i={i} act={act} />
                ))}
              </ul>
            )
          }
        </Async>
      )}
    </>
  );
}

function InstructorRow({ i, act }: { i: InstructorItem; act: ReturnType<typeof useAdminAction> }) {
  const [form, setForm] = useState({ instructor_name: i.instructor_name, dept_code: i.dept_code ?? "" });
  const deleted = i.status === "Deleted";
  return (
    <li className="master-row">
      <div className="master-row__main">
        <p>
          {i.instructor_name} {deleted && <Flag>已刪除</Flag>}
        </p>
        <p className="caption">
          代號 {i.instructor_id}・{i.dept_name ?? "沒有所屬系所"}・參與 {formatInt(i.offering_count)} 個班次
        </p>
      </div>
      <div className="row-actions">
        <FormDialog
          label="修改"
          title={`修改教師 ${i.instructor_name}`}
          submitLabel="儲存教師"
          disabled={deleted}
          onOpen={() => setForm({ instructor_name: i.instructor_name, dept_code: i.dept_code ?? "" })}
          onSubmit={() => act(() => api.updateInstructor(i.instructor_id, { instructor_name: form.instructor_name.trim(), dept_code: form.dept_code || null }), "已修改教師")}
        >
          {(errors) => (
            <>
              <TextField label="姓名" value={form.instructor_name} onChange={(e) => setForm({ ...form, instructor_name: e.target.value })} error={errors.instructor_name} />
              <DeptSelect value={form.dept_code} onChange={(v) => setForm({ ...form, dept_code: v })} error={errors.dept_code} allowEmpty />
            </>
          )}
        </FormDialog>
        <StatusToggle
          deleted={deleted}
          noun="教師"
          onChange={() => act(() => api.instructorStatus(i.instructor_id, deleted ? "Active" : "Deleted"), deleted ? "已恢復教師" : "已刪除教師")}
        />
      </div>
    </li>
  );
}

// ── 課程 ──
function CourseLookup({ q, setQ, label }: { q: string; setQ: (v: string) => void; label: string }) {
  const [draft, setDraft] = useState(q);
  return (
    <form
      className="inline-form"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        setQ(draft.trim().toUpperCase());
      }}
    >
      <TextField label="課號" value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" />
      <button type="submit" className="button-secondary">
        {label}
      </button>
    </form>
  );
}

function NewCourse() {
  const act = useAdminAction([keys.courses.all]);
  const blank = { course_code: "", course_identifier: "", course_name: "", credits: "3", dept_code: "" };
  const [form, setForm] = useState(blank);
  return (
    <FormDialog
      label="新增課程"
      title="新增課程"
      submitLabel="新增課程"
      primary
      onOpen={() => setForm(blank)}
      validate={() => (!form.course_code.trim() || !form.course_identifier.trim() || !form.course_name.trim() || !form.dept_code ? "請填寫所有欄位" : null)}
      onSubmit={() =>
        act(
          () =>
            api.createCourse({
              course_code: form.course_code.trim().toUpperCase(),
              course_identifier: form.course_identifier.trim(),
              course_name: form.course_name.trim(),
              credits: Number(form.credits),
              dept_code: form.dept_code,
            }),
          "已新增課程",
        )
      }
    >
      {(errors) => (
        <>
          <TextField label="課號" value={form.course_code} onChange={(e) => setForm({ ...form, course_code: e.target.value })} error={errors.course_code} />
          <TextField label="課程識別碼" value={form.course_identifier} onChange={(e) => setForm({ ...form, course_identifier: e.target.value })} error={errors.course_identifier} />
          <TextField label="課名" value={form.course_name} onChange={(e) => setForm({ ...form, course_name: e.target.value })} error={errors.course_name} />
          <TextField label="學分" type="number" min={0} inputMode="numeric" value={form.credits} onChange={(e) => setForm({ ...form, credits: e.target.value })} error={errors.credits} />
          <DeptSelect value={form.dept_code} onChange={(v) => setForm({ ...form, dept_code: v })} error={errors.dept_code} />
        </>
      )}
    </FormDialog>
  );
}

function CourseManage({ course }: { course: CourseDetail }) {
  const act = useAdminAction([keys.courses.all]);
  const [form, setForm] = useState({ course_name: course.course_name, credits: String(course.credits), dept_code: course.dept.dept_code });
  const deleted = course.status === "Deleted";
  return (
    <div className="master-row master-row--card">
      <div className="master-row__main">
        <p>
          <Link to={`/courses/${encodeURIComponent(course.course_code)}`}>
            <span className="mono">{course.course_code}</span> {course.course_name}
          </Link>{" "}
          {deleted && <Flag>已刪除</Flag>}
          {course.redirect_to && <Flag>已併入 {course.redirect_to}</Flag>}
        </p>
        <p className="caption">
          識別碼 <span className="mono">{course.course_identifier}</span>・{course.dept.dept_name}・{formatInt(course.credits)} 學分
        </p>
        <p className="caption">
          AI 摘要：{course.ai_summary ? `有（${formatDateTime(course.ai_summary_updated_at!)} 更新）` : "尚未產生或已失效，等待下一輪批次"}
        </p>
      </div>
      <div className="row-actions">
        <FormDialog
          label="修改課程"
          title={`修改課程 ${course.course_code}`}
          submitLabel="儲存課程"
          disabled={deleted}
          onOpen={() => setForm({ course_name: course.course_name, credits: String(course.credits), dept_code: course.dept.dept_code })}
          onSubmit={() => act(() => api.updateCourse(course.course_code, { course_name: form.course_name.trim(), credits: Number(form.credits), dept_code: form.dept_code }), "已修改課程")}
        >
          {(errors) => (
            <>
              <p className="caption">課號不能修改；課號改變時請用「課程整併」。修改課名、學分或系所會讓 AI 摘要失效，由下一輪批次重新生成。</p>
              <TextField label="課名" value={form.course_name} onChange={(e) => setForm({ ...form, course_name: e.target.value })} error={errors.course_name} />
              <TextField label="學分" type="number" min={0} inputMode="numeric" value={form.credits} onChange={(e) => setForm({ ...form, credits: e.target.value })} error={errors.credits} />
              <DeptSelect value={form.dept_code} onChange={(v) => setForm({ ...form, dept_code: v })} error={errors.dept_code} />
            </>
          )}
        </FormDialog>
        <ConfirmAction
          label="立即重新生成 AI 摘要"
          title="立即重新生成這門課的 AI 摘要？"
          description="在背景執行，完成後課程頁會自動更新。"
          disabled={deleted || Boolean(course.redirect_to)}
          onConfirm={() => act(() => api.regenerateSummary(course.course_code), "已排入 AI 摘要的生成")}
        />
        <StatusToggle
          deleted={deleted}
          noun="課程"
          onChange={() => act(() => api.courseStatus(course.course_code, deleted ? "Active" : "Deleted"), deleted ? "已恢復課程" : "已刪除課程")}
        />
      </div>
    </div>
  );
}

function CoursesTab({ q, setQ }: { q: string; setQ: (v: string) => void }) {
  const course = useQuery({ queryKey: keys.courses.detail(q), queryFn: () => api.course(q, { referrer: "other" }), enabled: q !== "" });
  return (
    <>
      <div className="section-head">
        <h2 className="section-title">課程</h2>
        <NewCourse />
      </div>
      <CourseLookup q={q} setQ={setQ} label="查詢課程" />
      {!q ? (
        <p className="caption">輸入課號查詢課程（已刪除的課程也查得到）。要找課號可以先用前臺的搜尋。</p>
      ) : (
        <Async query={course} skeleton={<Skeleton lines={4} />}>
          {(c) => <CourseManage course={c} />}
        </Async>
      )}
    </>
  );
}

// ── 開課班次 ──
type OfferingForm = {
  academic_year: string;
  term: string;
  serial_no: string;
  class_code: string;
  offering_course_name: string;
  schedule_text: string;
  location_text: string;
  instructor_ids: string;
};

function parseIds(text: string): number[] {
  return text
    .split(/[,，、\s]+/)
    .map((s) => Number(s))
    .filter((n) => Number.isInteger(n) && n > 0);
}

function OfferingFields({ form, setForm, errors, isNew }: { form: OfferingForm; setForm: (f: OfferingForm) => void; errors: Record<string, string>; isNew: boolean }) {
  const set = (k: keyof OfferingForm) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  return (
    <>
      <div className="filter-row">
        <TextField label="學年度" type="number" inputMode="numeric" value={form.academic_year} onChange={set("academic_year")} error={errors.academic_year} />
        <SelectField label="學期" value={form.term} onChange={set("term")} error={errors.term}>
          {([1, 2, 3] as Term[]).map((t) => (
            <option key={t} value={t}>
              {TERM_LABEL[t]}
            </option>
          ))}
        </SelectField>
      </div>
      <div className="filter-row">
        <TextField label="流水號" value={form.serial_no} onChange={set("serial_no")} error={errors.serial_no} />
        <TextField label="班別（單班留白）" value={form.class_code} onChange={set("class_code")} error={errors.class_code} />
      </div>
      <TextField
        label="當期課名"
        value={form.offering_course_name}
        onChange={set("offering_course_name")}
        error={errors.offering_course_name}
        hint={isNew ? "這門課在該學期還沒有課名時必填；已有時可以留白" : "修改後同一門課同學期的所有班次一起改（BR-09）；留白表示不改"}
      />
      <TextField label="上課時間" value={form.schedule_text} onChange={set("schedule_text")} error={errors.schedule_text} hint="例如：三 7–9" />
      <TextField label="上課地點" value={form.location_text} onChange={set("location_text")} error={errors.location_text} />
      <TextField label="教師代號" value={form.instructor_ids} onChange={set("instructor_ids")} error={errors.instructor_ids} hint="至少一位，多位以逗號分隔；代號可在「教師」分頁查詢" />
    </>
  );
}

function offeringBody(form: OfferingForm, isNew: boolean): Record<string, unknown> {
  return {
    academic_year: Number(form.academic_year),
    term: Number(form.term),
    serial_no: form.serial_no.trim(),
    class_code: form.class_code.trim() || null,
    ...(form.offering_course_name.trim() || isNew ? { offering_course_name: form.offering_course_name.trim() || undefined } : {}),
    schedule_text: form.schedule_text.trim() || null,
    location_text: form.location_text.trim() || null,
    instructor_ids: parseIds(form.instructor_ids),
  };
}

function OfferingRow({ o, courseCode }: { o: OfferingItem; courseCode: string }) {
  const act = useAdminAction([keys.courses.one(courseCode)]);
  const initial: OfferingForm = {
    academic_year: String(o.academic_year),
    term: String(o.term),
    serial_no: o.serial_no,
    class_code: o.class_code ?? "",
    offering_course_name: "",
    schedule_text: o.schedule_text ?? "",
    location_text: o.location_text ?? "",
    instructor_ids: o.instructors.map((i) => i.instructor_id).join(", "),
  };
  const [form, setForm] = useState(initial);
  const cancelled = o.status === "Cancelled";
  return (
    <li className="master-row">
      <div className="master-row__main">
        <p>
          {formatOffering(o)} {cancelled && <Flag>已停開</Flag>}
        </p>
        <p className="caption">
          代號 {o.offering_id}・流水號 {o.serial_no}・{o.offering_course_name}・{[o.schedule_text, o.location_text].filter(Boolean).join("・") || "沒有時間地點"}
        </p>
        <p className="caption">
          教師：{formatInstructors(o.instructors)}（代號 {o.instructors.map((i) => i.instructor_id).join("、")}）
        </p>
      </div>
      <div className="row-actions">
        <FormDialog
          label="修改"
          title={`修改班次 ${o.offering_id}`}
          submitLabel="儲存班次"
          disabled={cancelled}
          onOpen={() => setForm(initial)}
          validate={() => (parseIds(form.instructor_ids).length === 0 ? "至少要有一位教師" : null)}
          onSubmit={() => act(() => api.updateOffering(o.offering_id, offeringBody(form, false)), "已修改班次")}
        >
          {(errors) => <OfferingFields form={form} setForm={setForm} errors={errors} isNew={false} />}
        </FormDialog>
        <StatusToggle
          deleted={cancelled}
          noun="班次"
          deleteLabel="停開"
          onChange={() => act(() => api.offeringStatus(o.offering_id, cancelled ? "Active" : "Cancelled"), cancelled ? "已恢復班次" : "已停開班次")}
        />
      </div>
    </li>
  );
}

function OfferingsTab({ q, setQ }: { q: string; setQ: (v: string) => void }) {
  const offerings = useQuery({ queryKey: keys.courses.offerings(q), queryFn: () => api.courseOfferings(q), enabled: q !== "" });
  const act = useAdminAction([keys.courses.one(q)]);
  const blank: OfferingForm = { academic_year: "", term: "1", serial_no: "", class_code: "", offering_course_name: "", schedule_text: "", location_text: "", instructor_ids: "" };
  const [form, setForm] = useState(blank);
  return (
    <>
      <h2 className="section-title">開課班次</h2>
      <CourseLookup q={q} setQ={setQ} label="查詢班次" />
      {!q ? (
        <p className="caption">輸入課號，列出這門課的所有班次（含已停開）。</p>
      ) : (
        <>
          <div className="row-actions">
            <FormDialog
              label="新增班次"
              title={`為 ${q} 新增班次`}
              submitLabel="新增班次"
              primary
              onOpen={() => setForm(blank)}
              validate={() => (!form.academic_year || !form.serial_no.trim() ? "請填寫學年度與流水號" : parseIds(form.instructor_ids).length === 0 ? "至少要有一位教師" : null)}
              onSubmit={() => act(() => api.createOffering({ course_code: q, ...offeringBody(form, true) }), "已新增班次")}
            >
              {(errors) => <OfferingFields form={form} setForm={setForm} errors={errors} isNew />}
            </FormDialog>
          </div>
          <Async query={offerings} skeleton={<Skeleton lines={5} />}>
            {(data) =>
              data.items.length === 0 ? (
                <p className="mute">這門課沒有班次。</p>
              ) : (
                <ul className="master-list">
                  {data.items.map((o) => (
                    <OfferingRow key={o.offering_id} o={o} courseCode={q} />
                  ))}
                </ul>
              )
            }
          </Async>
        </>
      )}
    </>
  );
}

export function AdminMasterPage() {
  useDocumentTitle("主檔維護");
  const [params, update] = useUrlParams();
  const tabParam = params.get("tab");
  const tab: Tab = TABS.some(([k]) => k === tabParam) ? (tabParam as Tab) : "departments";
  const showDeleted = params.get("deleted") === "1";
  const q = params.get("q") ?? "";
  const setQ = (v: string) => update({ q: v });

  return (
    <>
      <h1 className="page-title">主檔維護</h1>
      <nav className="tabs tabs--sub" aria-label="主檔">
        {TABS.map(([key, label]) => (
          <Link key={key} to={`/admin/master?tab=${key}`} aria-current={tab === key ? "page" : undefined}>
            {label}
          </Link>
        ))}
      </nav>
      {(tab === "departments" || tab === "instructors") && (
        <Checkbox label="顯示已刪除" checked={showDeleted} onChange={(v) => update({ deleted: v ? "1" : null })} />
      )}
      <section className="tab-panel">
        {tab === "departments" && <DepartmentsTab showDeleted={showDeleted} />}
        {tab === "instructors" && <InstructorsTab key={q} showDeleted={showDeleted} q={q} setQ={setQ} />}
        {tab === "courses" && <CoursesTab key={q} q={q} setQ={setQ} />}
        {tab === "offerings" && <OfferingsTab key={q} q={q} setQ={setQ} />}
      </section>
    </>
  );
}
