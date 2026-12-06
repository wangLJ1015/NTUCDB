// 每個 API 一個函式，路徑與參數依 docs/spec/api_spec.md。元件不直接組路徑。
import { apiFetch, toQuery, type QueryValue } from "./client";
import type {
  ActivityItem,
  ActivityType,
  AdminGradeItem,
  AdminRemarkItem,
  AnalyticsId,
  AnalyticsResult,
  ArticleItem,
  BookmarkItem,
  CourseDetail,
  CourseSearchPage,
  DepartmentItem,
  GradePct,
  GradeReportStatus,
  InstructorItem,
  LinkStatus,
  LogItem,
  LoginResponse,
  MasterStatus,
  MeResponse,
  MergePreview,
  MergeResult,
  OfferingGrades,
  OfferingItem,
  OfferingLookupItem,
  OfferingStatus,
  Page,
  Platform,
  RemarkDetail,
  RemarkInput,
  RemarkItem,
  RemarkKind,
  RemarkSort,
  RemarkStatus,
  RemarkWriteResult,
  Term,
} from "./types";

type Params = Record<string, QueryValue>;
const post = <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: "POST", body: body ?? {} });
const put = <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: "PUT", body: body ?? {} });
const patch = <T>(path: string, body: unknown) => apiFetch<T>(path, { method: "PATCH", body });
const del = <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: "DELETE", body });
const enc = encodeURIComponent;

// ── 帳號 ──
export const api = {
  register: (body: { username: string; email: string; password: string }) =>
    post<{ user_id: number; username: string }>("/auth/register", body), // API-01
  login: (body: { login: string; password: string }) => post<LoginResponse>("/auth/login", body), // API-02
  logout: () => post<null>("/auth/logout"), // API-03
  me: () => apiFetch<MeResponse>("/auth/me"), // API-04
  changePassword: (body: { current_password: string; new_password: string }) => put<null>("/me/password", body), // API-05
  deleteAccount: (body: { password: string }) => del<null>("/me", body), // API-06

  // ── 主檔與搜尋 ──
  departments: (p: { include_deleted?: boolean } = {}) =>
    apiFetch<{ items: DepartmentItem[] }>(`/departments${toQuery(p)}`), // API-07
  instructors: (p: { q: string; dept_code?: string; include_deleted?: boolean; limit?: number }) =>
    apiFetch<{ items: InstructorItem[] }>(`/instructors${toQuery(p)}`), // API-08
  offeringsLookup: (p: { academic_year: number; term: Term; course_code?: string; instructor_id?: number; q?: string; limit?: number }) =>
    apiFetch<{ items: OfferingLookupItem[] }>(`/offerings${toQuery(p)}`), // API-09
  searchCourses: (p: Params) => apiFetch<CourseSearchPage>(`/courses${toQuery(p)}`), // API-10

  // ── 課程頁 ──
  course: (code: string, p: { referrer?: string; search_event_id?: string | null } = {}) =>
    apiFetch<CourseDetail>(`/courses/${enc(code)}${toQuery(p)}`), // API-11
  courseOfferings: (code: string) => apiFetch<{ items: OfferingItem[] }>(`/courses/${enc(code)}/offerings`), // API-12
  courseRemarks: (
    code: string,
    p: { kind?: RemarkKind; offering_id?: number; instructor_id?: number; tag?: string; sort?: RemarkSort; limit?: number; offset?: number },
  ) => apiFetch<Page<RemarkItem>>(`/courses/${enc(code)}/remarks${toQuery(p)}`), // API-13
  courseGrades: (code: string) => apiFetch<{ items: OfferingGrades[] }>(`/courses/${enc(code)}/grades`), // API-14
  remark: (id: number) => apiFetch<RemarkDetail>(`/remarks/${id}`), // API-15

  // ── 評價與互動 ──
  createRemark: (body: RemarkInput & { offering_id: number }) => post<RemarkWriteResult>("/remarks", body), // API-16
  updateRemark: (id: number, body: Partial<RemarkInput> & { expected_updated_at: string }) =>
    patch<RemarkWriteResult>(`/remarks/${id}`, body), // API-17
  withdrawRemark: (id: number) => del<null>(`/remarks/${id}`), // API-18
  like: (id: number) => put<{ remark_id: number; liked: boolean }>(`/remarks/${id}/like`), // API-19
  unlike: (id: number) => del<{ remark_id: number; liked: boolean }>(`/remarks/${id}/like`), // API-20
  bookmark: (id: number) => put<{ remark_id: number; bookmarked: boolean }>(`/remarks/${id}/bookmark`), // API-21
  unbookmark: (id: number) => del<{ remark_id: number; bookmarked: boolean }>(`/remarks/${id}/bookmark`), // API-22
  comment: (id: number, content: string) => post<{ comment_id: number; created_at: string }>(`/remarks/${id}/comments`, { content }), // API-23
  editComment: (id: number, content: string) => patch<{ comment_id: number; updated_at: string }>(`/comments/${id}`, { content }), // API-24
  deleteComment: (id: number) => del<null>(`/comments/${id}`), // API-25
  submitGrade: (body: { offering_id: number; class_size: number | null; pct: GradePct }) =>
    post<{ report_id: number; status: GradeReportStatus }>("/grade-reports", body), // API-26

  // ── 我的頁面 ──
  activity: (p: { type?: ActivityType; limit?: number; offset?: number }) => apiFetch<Page<ActivityItem>>(`/me/activity${toQuery(p)}`), // API-27
  bookmarks: (p: { limit?: number; offset?: number }) => apiFetch<Page<BookmarkItem>>(`/me/bookmarks${toQuery(p)}`), // API-28

  // ── 評價管理 ──
  adminRemarks: (p: { status?: RemarkStatus; kind?: RemarkKind; course_code?: string; limit?: number; offset?: number }) =>
    apiFetch<Page<AdminRemarkItem>>(`/admin/remarks${toQuery(p)}`), // API-29
  approve: (id: number, body: { expected_updated_at: string; reason?: string }) =>
    post<{ remark_id: number; status: RemarkStatus }>(`/admin/remarks/${id}/approve`, body), // API-30
  reject: (id: number, body: { expected_updated_at: string; reason: string }) =>
    post<{ remark_id: number; status: RemarkStatus }>(`/admin/remarks/${id}/reject`, body), // API-31
  hide: (id: number, reason: string) => post<{ remark_id: number; status: RemarkStatus }>(`/admin/remarks/${id}/hide`, { reason }), // API-32
  restore: (id: number, reason?: string) => post<{ remark_id: number; status: RemarkStatus }>(`/admin/remarks/${id}/restore`, { reason }), // API-33
  adminDelete: (id: number, reason: string) => post<{ remark_id: number; status: RemarkStatus }>(`/admin/remarks/${id}/delete`, { reason }), // API-34
  move: (id: number, body: { target_offering_id: number; reason: string }) =>
    post<{ remark_id: number; offering_id: number; updated_at: string }>(`/admin/remarks/${id}/move`, body), // API-35
  editScores: (id: number, body: { quality: number; coolness: number; sweetness: number; substance: number; reason?: string }) =>
    put<{ remark_id: number; updated_at: string }>(`/admin/remarks/${id}/scores`, body), // API-36
  editTags: (id: number, body: { tags: string[]; reason?: string }) =>
    put<{ remark_id: number; tags: string[]; updated_at: string }>(`/admin/remarks/${id}/tags`, body), // API-37
  hideComment: (id: number, reason: string) => post<{ comment_id: number; status: string }>(`/admin/comments/${id}/hide`, { reason }), // API-38
  restoreComment: (id: number, reason?: string) => post<{ comment_id: number; status: string }>(`/admin/comments/${id}/restore`, { reason }), // API-63

  // ── 站外文章 ──
  articles: (p: { pending_only?: boolean; status?: LinkStatus; platform?: Platform; is_multi_course?: boolean; q?: string; limit?: number; offset?: number }) =>
    apiFetch<Page<ArticleItem>>(`/admin/articles${toQuery(p)}`), // API-39
  addArticle: (body: { platform: Platform; url: string; title: string; posted_at?: string | null; is_multi_course: boolean }) =>
    post<{ article_id: number; url: string }>("/admin/articles", body), // API-40
  articleStatus: (id: number, body: { status: LinkStatus; reason?: string }) =>
    put<{ article_id: number; status: LinkStatus; hidden_remark_ids: number[] }>(`/admin/articles/${id}/status`, body), // API-41
  articleReview: (
    id: number,
    body: { offering_id: number; quality: number; coolness: number; sweetness: number; substance: number; tags: string[]; reason?: string },
  ) => post<{ remark_id: number; status: RemarkStatus }>(`/admin/articles/${id}/reviews`, body), // API-42

  // ── 成績審核 ──
  adminGrades: (p: { status?: GradeReportStatus; course_code?: string; limit?: number; offset?: number }) =>
    apiFetch<Page<AdminGradeItem>>(`/admin/grade-reports${toQuery(p)}`), // API-43
  approveGrade: (id: number) => post<{ report_id: number; status: GradeReportStatus }>(`/admin/grade-reports/${id}/approve`), // API-44
  // expected_status 是畫面上顯示的狀態：Pending 為退回、Published 為下架；狀態已改變時回 409（藍圖 3.0.24 J17-1）
  rejectGrade: (id: number, expected_status: "Pending" | "Published", reason?: string) =>
    post<{ report_id: number; status: GradeReportStatus }>(`/admin/grade-reports/${id}/reject`, { expected_status, reason }), // API-45

  // ── 管理紀錄、整併 ──
  logs: (p: Params) => apiFetch<Page<LogItem>>(`/admin/logs${toQuery(p)}`), // API-46
  mergePreview: (from: string, into: string) => apiFetch<MergePreview>(`/admin/courses/${enc(from)}/merge-preview${toQuery({ into })}`), // API-47
  merge: (from: string, body: { into: string; reason: string }) => post<MergeResult>(`/admin/courses/${enc(from)}/merge`, body), // API-48

  // ── 主檔維護 ──
  createDepartment: (body: { dept_code: string; dept_name: string; college_name: string }) => post<{ dept_code: string }>("/admin/departments", body), // API-49
  updateDepartment: (code: string, body: { dept_name?: string; college_name?: string }) => patch<{ dept_code: string }>(`/admin/departments/${enc(code)}`, body), // API-50
  createInstructor: (body: { instructor_name: string; dept_code: string | null }) => post<{ instructor_id: number }>("/admin/instructors", body), // API-51
  updateInstructor: (id: number, body: { instructor_name?: string; dept_code?: string | null }) => patch<{ instructor_id: number }>(`/admin/instructors/${id}`, body), // API-52
  createCourse: (body: { course_code: string; course_identifier: string; course_name: string; credits: number; dept_code: string }) =>
    post<{ course_code: string }>("/admin/courses", body), // API-53
  updateCourse: (code: string, body: { course_name?: string; credits?: number; dept_code?: string }) => patch<{ course_code: string }>(`/admin/courses/${enc(code)}`, body), // API-54
  createOffering: (body: Record<string, unknown>) => post<{ offering_id: number }>("/admin/offerings", body), // API-55
  updateOffering: (id: number, body: Record<string, unknown>) => patch<{ offering_id: number }>(`/admin/offerings/${id}`, body), // API-56
  departmentStatus: (code: string, status: MasterStatus) => put<{ dept_code: string; status: MasterStatus }>(`/admin/departments/${enc(code)}/status`, { status }), // API-64
  instructorStatus: (id: number, status: MasterStatus) => put<{ instructor_id: number; status: MasterStatus }>(`/admin/instructors/${id}/status`, { status }), // API-65
  courseStatus: (code: string, status: MasterStatus) => put<{ course_code: string; status: MasterStatus }>(`/admin/courses/${enc(code)}/status`, { status }), // API-66
  offeringStatus: (id: number, status: OfferingStatus) => put<{ offering_id: number; status: OfferingStatus }>(`/admin/offerings/${id}/status`, { status }), // API-67

  // ── 帳號管理、摘要、分析 ──
  userStatus: (username: string, status: "Active" | "Suspended") =>
    put<{ user_id: number; username: string; account_status: string }>(`/admin/users/${enc(username)}/status`, { status }), // API-57
  makeAdmin: (username: string) => post<{ user_id: number; admin_id: number }>(`/admin/users/${enc(username)}/admin`), // API-58
  regenerateSummary: (code: string) => post<{ course_code: string; queued: boolean }>(`/admin/courses/${enc(code)}/ai-summary`), // API-59
  analytics: (id: AnalyticsId, p: Params) => apiFetch<AnalyticsResult>(`/admin/analytics/${id}${toQuery(p)}`), // API-60
};
