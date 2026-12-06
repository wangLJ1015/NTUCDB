// 前端內建的模擬後端：依 docs/spec/api_spec.md 的路徑、權限、錯誤碼與回應格式回應，
// 讓 P8 在沒有後端與組員查詢時也能走完主要流程（pages.md 4.1）。資料放在記憶體，重新整理後還原；
// 登入狀態放在 sessionStorage，重新整理後仍保持登入。
//
// 測試用的開關（localStorage）：
// - ntucdb_mock_pending：逗號分隔的查詢代號（例如 U04,B04），對應的 API 回 501，用來檢查 QueryPending。
// - ntucdb_mock_delay：每個請求的延遲毫秒數（預設 120），用來檢查讀取提示與骨架。
// - ntucdb_mock_events：設為 off 時不發出同步事件，模擬 SSE 斷線，用來檢查沒有事件時的畫面更新。
import type {
  AcademicTerm,
  ActivityItem,
  AdminGradeItem,
  AdminRemarkItem,
  AnalyticsId,
  ArticleItem,
  CommentItem,
  CourseDetail,
  CourseSearchItem,
  CurrentUser,
  GradeKey,
  GradePct,
  InstructorItem,
  LogItem,
  MergeCounts,
  OfferingBrief,
  OfferingGrades,
  OfferingItem,
  RemarkDetail,
  RemarkItem,
  ScoreAverages,
  ServerEvent,
  Term,
} from "../api/types";
import { createSeed, MOCK_CURRENT, type MCourse, type MOffering, type MRemark, type MUser, type MockDb } from "./seed";

let db: MockDb = createSeed();

/** 測試用：還原種子資料 */
export function resetMockDb(): void {
  db = createSeed();
}

// ── 事件（API-61 的模擬） ───────────────────────────────────────────

const subscribers = new Set<(e: ServerEvent) => void>();
export function subscribeMockEvents(fn: (e: ServerEvent) => void): () => void {
  subscribers.add(fn);
  return () => subscribers.delete(fn);
}
function emit(...events: ServerEvent[]) {
  if (storage("local")?.getItem("ntucdb_mock_events") === "off") return;
  // 交易提交後才廣播：回應送出後再通知
  setTimeout(() => events.forEach((e) => subscribers.forEach((fn) => fn(e))), 0);
}

// ── 共用工具 ─────────────────────────────────────────────────────────

class HttpError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: { field: string; message: string }[] = [],
    readonly queryId: string | null = null,
  ) {
    super(message);
  }
}
const notFound = (message = "找不到資源") => new HttpError(404, "not_found", message);
const invalid = (field: string, message: string) => new HttpError(422, "validation_error", message, [{ field, message }]);
const conflict = (code: string, message: string, details: { field: string; message: string }[] = []) => new HttpError(409, code, message, details);
const forbidden = () => new HttpError(403, "forbidden", "沒有權限");

const now = () => new Date().toISOString();
const SESSION_KEY = "ntucdb_mock_session";

function storage(kind: "local" | "session"): Storage | null {
  try {
    return kind === "local" ? window.localStorage : window.sessionStorage;
  } catch {
    return null;
  }
}

function pendingQueries(): Set<string> {
  const raw = storage("local")?.getItem("ntucdb_mock_pending") ?? "";
  return new Set(raw.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean));
}

function requireQuery(...ids: string[]) {
  const pending = pendingQueries();
  for (const id of ids) {
    if (pending.has(id)) throw new HttpError(501, "query_not_implemented", `查詢 ${id} 尚未完成`, [], id);
  }
}

function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

function termOrder(a: AcademicTerm, b: AcademicTerm): number {
  return a.academic_year - b.academic_year || a.term - b.term;
}

// ── 身分（A02 的模擬） ──────────────────────────────────────────────

interface Viewer {
  user: MUser | null;
}

function sessionUser(): MUser | null {
  const id = Number(storage("session")?.getItem(SESSION_KEY) ?? 0);
  return db.users.find((u) => u.user_id === id) ?? null;
}

function viewerFor(level: "guest" | "user" | "admin"): Viewer {
  const user = sessionUser();
  if (level === "guest") {
    // 公開端點：無效或停權的登入以訪客身分處理（api_spec 1.2）
    return { user: user && user.status === "Active" ? user : null };
  }
  if (pendingQueries().has("A02")) throw new HttpError(501, "query_not_implemented", "查詢 A02 尚未完成", [], "A02");
  if (!user || user.status === "Deleted") {
    storage("session")?.removeItem(SESSION_KEY);
    throw new HttpError(401, "unauthenticated", "請先登入");
  }
  if (user.status === "Suspended") throw new HttpError(403, "account_suspended", "帳號已停權");
  if (level === "admin" && user.admin_id === null) throw forbidden();
  return { user };
}

function toCurrentUser(u: MUser): CurrentUser {
  return {
    user_id: u.user_id,
    username: u.username,
    email: u.email,
    account_status: u.status,
    is_admin: u.admin_id !== null,
    admin_id: u.admin_id,
    created_at: u.created_at,
  };
}

// ── 物件轉換 ─────────────────────────────────────────────────────────

function offeringById(id: number): MOffering {
  const o = db.offerings.find((x) => x.offering_id === id);
  if (!o) throw notFound("找不到班次");
  return o;
}

function brief(o: MOffering): OfferingBrief {
  return {
    offering_id: o.offering_id,
    academic_year: o.academic_year,
    term: o.term,
    serial_no: o.serial_no,
    class_code: o.class_code,
    offering_course_name: o.offering_course_name,
    instructors: o.instructor_ids.map((id) => {
      const i = db.instructors.find((x) => x.instructor_id === id)!;
      return { instructor_id: i.instructor_id, instructor_name: i.instructor_name };
    }),
  };
}

function courseOf(code: string): MCourse | undefined {
  return db.courses.find((c) => c.course_code === code);
}

function finalCode(code: string): string {
  let c = courseOf(code);
  const seen = new Set<string>();
  while (c?.merged_into && !seen.has(c.course_code)) {
    seen.add(c.course_code);
    c = courseOf(c.merged_into);
  }
  return c?.course_code ?? code;
}

function remarkCourse(r: MRemark): MCourse {
  return courseOf(offeringById(r.offering_id).course_code)!;
}

function avgScore(r: MRemark): number {
  return round2((r.quality + r.coolness + r.sweetness + r.substance) / 4);
}

function authorDisplay(r: MRemark): string | null {
  if (r.kind === "external") return null;
  if (r.is_anonymous) return "匿名";
  const u = db.users.find((x) => x.user_id === r.author_id);
  if (!u || u.status === "Deleted") return "已刪除的使用者";
  return u.username;
}

function remarkItem(r: MRemark, viewer: Viewer): RemarkItem {
  const o = offeringById(r.offering_id);
  const c = courseOf(o.course_code)!;
  const a = r.article_id === null ? null : db.articles.find((x) => x.article_id === r.article_id)!;
  const uid = viewer.user?.user_id;
  return {
    remark_id: r.remark_id,
    kind: r.kind,
    course_code: c.course_code,
    course_name: c.course_name,
    offering: brief(o),
    scores: { quality: r.quality, coolness: r.coolness, sweetness: r.sweetness, substance: r.substance, avg_score: avgScore(r) },
    score_source: r.score_source,
    is_ai_generated: r.score_source === "AI",
    tags: [...r.tags].sort(),
    like_count: r.likes.size,
    comment_count: db.comments.filter((x) => x.remark_id === r.remark_id && x.status === "Visible").length,
    liked_by_me: uid !== undefined && r.likes.has(uid),
    bookmarked_by_me: uid !== undefined && r.bookmarks.has(uid),
    published_at: r.published_at,
    updated_at: r.updated_at,
    author_display: authorDisplay(r),
    is_mine: uid !== undefined && r.kind === "internal" && r.author_id === uid,
    content: r.kind === "internal" ? r.content : null,
    article: a && {
      article_id: a.article_id,
      platform: a.platform,
      title: a.title,
      url: a.url,
      posted_at: a.posted_at,
      link_status: a.status,
    },
  };
}

function publishedRemarksOfCourse(code: string): MRemark[] {
  const offeringIds = new Set(db.offerings.filter((o) => o.course_code === code).map((o) => o.offering_id));
  return db.remarks.filter((r) => r.status === "Published" && offeringIds.has(r.offering_id));
}

function averages(list: MRemark[]): ScoreAverages {
  if (list.length === 0) return { quality: null, coolness: null, sweetness: null, substance: null, avg_score: null };
  const mean = (f: (r: MRemark) => number) => round2(list.reduce((s, r) => s + f(r), 0) / list.length);
  return {
    quality: mean((r) => r.quality),
    coolness: mean((r) => r.coolness),
    sweetness: mean((r) => r.sweetness),
    substance: mean((r) => r.substance),
    avg_score: mean(avgScore),
  };
}

function lastOffered(code: string): AcademicTerm | null {
  const list = db.offerings.filter((o) => o.course_code === code && o.status === "Active").sort(termOrder);
  const last = list.at(-1);
  return last ? { academic_year: last.academic_year, term: last.term } : null;
}

function isRecentlyOffered(code: string): boolean {
  const cur = MOCK_CURRENT;
  const prev: AcademicTerm = cur.term === 1 ? { academic_year: cur.academic_year - 1, term: 2 } : { academic_year: cur.academic_year, term: 1 };
  return db.offerings.some(
    (o) =>
      o.course_code === code &&
      o.status === "Active" &&
      ((o.academic_year === cur.academic_year && o.term === cur.term) || (o.academic_year === prev.academic_year && o.term === prev.term)),
  );
}

function topTags(list: MRemark[]): string[] {
  const counts = new Map<string, number>();
  list.forEach((r) => r.tags.forEach((t) => counts.set(t, (counts.get(t) ?? 0) + 1)));
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 5).map(([t]) => t);
}

function page<T>(items: T[], q: URLSearchParams) {
  const limit = Math.min(100, Math.max(1, Number(q.get("limit") ?? 20) || 20));
  const offset = Math.max(0, Number(q.get("offset") ?? 0) || 0);
  return { items: items.slice(offset, offset + limit), limit, offset, has_more: items.length > offset + limit };
}

function adminIdOf(v: Viewer): number {
  return v.user!.admin_id!;
}

function log(target: "remark" | "comment", action: string, adminId: number, remarkId: number, reason: string | null | undefined, commentId: number | null = null) {
  db.logs.push({
    target_type: target,
    log_id: target === "remark" ? db.seq.remarkLog++ : db.seq.commentLog++,
    action,
    reason: reason?.trim() || null,
    action_at: now(),
    admin_id: adminId,
    remark_id: remarkId,
    comment_id: commentId,
  });
}

// ── 驗證 ─────────────────────────────────────────────────────────────

type Body = Record<string, unknown>;

function str(body: Body, field: string, opts: { min?: number; max?: number; required?: boolean } = {}): string {
  const value = body[field];
  if (value === undefined || value === null || (typeof value === "string" && value.trim() === "")) {
    if (opts.required === false) return "";
    throw invalid(field, "必填");
  }
  if (typeof value !== "string") throw invalid(field, "格式不正確");
  if (opts.min !== undefined && value.trim().length < opts.min) throw invalid(field, `至少 ${opts.min} 個字`);
  if (opts.max !== undefined && value.length > opts.max) throw invalid(field, `最多 ${opts.max} 個字`);
  return value;
}

function score(body: Body, field: string): number {
  const v = body[field];
  if (typeof v !== "number" || !Number.isInteger(v) || v < 1 || v > 5) throw invalid(field, "請選擇 1 到 5 分");
  return v;
}

function activeOffering(id: unknown, field = "offering_id"): MOffering {
  const o = db.offerings.find((x) => x.offering_id === id);
  if (!o) throw invalid(field, "班次不存在");
  const c = courseOf(o.course_code);
  if (o.status !== "Active" || !c || c.status !== "Active") throw invalid(field, "班次已停開，不能使用");
  return o;
}

function validatePct(body: Body): GradePct {
  const raw = body.pct as Record<string, unknown> | undefined;
  if (!raw || typeof raw !== "object") throw invalid("pct", "必填");
  const keys: GradeKey[] = ["a_plus", "a", "a_minus", "b_plus", "b", "b_minus", "c_plus", "c", "c_minus", "f"];
  const result = {} as GradePct;
  let sum = 0;
  let filled = 0;
  for (const k of keys) {
    const v = raw[k];
    if (v === null || v === undefined) {
      result[k] = null;
      continue;
    }
    if (typeof v !== "number" || v < 0 || v > 100) throw invalid(`pct.${k}`, "比例必須介於 0 到 100");
    result[k] = round2(v);
    sum += v;
    filled++;
  }
  if (filled === 0) throw invalid("pct", "至少要填一個等第的比例");
  if (sum > 102) throw invalid("pct", "比例加總不能超過 102%");
  return result;
}

// ── 路由 ─────────────────────────────────────────────────────────────

type Handler = (ctx: { params: string[]; q: URLSearchParams; body: Body }) => unknown;
const routes: [string, RegExp, Handler][] = [];
const on = (method: string, pattern: string, handler: Handler) =>
  routes.push([method, new RegExp(`^${pattern.replace(/:\w+/g, "([^/]+)")}$`), handler]);

// API-01～06 帳號
on("POST", "/auth/register", ({ body }) => {
  const username = str(body, "username");
  if (!/^\w{3,30}$/.test(username)) throw invalid("username", "3 到 30 個英數字或底線");
  const email = str(body, "email", { max: 100 }).trim().toLowerCase();
  if (!/^[^@\s]+@[^@\s]+$/.test(email)) throw invalid("email", "信箱格式不正確");
  const password = str(body, "password");
  if (password.length < 8) throw invalid("password", "至少 8 個字元");
  if (new TextEncoder().encode(password).length > 72) throw invalid("password", "不能超過 72 bytes");
  if (db.users.some((u) => u.username.toLowerCase() === username.toLowerCase())) throw conflict("duplicate", "已被使用", [{ field: "username", message: "這個 username 已被使用" }]);
  if (db.users.some((u) => u.email === email)) throw conflict("duplicate", "已被使用", [{ field: "email", message: "這個信箱已被使用" }]);
  const user: MUser = { user_id: db.seq.user++, username, email, password, status: "Active", admin_id: null, created_at: now() };
  db.users.push(user);
  storage("session")?.setItem(SESSION_KEY, String(user.user_id));
  return [201, { user_id: user.user_id, username }];
});

on("POST", "/auth/login", ({ body }) => {
  requireQuery("A01");
  const login = str(body, "login").trim().toLowerCase();
  const password = str(body, "password");
  const user = db.users.find((u) => u.username.toLowerCase() === login || u.email === login);
  if (!user || user.username === "system" || user.status === "Deleted" || user.password !== password) {
    throw new HttpError(401, "invalid_credentials", "帳號或密碼錯誤");
  }
  if (user.status === "Suspended") throw new HttpError(403, "account_suspended", "帳號已停權");
  storage("session")?.setItem(SESSION_KEY, String(user.user_id));
  return { user_id: user.user_id, username: user.username, is_admin: user.admin_id !== null };
});

on("POST", "/auth/logout", () => {
  storage("session")?.removeItem(SESSION_KEY);
  return [204, null];
});

on("GET", "/auth/me", () => {
  const user = sessionUser();
  if (!user || user.status === "Deleted") {
    storage("session")?.removeItem(SESSION_KEY);
    return { user: null };
  }
  return { user: toCurrentUser(user) };
});

on("PUT", "/me/password", ({ body }) => {
  const v = viewerFor("user");
  if (str(body, "current_password") !== v.user!.password) throw invalid("current_password", "目前的密碼不正確");
  const next = str(body, "new_password");
  if (next.length < 8) throw invalid("new_password", "至少 8 個字元");
  v.user!.password = next;
  return [204, null];
});

on("DELETE", "/me", ({ body }) => {
  const v = viewerFor("user");
  if (str(body, "password") !== v.user!.password) throw invalid("password", "密碼不正確");
  v.user!.status = "Deleted";
  storage("session")?.removeItem(SESSION_KEY);
  return [204, null];
});

// API-07～10 主檔與搜尋
on("GET", "/departments", ({ q }) => {
  requireQuery("M01");
  const v = viewerFor("guest");
  const all = q.get("include_deleted") === "true" && v.user?.admin_id != null;
  return {
    items: db.departments
      .filter((d) => all || d.status === "Active")
      .map((d) => ({
        ...d,
        course_count: db.courses.filter((c) => c.dept_code === d.dept_code && c.status === "Active" && !c.merged_into).length,
      })),
  };
});

on("GET", "/instructors", ({ q }) => {
  requireQuery("M02");
  const v = viewerFor("guest");
  const keyword = (q.get("q") ?? "").trim();
  if (!keyword) throw invalid("q", "必填");
  const all = q.get("include_deleted") === "true" && v.user?.admin_id != null;
  const dept = q.get("dept_code");
  const items: InstructorItem[] = db.instructors
    .filter((i) => (all || i.status === "Active") && i.instructor_name.toLowerCase().includes(keyword.toLowerCase()) && (!dept || i.dept_code === dept))
    .map((i) => ({
      instructor_id: i.instructor_id,
      instructor_name: i.instructor_name,
      dept_code: i.dept_code,
      dept_name: db.departments.find((d) => d.dept_code === i.dept_code)?.dept_name ?? null,
      status: i.status,
      offering_count: db.offerings.filter((o) => o.instructor_ids.includes(i.instructor_id)).length,
    }));
  return { items: items.slice(0, Number(q.get("limit") ?? 20)) };
});

on("GET", "/offerings", ({ q }) => {
  requireQuery("M03");
  const year = Number(q.get("academic_year"));
  const term = Number(q.get("term"));
  if (!year) throw invalid("academic_year", "必填");
  if (![1, 2, 3].includes(term)) throw invalid("term", "必填");
  const code = q.get("course_code");
  const instructor = Number(q.get("instructor_id") ?? 0);
  const keyword = (q.get("q") ?? "").trim().toLowerCase();
  if (!code && !instructor && !keyword) throw invalid("q", "課號、教師、課名至少填一個");
  const items = db.offerings
    .filter((o) => {
      const c = courseOf(o.course_code)!;
      return (
        o.academic_year === year &&
        o.term === term &&
        o.status === "Active" &&
        c.status === "Active" &&
        (!code || o.course_code === code) &&
        (!instructor || o.instructor_ids.includes(instructor)) &&
        (!keyword || o.offering_course_name.toLowerCase().includes(keyword) || o.course_code.toLowerCase().includes(keyword))
      );
    })
    .map((o) => ({ course_code: o.course_code, course_name: courseOf(o.course_code)!.course_name, ...brief(o) }));
  return { items: items.slice(0, Number(q.get("limit") ?? 20)) };
});

on("GET", "/courses", ({ q }) => {
  requireQuery("U01");
  const keyword = (q.get("q") ?? "").trim().toLowerCase();
  const dept = q.get("dept_code");
  const instructor = Number(q.get("instructor_id") ?? 0);
  const year = Number(q.get("academic_year") ?? 0);
  const term = Number(q.get("term") ?? 0);
  const tags = q.getAll("tags");
  const mins = (["quality", "coolness", "sweetness", "substance", "avg"] as const).map((k) => [k, q.get(`min_${k}`)] as const);
  const sort = q.get("sort") ?? "avg_score";
  const order = q.get("order") === "asc" ? 1 : -1;

  const results: CourseSearchItem[] = [];
  for (const c of db.courses) {
    if (c.status !== "Active" || c.merged_into) continue;
    if (dept && c.dept_code !== dept) continue;
    const offerings = db.offerings.filter((o) => o.course_code === c.course_code);
    if (instructor && !offerings.some((o) => o.instructor_ids.includes(instructor))) continue;
    if (year && !offerings.some((o) => o.academic_year === year && (!term || o.term === term))) continue;
    const list = publishedRemarksOfCourse(c.course_code);
    const remarkTags = new Set(list.flatMap((r) => r.tags));
    if (tags.some((t) => !remarkTags.has(t))) continue;
    const avg = averages(list);
    if (
      mins.some(([k, raw]) => {
        if (!raw) return false;
        const value = k === "avg" ? avg.avg_score : avg[k];
        return value === null || value < Number(raw);
      })
    )
      continue;
    let matched: string | null = null;
    if (keyword) {
      const direct = [c.course_name, c.course_code, c.course_identifier].some((s) => s.toLowerCase().includes(keyword));
      if (!direct) {
        const oldNames = [
          ...offerings.map((o) => o.offering_course_name),
          ...db.courses.filter((x) => x.merged_into && finalCode(x.course_code) === c.course_code).map((x) => x.course_name),
        ].filter((n) => n !== c.course_name);
        const hit = oldNames.find((n) => n.toLowerCase().includes(keyword));
        if (!hit) continue;
        matched = hit;
      }
    }
    results.push({
      course_code: c.course_code,
      course_identifier: c.course_identifier,
      course_name: c.course_name,
      credits: c.credits,
      dept_code: c.dept_code,
      dept_name: db.departments.find((d) => d.dept_code === c.dept_code)!.dept_name,
      avg,
      internal_count: list.filter((r) => r.kind === "internal").length,
      external_count: list.filter((r) => r.kind === "external").length,
      top_tags: topTags(list),
      matched_old_name: matched,
      last_offered: lastOffered(c.course_code),
      is_recently_offered: isRecentlyOffered(c.course_code),
    });
  }
  const value = (r: CourseSearchItem): number | string => {
    if (sort === "course_code") return r.course_code;
    if (sort === "remark_count") return r.internal_count + r.external_count;
    const v = sort === "avg_score" ? r.avg.avg_score : r.avg[sort as "quality"];
    return v ?? -1;
  };
  results.sort((a, b) => {
    const x = value(a);
    const y = value(b);
    // 沒有評價的課程一律排在最後
    if (sort !== "course_code" && sort !== "remark_count" && (x === -1) !== (y === -1)) return x === -1 ? 1 : -1;
    if (x === y) return a.course_code.localeCompare(b.course_code);
    return (x < y ? -1 : 1) * (sort === "course_code" ? -order : order);
  });
  const offset = Number(q.get("offset") ?? 0);
  return { ...page(results, q), search_event_id: offset === 0 ? `mock-${Date.now()}` : null };
});

// API-11～15 課程頁
function readableCourse(code: string): MCourse {
  const c = courseOf(code);
  const v = viewerFor("guest");
  if (!c || (c.status === "Deleted" && v.user?.admin_id == null)) throw notFound("找不到這門課");
  return c;
}

on("GET", "/courses/:code", ({ params }) => {
  requireQuery("U02");
  const c = readableCourse(decodeURIComponent(params[0]));
  const list = publishedRemarksOfCourse(c.course_code);
  const final = finalCode(c.course_code);
  const detail: CourseDetail = {
    course_code: c.course_code,
    course_identifier: c.course_identifier,
    course_name: c.course_name,
    credits: c.credits,
    status: c.status,
    dept: (({ dept_code, dept_name, college_name }) => ({ dept_code, dept_name, college_name }))(db.departments.find((d) => d.dept_code === c.dept_code)!),
    redirect_to: final === c.course_code ? null : final,
    merged_from: db.courses.filter((x) => x.merged_into === c.course_code).map((x) => ({ course_code: x.course_code, course_name: x.course_name })),
    avg: averages(list),
    internal_count: list.filter((r) => r.kind === "internal").length,
    external_count: list.filter((r) => r.kind === "external").length,
    ai_summary: c.ai_summary,
    ai_summary_updated_at: c.ai_summary ? c.ai_summary_updated_at : null,
    last_offered: lastOffered(c.course_code),
    is_recently_offered: isRecentlyOffered(c.course_code),
  };
  return detail;
});

on("GET", "/courses/:code/offerings", ({ params }) => {
  requireQuery("U02", "U03");
  const c = readableCourse(decodeURIComponent(params[0]));
  const items: OfferingItem[] = db.offerings
    .filter((o) => o.course_code === c.course_code)
    .sort((a, b) => termOrder(b, a) || (a.class_code ?? "").localeCompare(b.class_code ?? ""))
    .map((o) => {
      const list = db.remarks.filter((r) => r.offering_id === o.offering_id && r.status === "Published");
      return {
        ...brief(o),
        status: o.status,
        schedule_text: o.schedule_text,
        location_text: o.location_text,
        remark_count: list.length,
        avg_score: averages(list).avg_score,
        has_grade_report: db.grades.some((g) => g.offering_id === o.offering_id && g.status === "Published"),
      };
    });
  return { items };
});

on("GET", "/courses/:code/remarks", ({ params, q }) => {
  requireQuery("U02", "U04");
  const c = readableCourse(decodeURIComponent(params[0]));
  const v = viewerFor("guest");
  const kind = q.get("kind");
  const offering = Number(q.get("offering_id") ?? 0);
  const instructor = Number(q.get("instructor_id") ?? 0);
  const tag = q.get("tag");
  const sort = q.get("sort") ?? "newest";
  const list = publishedRemarksOfCourse(c.course_code).filter(
    (r) =>
      (!kind || r.kind === kind) &&
      (!offering || r.offering_id === offering) &&
      (!instructor || offeringById(r.offering_id).instructor_ids.includes(instructor)) &&
      (!tag || r.tags.includes(tag)),
  );
  list.sort((a, b) => {
    if (sort === "likes") return b.likes.size - a.likes.size || b.remark_id - a.remark_id;
    if (sort === "avg_score") return avgScore(b) - avgScore(a) || b.remark_id - a.remark_id;
    return (b.published_at ?? "").localeCompare(a.published_at ?? "") || b.remark_id - a.remark_id;
  });
  const p = page(list, q);
  return { ...p, items: p.items.map((r) => remarkItem(r, v)) };
});

on("GET", "/courses/:code/grades", ({ params, q }) => {
  requireQuery("U02", "U06");
  const c = readableCourse(decodeURIComponent(params[0]));
  const only = Number(q.get("offering_id") ?? 0);
  const items: OfferingGrades[] = db.offerings
    .filter((o) => o.course_code === c.course_code && (!only || o.offering_id === only))
    .sort((a, b) => termOrder(b, a))
    .map((o) => {
      const reports = db.grades
        .filter((g) => g.offering_id === o.offering_id && g.status === "Published")
        .sort((a, b) => b.submitted_at.localeCompare(a.submitted_at))
        .map((g, i) => ({ report_id: g.report_id, class_size: g.class_size, pct: g.pct, submitted_at: g.submitted_at, is_latest: i === 0 }));
      return { offering: brief(o), reports };
    })
    .filter((g) => g.reports.length > 0);
  return { items };
});

function remarkById(id: number): MRemark {
  const r = db.remarks.find((x) => x.remark_id === id);
  if (!r) throw notFound("找不到這篇評價");
  return r;
}

on("GET", "/remarks/:id", ({ params }) => {
  requireQuery("U05");
  const v = viewerFor("guest");
  const r = remarkById(Number(params[0]));
  const isAdmin = v.user?.admin_id != null;
  const isAuthor = r.kind === "internal" && v.user !== null && r.author_id === v.user.user_id;
  if (r.status !== "Published" && !isAdmin && !isAuthor) throw notFound("找不到這篇評價");
  const comments: CommentItem[] = db.comments
    .filter((x) => x.remark_id === r.remark_id && (x.status === "Visible" || (x.status === "Hidden" && isAdmin)))
    .map((x) => {
      const u = db.users.find((y) => y.user_id === x.user_id);
      return {
        comment_id: x.comment_id,
        user_display: !u || u.status === "Deleted" ? "已刪除的使用者" : u.username,
        content: x.content,
        status: x.status,
        created_at: x.created_at,
        updated_at: x.updated_at,
        is_mine: v.user !== null && x.user_id === v.user.user_id,
      };
    });
  const detail: RemarkDetail = { ...remarkItem(r, v), status: r.status, comments };
  return detail;
});

// API-16～26 評價與互動
on("POST", "/remarks", ({ body }) => {
  const v = viewerFor("user");
  const o = activeOffering(body.offering_id);
  const content = str(body, "content", { min: 1, max: 5000 });
  const r: MRemark = {
    remark_id: db.seq.remark++,
    kind: "internal",
    offering_id: o.offering_id,
    quality: score(body, "quality"),
    coolness: score(body, "coolness"),
    sweetness: score(body, "sweetness"),
    substance: score(body, "substance"),
    score_source: "User",
    tags: [],
    status: "Pending",
    author_id: v.user!.user_id,
    is_anonymous: body.is_anonymous === true,
    content,
    article_id: null,
    created_at: now(),
    published_at: null,
    updated_at: now(),
    likes: new Set(),
    bookmarks: new Map(),
  };
  db.remarks.push(r);
  emit({ event: "remark.changed", data: { remark_id: r.remark_id, course_code: o.course_code } }, { event: "queue.changed", data: { queue: "remarks" } });
  return [201, { remark_id: r.remark_id, status: r.status, updated_at: r.updated_at }];
});

function ownRemark(v: Viewer, id: number): MRemark {
  const r = remarkById(id);
  if (r.kind !== "internal" || r.author_id !== v.user!.user_id) {
    if (r.status !== "Published") throw notFound("找不到這篇評價");
    throw forbidden();
  }
  return r;
}

on("PATCH", "/remarks/:id", ({ params, body }) => {
  const v = viewerFor("user");
  const r = ownRemark(v, Number(params[0]));
  if (typeof body.expected_updated_at !== "string") throw invalid("expected_updated_at", "必填");
  if (r.status === "Hidden" || r.status === "Deleted") throw conflict("state_conflict", "這篇評價目前不能修改");
  if (body.expected_updated_at !== r.updated_at) throw conflict("stale_version", "這份評價已被修改，請重新整理後再試");
  for (const k of ["quality", "coolness", "sweetness", "substance"] as const) if (k in body) r[k] = score(body, k);
  if ("content" in body) r.content = str(body, "content", { min: 1, max: 5000 });
  if ("is_anonymous" in body) r.is_anonymous = body.is_anonymous === true;
  r.status = "Pending";
  r.published_at = null;
  r.updated_at = now();
  emit({ event: "remark.changed", data: { remark_id: r.remark_id, course_code: remarkCourse(r).course_code } }, { event: "queue.changed", data: { queue: "remarks" } });
  return { remark_id: r.remark_id, status: r.status, updated_at: r.updated_at };
});

on("DELETE", "/remarks/:id", ({ params }) => {
  const v = viewerFor("user");
  const r = ownRemark(v, Number(params[0]));
  if (r.status === "Deleted") throw conflict("state_conflict", "已撤回");
  r.status = "Deleted";
  r.updated_at = now();
  emit({ event: "remark.changed", data: { remark_id: r.remark_id, course_code: remarkCourse(r).course_code } }, { event: "queue.changed", data: { queue: "remarks" } });
  return [204, null];
});

function interact(kind: "like" | "bookmark", add: boolean, id: number) {
  const v = viewerFor("user");
  const r = remarkById(id);
  const uid = v.user!.user_id;
  if (add && r.status !== "Published") throw notFound("找不到這篇評價");
  if (kind === "like") {
    const changed = add ? !r.likes.has(uid) : r.likes.has(uid);
    if (add) r.likes.add(uid);
    else r.likes.delete(uid);
    if (changed) emit({ event: "remark.liked", data: { remark_id: id, course_code: remarkCourse(r).course_code } });
    return { remark_id: id, liked: add };
  }
  if (add && !r.bookmarks.has(uid)) r.bookmarks.set(uid, now());
  if (!add) r.bookmarks.delete(uid);
  return { remark_id: id, bookmarked: add };
}
on("PUT", "/remarks/:id/like", ({ params }) => interact("like", true, Number(params[0])));
on("DELETE", "/remarks/:id/like", ({ params }) => interact("like", false, Number(params[0])));
on("PUT", "/remarks/:id/bookmark", ({ params }) => interact("bookmark", true, Number(params[0])));
on("DELETE", "/remarks/:id/bookmark", ({ params }) => interact("bookmark", false, Number(params[0])));

on("POST", "/remarks/:id/comments", ({ params, body }) => {
  const v = viewerFor("user");
  const r = remarkById(Number(params[0]));
  if (r.status !== "Published") throw notFound("找不到這篇評價");
  const content = str(body, "content", { min: 1, max: 1000 });
  const c = { comment_id: db.seq.comment++, remark_id: r.remark_id, user_id: v.user!.user_id, content, status: "Visible" as const, created_at: now(), updated_at: now() };
  db.comments.push(c);
  emit({ event: "comment.changed", data: { remark_id: r.remark_id, comment_id: c.comment_id } });
  return [201, { comment_id: c.comment_id, created_at: c.created_at }];
});

function ownComment(v: Viewer, id: number) {
  const c = db.comments.find((x) => x.comment_id === id);
  if (!c) throw notFound("找不到這則留言");
  if (c.user_id !== v.user!.user_id) throw forbidden();
  return c;
}
on("PATCH", "/comments/:id", ({ params, body }) => {
  const c = ownComment(viewerFor("user"), Number(params[0]));
  if (c.status !== "Visible") throw conflict("state_conflict", "這則留言目前不能修改");
  c.content = str(body, "content", { min: 1, max: 1000 });
  c.updated_at = now();
  emit({ event: "comment.changed", data: { remark_id: c.remark_id, comment_id: c.comment_id } });
  return { comment_id: c.comment_id, updated_at: c.updated_at };
});
on("DELETE", "/comments/:id", ({ params }) => {
  const c = ownComment(viewerFor("user"), Number(params[0]));
  if (c.status === "Deleted") throw conflict("state_conflict", "已刪除");
  c.status = "Deleted";
  c.updated_at = now();
  emit({ event: "comment.changed", data: { remark_id: c.remark_id, comment_id: c.comment_id } });
  return [204, null];
});

on("POST", "/grade-reports", ({ body }) => {
  const v = viewerFor("user");
  const o = activeOffering(body.offering_id);
  const size = body.class_size;
  if (size !== null && size !== undefined && (typeof size !== "number" || !Number.isInteger(size) || size <= 0)) throw invalid("class_size", "上課人數必須是正整數");
  const pctValues = validatePct(body);
  const isAdmin = v.user!.admin_id !== null;
  const first = !db.grades.some((g) => g.offering_id === o.offering_id && g.status === "Published");
  const status = first || isAdmin ? "Published" : "Pending";
  const g = {
    report_id: db.seq.grade++,
    offering_id: o.offering_id,
    class_size: (size as number | null | undefined) ?? null,
    pct: pctValues,
    status: status as "Published" | "Pending",
    submitter_id: v.user!.user_id,
    submitted_at: now(),
    reviewer_admin_id: isAdmin ? v.user!.admin_id : null,
    reviewed_at: isAdmin ? now() : null,
  };
  db.grades.push(g);
  emit({ event: "grade.changed", data: { course_code: o.course_code, offering_id: o.offering_id } }, { event: "queue.changed", data: { queue: "grades" } });
  return [201, { report_id: g.report_id, status }];
});

// API-27、28 我的頁面
on("GET", "/me/activity", ({ q }) => {
  const v = viewerFor("user");
  requireQuery("U07");
  const uid = v.user!.user_id;
  const type = q.get("type");
  const items: ActivityItem[] = [];
  const offeringOf = (id: number) => {
    const o = offeringById(id);
    return { course: courseOf(o.course_code)!, offering: { academic_year: o.academic_year, term: o.term, serial_no: o.serial_no } };
  };
  if (!type || type === "remark") {
    for (const r of db.remarks.filter((x) => x.kind === "internal" && x.author_id === uid)) {
      const { course, offering } = offeringOf(r.offering_id);
      items.push({ item_type: "remark", item_id: r.remark_id, remark_id: r.remark_id, course_code: course.course_code, course_name: course.course_name, offering, status: r.status, is_anonymous: r.is_anonymous, excerpt: (r.content ?? "").slice(0, 100), created_at: r.created_at, updated_at: r.updated_at });
    }
  }
  if (!type || type === "comment") {
    for (const c of db.comments.filter((x) => x.user_id === uid)) {
      const r = remarkById(c.remark_id);
      const { course, offering } = offeringOf(r.offering_id);
      items.push({ item_type: "comment", item_id: c.comment_id, remark_id: r.remark_id, course_code: course.course_code, course_name: course.course_name, offering, status: c.status, is_anonymous: null, excerpt: c.content.slice(0, 100), created_at: c.created_at, updated_at: c.updated_at });
    }
  }
  if (!type || type === "grade") {
    for (const g of db.grades.filter((x) => x.submitter_id === uid)) {
      const { course, offering } = offeringOf(g.offering_id);
      items.push({ item_type: "grade", item_id: g.report_id, remark_id: null, course_code: course.course_code, course_name: course.course_name, offering, status: g.status, is_anonymous: null, excerpt: null, created_at: g.submitted_at, updated_at: g.reviewed_at ?? g.submitted_at });
    }
  }
  items.sort((a, b) => b.created_at.localeCompare(a.created_at));
  return page(items, q);
});

on("GET", "/me/bookmarks", ({ q }) => {
  const v = viewerFor("user");
  requireQuery("U08");
  const uid = v.user!.user_id;
  const items = db.remarks
    .filter((r) => r.bookmarks.has(uid))
    .map((r) => ({
      bookmarked_at: r.bookmarks.get(uid)!,
      is_available: r.status === "Published",
      remark: r.status === "Published" ? remarkItem(r, v) : { remark_id: r.remark_id },
    }))
    .sort((a, b) => b.bookmarked_at.localeCompare(a.bookmarked_at));
  return page(items, q);
});

// API-29～38、63 評價管理
on("GET", "/admin/remarks", ({ q }) => {
  const v = viewerFor("admin");
  requireQuery("B01");
  const status = q.get("status") ?? "Pending";
  const kind = q.get("kind");
  const code = q.get("course_code");
  const items: AdminRemarkItem[] = db.remarks
    .filter((r) => r.status === status && (!kind || r.kind === kind) && (!code || remarkCourse(r).course_code === code))
    .sort((a, b) => a.created_at.localeCompare(b.created_at))
    .map((r) => {
      const last = db.logs.filter((l) => l.target_type === "remark" && l.remark_id === r.remark_id).at(-1);
      return {
        ...remarkItem(r, { user: null }),
        status: r.status,
        created_at: r.created_at,
        is_own: r.kind === "internal" && r.author_id === v.user!.user_id,
        last_log: last ? { action: last.action, action_at: last.action_at, reason: last.reason } : null,
      };
    });
  return page(items, q);
});

function remarkEvents(r: MRemark): ServerEvent[] {
  return [
    { event: "remark.changed", data: { remark_id: r.remark_id, course_code: remarkCourse(r).course_code } },
    { event: "queue.changed", data: { queue: "remarks" } },
  ];
}

function review(id: number, body: Body, approve: boolean) {
  const v = viewerFor("admin");
  const r = remarkById(id);
  if (typeof body.expected_updated_at !== "string") throw invalid("expected_updated_at", "必填");
  const reason = approve ? (body.reason as string | undefined) : str(body, "reason", { min: 1, max: 200 });
  if (r.kind === "internal" && r.author_id === v.user!.user_id) throw new HttpError(403, "self_review", "不能審核自己的評價");
  if (r.status !== "Pending") throw conflict("state_conflict", "狀態已改變");
  if (body.expected_updated_at !== r.updated_at) throw conflict("stale_version", "作者在審核期間修改了評價");
  r.status = approve ? "Published" : "Rejected";
  if (approve) r.published_at = now();
  r.updated_at = now();
  log("remark", approve ? "Approve" : "Reject", adminIdOf(v), r.remark_id, reason);
  emit(...remarkEvents(r));
  return approve ? { remark_id: r.remark_id, status: r.status, published_at: r.published_at } : { remark_id: r.remark_id, status: r.status };
}
on("POST", "/admin/remarks/:id/approve", ({ params, body }) => review(Number(params[0]), body, true));
on("POST", "/admin/remarks/:id/reject", ({ params, body }) => review(Number(params[0]), body, false));

function transition(id: number, body: Body, action: "Hide" | "Restore" | "Delete") {
  const v = viewerFor("admin");
  const r = remarkById(id);
  const reason = action === "Restore" ? (body.reason as string | undefined) : str(body, "reason", { min: 1, max: 200 });
  if (action === "Hide" && r.status !== "Published") throw conflict("state_conflict", "只有已公開的評價可以隱藏");
  if (action === "Restore") {
    if (r.status !== "Hidden") throw conflict("state_conflict", "只有隱藏的評價可以恢復");
    const a = r.article_id === null ? null : db.articles.find((x) => x.article_id === r.article_id);
    if (a?.status === "Removed") throw conflict("state_conflict", "文章已下架，不能恢復");
  }
  if (action === "Delete" && r.status === "Deleted") throw conflict("state_conflict", "已刪除");
  r.status = action === "Hide" ? "Hidden" : action === "Restore" ? "Published" : "Deleted";
  r.updated_at = now();
  log("remark", action, adminIdOf(v), r.remark_id, reason);
  emit(...remarkEvents(r));
  return { remark_id: r.remark_id, status: r.status };
}
on("POST", "/admin/remarks/:id/hide", ({ params, body }) => transition(Number(params[0]), body, "Hide"));
on("POST", "/admin/remarks/:id/restore", ({ params, body }) => transition(Number(params[0]), body, "Restore"));
on("POST", "/admin/remarks/:id/delete", ({ params, body }) => transition(Number(params[0]), body, "Delete"));

on("POST", "/admin/remarks/:id/move", ({ params, body }) => {
  const v = viewerFor("admin");
  const r = remarkById(Number(params[0]));
  const reason = str(body, "reason", { min: 1, max: 200 });
  if (r.status === "Deleted") throw conflict("state_conflict", "已刪除的評價不能移動");
  const target = activeOffering(body.target_offering_id, "target_offering_id");
  if (target.offering_id === r.offering_id) throw invalid("target_offering_id", "與原班次相同");
  if (r.kind === "external" && db.remarks.some((x) => x !== r && x.article_id === r.article_id && x.offering_id === target.offering_id && x.status !== "Deleted")) {
    throw conflict("duplicate", "這篇文章在目標班次已有站外評價", [{ field: "target_offering_id", message: "這篇文章在目標班次已有站外評價" }]);
  }
  const from = remarkCourse(r).course_code;
  r.offering_id = target.offering_id;
  r.updated_at = now();
  log("remark", "Move", adminIdOf(v), r.remark_id, reason);
  emit(...remarkEvents(r));
  if (from !== target.course_code) emit({ event: "course.changed", data: { course_code: from } });
  return { remark_id: r.remark_id, offering_id: r.offering_id, updated_at: r.updated_at };
});

function externalEditable(id: number): MRemark {
  const r = remarkById(id);
  if (r.status === "Deleted") throw conflict("state_conflict", "已刪除");
  if (r.kind !== "external") throw invalid("kind", "站內評價不能由 Admin 修改分數或標籤");
  return r;
}
function cleanTags(raw: unknown): string[] {
  if (!Array.isArray(raw)) throw invalid("tags", "必填");
  const tags = Array.from(new Set(raw.map((t) => String(t).trim()).filter(Boolean)));
  if (tags.length > 10) throw invalid("tags", "最多 10 個標籤");
  if (tags.some((t) => t.length > 30)) throw invalid("tags", "每個標籤最多 30 個字");
  return tags;
}
on("PUT", "/admin/remarks/:id/scores", ({ params, body }) => {
  const v = viewerFor("admin");
  const r = externalEditable(Number(params[0]));
  for (const k of ["quality", "coolness", "sweetness", "substance"] as const) r[k] = score(body, k);
  r.score_source = "Admin";
  r.updated_at = now();
  log("remark", "EditScore", adminIdOf(v), r.remark_id, body.reason as string | undefined);
  emit(...remarkEvents(r));
  return { remark_id: r.remark_id, score_source: "Admin", updated_at: r.updated_at };
});
on("PUT", "/admin/remarks/:id/tags", ({ params, body }) => {
  const v = viewerFor("admin");
  const r = externalEditable(Number(params[0]));
  r.tags = cleanTags(body.tags);
  r.updated_at = now();
  log("remark", "EditTag", adminIdOf(v), r.remark_id, body.reason as string | undefined);
  emit(...remarkEvents(r));
  return { remark_id: r.remark_id, tags: r.tags, updated_at: r.updated_at };
});

function commentModeration(id: number, body: Body, hide: boolean) {
  const v = viewerFor("admin");
  const c = db.comments.find((x) => x.comment_id === id);
  if (!c) throw notFound("找不到這則留言");
  const reason = hide ? str(body, "reason", { min: 1, max: 200 }) : (body.reason as string | undefined);
  if (hide && c.status !== "Visible") throw conflict("state_conflict", "只有顯示中的留言可以隱藏");
  if (!hide && c.status !== "Hidden") throw conflict("state_conflict", "只有隱藏的留言可以恢復");
  c.status = hide ? "Hidden" : "Visible";
  c.updated_at = now();
  log("comment", hide ? "Hide" : "Restore", adminIdOf(v), c.remark_id, reason, c.comment_id);
  emit({ event: "comment.changed", data: { remark_id: c.remark_id, comment_id: c.comment_id } });
  return { comment_id: c.comment_id, status: c.status };
}
on("POST", "/admin/comments/:id/hide", ({ params, body }) => commentModeration(Number(params[0]), body, true));
on("POST", "/admin/comments/:id/restore", ({ params, body }) => commentModeration(Number(params[0]), body, false));

// API-39～42 站外文章
function articleItem(a: (typeof db.articles)[number]): ArticleItem {
  const reviews = db.remarks.filter((r) => r.article_id === a.article_id && r.status !== "Deleted");
  return {
    ...a,
    review_count: reviews.length,
    reviewed_offerings: reviews.map((r) => {
      const o = offeringById(r.offering_id);
      return { offering_id: o.offering_id, course_code: o.course_code, academic_year: o.academic_year, term: o.term };
    }),
    is_pending: a.status !== "Removed" && reviews.length === 0,
  };
}
on("GET", "/admin/articles", ({ q }) => {
  viewerFor("admin");
  requireQuery("B02");
  const pendingOnly = q.get("pending_only") === "true";
  const status = q.get("status");
  const platform = q.get("platform");
  const multi = q.get("is_multi_course");
  const keyword = (q.get("q") ?? "").trim().toLowerCase();
  const items = db.articles
    .map(articleItem)
    .filter(
      (a) =>
        (!pendingOnly || a.is_pending) &&
        (!status || a.status === status) &&
        (!platform || a.platform === platform) &&
        (multi === null || String(a.is_multi_course) === multi) &&
        (!keyword || a.title.toLowerCase().includes(keyword)),
    )
    .sort((a, b) => b.crawled_at.localeCompare(a.crawled_at) || b.article_id - a.article_id);
  return page(items, q);
});
on("POST", "/admin/articles", ({ body }) => {
  viewerFor("admin");
  const platform = body.platform;
  if (platform !== "PTT" && platform !== "Dcard") throw invalid("platform", "請選擇 PTT 或 Dcard");
  const url = str(body, "url").trim();
  const ok = platform === "PTT" ? /^https?:\/\/(www\.)?ptt\.cc\/bbs\/\w+\/M\.\d+\.A\.\w+\.html$/.test(url) : /^https?:\/\/(www\.)?dcard\.tw\/f\/\w+\/p\/\d+/.test(url);
  if (!ok) throw invalid("url", `網址不是 ${platform} 文章的格式`);
  if (db.articles.some((a) => a.url === url)) throw conflict("duplicate", "已收錄", [{ field: "url", message: "這個網址已收錄" }]);
  const a = { article_id: db.seq.article++, platform: platform as "PTT" | "Dcard", url, title: str(body, "title", { max: 300 }), posted_at: (body.posted_at as string | null) || null, crawled_at: now(), is_multi_course: body.is_multi_course === true, status: "Active" as const };
  db.articles.push(a);
  emit({ event: "article.changed", data: { article_id: a.article_id } });
  return [201, { article_id: a.article_id, url }];
});
on("PUT", "/admin/articles/:id/status", ({ params, body }) => {
  const v = viewerFor("admin");
  const a = db.articles.find((x) => x.article_id === Number(params[0]));
  if (!a) throw notFound("找不到這篇文章");
  const status = body.status;
  if (status !== "Active" && status !== "Broken" && status !== "Removed") throw invalid("status", "狀態不正確");
  // state_machines.md A2～A5：Active↔Broken、Active／Broken→Removed、Removed→Active
  const allowed: Record<string, string[]> = { Active: ["Broken", "Removed"], Broken: ["Active", "Removed"], Removed: ["Active"] };
  if (!allowed[a.status].includes(status)) throw conflict("state_conflict", "不允許的狀態變更");
  const reason = status === "Removed" ? str(body, "reason", { min: 1, max: 200 }) : null;
  a.status = status;
  const hidden: number[] = [];
  if (status === "Removed") {
    for (const r of db.remarks.filter((x) => x.article_id === a.article_id && x.status === "Published")) {
      r.status = "Hidden";
      r.updated_at = now();
      hidden.push(r.remark_id);
      log("remark", "Hide", adminIdOf(v), r.remark_id, reason);
      emit(...remarkEvents(r));
    }
  }
  emit({ event: "article.changed", data: { article_id: a.article_id } });
  return { article_id: a.article_id, status, hidden_remark_ids: hidden };
});
on("POST", "/admin/articles/:id/reviews", ({ params, body }) => {
  const v = viewerFor("admin");
  const a = db.articles.find((x) => x.article_id === Number(params[0]));
  if (!a) throw notFound("找不到這篇文章");
  if (a.status === "Removed") throw conflict("state_conflict", "文章已下架");
  const o = activeOffering(body.offering_id);
  if (db.remarks.some((r) => r.article_id === a.article_id && r.offering_id === o.offering_id && r.status !== "Deleted")) {
    throw conflict("duplicate", "已存在", [{ field: "offering_id", message: "這篇文章在這個班次已有站外評價" }]);
  }
  const r: MRemark = {
    remark_id: db.seq.remark++,
    kind: "external",
    offering_id: o.offering_id,
    quality: score(body, "quality"),
    coolness: score(body, "coolness"),
    sweetness: score(body, "sweetness"),
    substance: score(body, "substance"),
    score_source: "Admin",
    tags: cleanTags(body.tags ?? []),
    status: "Published",
    author_id: null,
    is_anonymous: false,
    content: null,
    article_id: a.article_id,
    created_at: now(),
    published_at: now(),
    updated_at: now(),
    likes: new Set(),
    bookmarks: new Map(),
  };
  db.remarks.push(r);
  log("remark", "Create", adminIdOf(v), r.remark_id, body.reason as string | undefined);
  emit(...remarkEvents(r), { event: "article.changed", data: { article_id: a.article_id } });
  return [201, { remark_id: r.remark_id, status: r.status }];
});

// API-43～45 成績審核
on("GET", "/admin/grade-reports", ({ q }) => {
  const v = viewerFor("admin");
  requireQuery("B03");
  const status = q.get("status") ?? "Pending";
  const code = q.get("course_code");
  const items: AdminGradeItem[] = db.grades
    .filter((g) => g.status === status && (!code || offeringById(g.offering_id).course_code === code))
    .sort((a, b) => a.submitted_at.localeCompare(b.submitted_at))
    .map((g) => {
      const o = offeringById(g.offering_id);
      const published = db.grades.filter((x) => x.offering_id === g.offering_id && x.status === "Published").sort((a, b) => b.submitted_at.localeCompare(a.submitted_at));
      const current = published[0] ?? null;
      const submitter = db.users.find((u) => u.user_id === g.submitter_id)!;
      let maxDiff: number | null = null;
      if (current && current.report_id !== g.report_id) {
        for (const k of Object.keys(g.pct) as GradeKey[]) {
          const a = g.pct[k];
          const b = current.pct[k];
          if (a !== null && b !== null) maxDiff = Math.max(maxDiff ?? 0, Math.abs(a - b));
        }
      }
      return {
        report_id: g.report_id,
        status: g.status,
        offering: { ...brief(o), course_code: o.course_code, course_name: courseOf(o.course_code)!.course_name },
        class_size: g.class_size,
        pct: g.pct,
        submitter_display: submitter.username === "system" ? "匯入資料" : submitter.username,
        submitted_at: g.submitted_at,
        is_own: g.submitter_id === v.user!.user_id,
        current: current ? { report_id: current.report_id, class_size: current.class_size, pct: current.pct } : null,
        max_abs_diff: maxDiff === null ? null : round2(maxDiff),
        published_count: published.length,
      };
    });
  return page(items, q);
});
function gradeDecision(id: number, approve: boolean, expected?: unknown) {
  const v = viewerFor("admin");
  if (!approve && expected !== "Pending" && expected !== "Published") throw invalid("expected_status", "必須是 Pending 或 Published");
  const g = db.grades.find((x) => x.report_id === id);
  if (!g) throw notFound("找不到這份成績");
  // 核准只對 Pending；退回與下架要與畫面上顯示的狀態相同（API-45，藍圖 3.0.24 J17-1）
  if (g.status !== (approve ? "Pending" : expected)) throw conflict("state_conflict", "狀態已改變");
  if (g.status === "Pending" && g.submitter_id === v.user!.user_id) throw new HttpError(403, "self_review", "不能審核自己投稿的成績");
  g.status = approve ? "Published" : "Rejected";
  g.reviewer_admin_id = adminIdOf(v);
  g.reviewed_at = now();
  const o = offeringById(g.offering_id);
  emit({ event: "grade.changed", data: { course_code: o.course_code, offering_id: o.offering_id } }, { event: "queue.changed", data: { queue: "grades" } });
  return { report_id: g.report_id, status: g.status, reviewed_at: g.reviewed_at };
}
on("POST", "/admin/grade-reports/:id/approve", ({ params }) => gradeDecision(Number(params[0]), true));
on("POST", "/admin/grade-reports/:id/reject", ({ params, body }) => gradeDecision(Number(params[0]), false, body.expected_status));

// API-46 管理紀錄
on("GET", "/admin/logs", ({ q }) => {
  viewerFor("admin");
  requireQuery("B04");
  const f = (k: string) => q.get(k);
  const items: LogItem[] = db.logs
    .filter((l) => {
      const r = remarkById(l.remark_id);
      return (
        (!f("target_type") || l.target_type === f("target_type")) &&
        (!f("admin_id") || l.admin_id === Number(f("admin_id"))) &&
        (!f("action") || l.action === f("action")) &&
        (!f("remark_id") || l.remark_id === Number(f("remark_id"))) &&
        (!f("comment_id") || l.comment_id === Number(f("comment_id"))) &&
        (!f("course_code") || remarkCourse(r).course_code === f("course_code")) &&
        (!f("from") || l.action_at >= new Date(f("from")!).toISOString()) &&
        (!f("to") || l.action_at < new Date(f("to")!).toISOString())
      );
    })
    .sort((a, b) => b.action_at.localeCompare(a.action_at))
    .map((l) => {
      const r = remarkById(l.remark_id);
      const c = remarkCourse(r);
      const admin = db.users.find((u) => u.admin_id === l.admin_id)!;
      return {
        target_type: l.target_type,
        log_id: l.log_id,
        action: l.action,
        reason: l.reason,
        action_at: l.action_at,
        admin: { admin_id: l.admin_id, username: admin.username },
        remark: { remark_id: r.remark_id, kind: r.kind, course_code: c.course_code, course_name: c.course_name },
        comment_id: l.comment_id,
      };
    });
  return page(items, q);
});

// API-47、48 課程整併
function mergeCounts(o: MOffering): MergeCounts {
  const list = db.remarks.filter((r) => r.offering_id === o.offering_id && r.status !== "Deleted");
  return {
    internal_count: list.filter((r) => r.kind === "internal").length,
    external_count: list.filter((r) => r.kind === "external").length,
    published_remark_count: list.filter((r) => r.status === "Published").length,
    grade_report_count: db.grades.filter((g) => g.offering_id === o.offering_id).length,
    comment_count: db.comments.filter((c) => list.some((r) => r.remark_id === c.remark_id) && c.status !== "Deleted").length,
    like_count: list.reduce((s, r) => s + r.likes.size, 0),
  };
}
function mergePair(params: string[], into: string | null) {
  const from = decodeURIComponent(params[0]);
  if (!into) throw invalid("into", "必填");
  if (!courseOf(from) || !courseOf(into)) throw notFound("找不到課程");
  if (from === into) throw invalid("into", "來源與目標是同一門課");
  return { from, into };
}
on("GET", "/admin/courses/:code/merge-preview", ({ params, q }) => {
  viewerFor("admin");
  requireQuery("U02", "B05");
  const { from, into } = mergePair(params, q.get("into"));
  const offerings = db.offerings.filter((o) => o.course_code === from).map((o) => ({ ...brief(o), ...mergeCounts(o) }));
  const totals = offerings.reduce<MergeCounts>(
    (t, o) => ({
      internal_count: t.internal_count + o.internal_count,
      external_count: t.external_count + o.external_count,
      published_remark_count: t.published_remark_count + o.published_remark_count,
      grade_report_count: t.grade_report_count + o.grade_report_count,
      comment_count: t.comment_count + o.comment_count,
      like_count: t.like_count + o.like_count,
    }),
    { internal_count: 0, external_count: 0, published_remark_count: 0, grade_report_count: 0, comment_count: 0, like_count: 0 },
  );
  return { from, into, offerings, totals };
});
on("POST", "/admin/courses/:code/merge", ({ params, body }) => {
  const v = viewerFor("admin");
  const { from, into } = mergePair(params, (body.into as string) ?? null);
  const reason = str(body, "reason", { min: 1, max: 200 });
  const src = courseOf(from)!;
  const dst = courseOf(into)!;
  if (src.merged_into || src.status === "Deleted") throw conflict("state_conflict", "來源課程已併入他課或已刪除");
  if (dst.status === "Deleted") throw invalid("into", "目標課程已刪除");
  if (finalCode(into) === from) throw conflict("merge_cycle", "整併會形成循環");
  const srcTerms = db.offerings.filter((o) => o.course_code === from).map((o) => `${o.academic_year}-${o.term}`);
  const dstTerms = new Set(db.offerings.filter((o) => o.course_code === into).map((o) => `${o.academic_year}-${o.term}`));
  const clash = Array.from(new Set(srcTerms.filter((t) => dstTerms.has(t))));
  if (clash.length > 0) throw conflict("term_conflict", "兩門課在同一學期都有開課", clash.map((t) => ({ field: "term", message: t })));
  const moved = db.offerings.filter((o) => o.course_code === from);
  let logged = 0;
  for (const o of moved) {
    o.course_code = into;
    for (const r of db.remarks.filter((x) => x.offering_id === o.offering_id && x.status !== "Deleted")) {
      log("remark", "Move", adminIdOf(v), r.remark_id, reason);
      logged++;
    }
  }
  src.merged_into = into;
  emit({ event: "course.changed", data: { course_code: from } }, { event: "course.changed", data: { course_code: into } }, { event: "queue.changed", data: { queue: "remarks" } });
  return { from, into, moved_offering_count: moved.length, logged_remark_count: logged };
});

// API-49～56、64～67 主檔維護
on("POST", "/admin/departments", ({ body }) => {
  viewerFor("admin");
  const dept_code = str(body, "dept_code", { max: 10 }).trim();
  if (db.departments.some((d) => d.dept_code === dept_code)) throw conflict("duplicate", "已存在", [{ field: "dept_code", message: "系所代碼已存在" }]);
  const d = { dept_code, dept_name: str(body, "dept_name", { max: 100 }), college_name: str(body, "college_name", { max: 100 }), status: "Active" as const };
  if (db.departments.some((x) => x.dept_name === d.dept_name)) throw conflict("duplicate", "已存在", [{ field: "dept_name", message: "系所名稱已存在" }]);
  db.departments.push(d);
  emit({ event: "department.changed", data: { dept_code } });
  return [201, { dept_code }];
});
on("PATCH", "/admin/departments/:code", ({ params, body }) => {
  viewerFor("admin");
  const d = db.departments.find((x) => x.dept_code === decodeURIComponent(params[0]));
  if (!d) throw notFound();
  if (d.status !== "Active") throw conflict("state_conflict", "請先恢復再修改");
  if ("dept_name" in body) {
    const name = str(body, "dept_name", { max: 100 });
    if (db.departments.some((x) => x !== d && x.dept_name === name)) throw conflict("duplicate", "已存在", [{ field: "dept_name", message: "系所名稱已存在" }]);
    d.dept_name = name;
  }
  if ("college_name" in body) d.college_name = str(body, "college_name", { max: 100 });
  emit({ event: "department.changed", data: { dept_code: d.dept_code } });
  return { dept_code: d.dept_code };
});
function activeDept(code: unknown, field = "dept_code") {
  const d = db.departments.find((x) => x.dept_code === code);
  if (!d || d.status !== "Active") throw invalid(field, "系所不存在或已刪除");
  return d;
}
on("POST", "/admin/instructors", ({ body }) => {
  viewerFor("admin");
  const name = str(body, "instructor_name", { max: 100 });
  const dept = body.dept_code ? activeDept(body.dept_code).dept_code : null;
  const i = { instructor_id: db.seq.instructor++, instructor_name: name, dept_code: dept, status: "Active" as const };
  db.instructors.push(i);
  emit({ event: "instructor.changed", data: { instructor_id: i.instructor_id } });
  return [201, { instructor_id: i.instructor_id }];
});
on("PATCH", "/admin/instructors/:id", ({ params, body }) => {
  viewerFor("admin");
  const i = db.instructors.find((x) => x.instructor_id === Number(params[0]));
  if (!i) throw notFound();
  if (i.status !== "Active") throw conflict("state_conflict", "請先恢復再修改");
  if ("instructor_name" in body) i.instructor_name = str(body, "instructor_name", { max: 100 });
  if ("dept_code" in body) i.dept_code = body.dept_code ? activeDept(body.dept_code).dept_code : null;
  emit({ event: "instructor.changed", data: { instructor_id: i.instructor_id } });
  return { instructor_id: i.instructor_id };
});
on("POST", "/admin/courses", ({ body }) => {
  viewerFor("admin");
  const code = str(body, "course_code", { max: 20 }).trim();
  const ident = str(body, "course_identifier", { max: 20 }).trim();
  if (courseOf(code)) throw conflict("duplicate", "已存在", [{ field: "course_code", message: "課號已存在" }]);
  if (db.courses.some((c) => c.course_identifier === ident)) throw conflict("duplicate", "已存在", [{ field: "course_identifier", message: "識別碼已存在" }]);
  const credits = body.credits;
  if (typeof credits !== "number" || credits < 0 || credits > 20) throw invalid("credits", "學分不正確");
  const c: MCourse = { course_code: code, course_identifier: ident, course_name: str(body, "course_name", { max: 200 }), credits, dept_code: activeDept(body.dept_code).dept_code, status: "Active", merged_into: null, ai_summary: null, ai_summary_updated_at: null };
  db.courses.push(c);
  emit({ event: "course.changed", data: { course_code: code } });
  return [201, { course_code: code }];
});
on("PATCH", "/admin/courses/:code", ({ params, body }) => {
  viewerFor("admin");
  const c = courseOf(decodeURIComponent(params[0]));
  if (!c) throw notFound();
  if (c.status !== "Active") throw conflict("state_conflict", "請先恢復再修改");
  if ("course_name" in body) c.course_name = str(body, "course_name", { max: 200 });
  if ("credits" in body) {
    if (typeof body.credits !== "number" || body.credits < 0) throw invalid("credits", "學分不正確");
    c.credits = body.credits;
  }
  if ("dept_code" in body) c.dept_code = activeDept(body.dept_code).dept_code;
  c.ai_summary = null;
  c.ai_summary_updated_at = now();
  emit({ event: "course.changed", data: { course_code: c.course_code } });
  return { course_code: c.course_code };
});
function offeringFields(o: Partial<MOffering>, body: Body) {
  if ("academic_year" in body) {
    if (typeof body.academic_year !== "number") throw invalid("academic_year", "必填");
    o.academic_year = body.academic_year;
  }
  if ("term" in body) {
    if (![1, 2, 3].includes(body.term as number)) throw invalid("term", "必填");
    o.term = body.term as Term;
  }
  if ("serial_no" in body) o.serial_no = str(body, "serial_no", { max: 10 });
  if ("class_code" in body) o.class_code = (body.class_code as string) || null;
  if ("schedule_text" in body) o.schedule_text = (body.schedule_text as string) || null;
  if ("location_text" in body) o.location_text = (body.location_text as string) || null;
  if ("instructor_ids" in body) {
    const ids = body.instructor_ids;
    if (!Array.isArray(ids) || ids.length === 0) throw invalid("instructor_ids", "至少要有一位教師");
    for (const id of ids) {
      const i = db.instructors.find((x) => x.instructor_id === id);
      if (!i || i.status !== "Active") throw invalid("instructor_ids", `教師 ${id} 不存在或已刪除`);
    }
    o.instructor_ids = ids as number[];
  }
}
on("POST", "/admin/offerings", ({ body }) => {
  viewerFor("admin");
  const c = courseOf(body.course_code as string);
  if (!c || c.status !== "Active") throw invalid("course_code", "課程不存在或已刪除");
  const o: MOffering = { offering_id: db.seq.offering++, course_code: c.course_code, academic_year: 0, term: 1, serial_no: "", class_code: null, offering_course_name: "", instructor_ids: [], status: "Active", schedule_text: null, location_text: null };
  offeringFields(o, { instructor_ids: undefined, ...body });
  if (!o.academic_year) throw invalid("academic_year", "必填");
  const sameTerm = db.offerings.find((x) => x.course_code === c.course_code && x.academic_year === o.academic_year && x.term === o.term);
  const name = typeof body.offering_course_name === "string" ? body.offering_course_name.trim() : "";
  if (sameTerm) {
    if (name && name !== sameTerm.offering_course_name) throw conflict("name_conflict", sameTerm.offering_course_name, [{ field: "offering_course_name", message: sameTerm.offering_course_name }]);
    o.offering_course_name = sameTerm.offering_course_name;
  } else {
    if (!name) throw invalid("offering_course_name", "這門課在該學期還沒有課名，必填");
    o.offering_course_name = name;
  }
  if (db.offerings.some((x) => x.academic_year === o.academic_year && x.term === o.term && x.serial_no === o.serial_no)) throw conflict("duplicate", "已存在", [{ field: "serial_no", message: "該學期已有這個流水號" }]);
  db.offerings.push(o);
  emit({ event: "course.changed", data: { course_code: c.course_code } });
  return [201, { offering_id: o.offering_id }];
});
on("PATCH", "/admin/offerings/:id", ({ params, body }) => {
  viewerFor("admin");
  const o = offeringById(Number(params[0]));
  if (o.status !== "Active") throw conflict("state_conflict", "請先恢復再修改");
  offeringFields(o, body);
  if (typeof body.offering_course_name === "string" && body.offering_course_name.trim()) {
    const name = body.offering_course_name.trim();
    db.offerings.filter((x) => x.course_code === o.course_code && x.academic_year === o.academic_year && x.term === o.term).forEach((x) => (x.offering_course_name = name));
  }
  emit({ event: "course.changed", data: { course_code: o.course_code } });
  return { offering_id: o.offering_id };
});
on("PUT", "/admin/departments/:code/status", ({ params, body }) => {
  viewerFor("admin");
  const d = db.departments.find((x) => x.dept_code === decodeURIComponent(params[0]));
  if (!d) throw notFound();
  const status = body.status;
  if (status !== "Active" && status !== "Deleted") throw invalid("status", "狀態不正確");
  if (d.status === status) throw conflict("state_conflict", "已是該狀態");
  if (status === "Deleted" && db.courses.some((c) => c.dept_code === d.dept_code && c.status === "Active")) throw conflict("state_conflict", "系所底下仍有使用中的課程");
  d.status = status;
  emit({ event: "department.changed", data: { dept_code: d.dept_code } });
  return { dept_code: d.dept_code, status };
});
on("PUT", "/admin/instructors/:id/status", ({ params, body }) => {
  viewerFor("admin");
  const i = db.instructors.find((x) => x.instructor_id === Number(params[0]));
  if (!i) throw notFound();
  const status = body.status;
  if (status !== "Active" && status !== "Deleted") throw invalid("status", "狀態不正確");
  if (i.status === status) throw conflict("state_conflict", "已是該狀態");
  if (status === "Deleted" && db.offerings.some((o) => o.instructor_ids.includes(i.instructor_id))) throw conflict("state_conflict", "這位教師仍參與班次");
  if (status === "Active" && i.dept_code && db.departments.find((d) => d.dept_code === i.dept_code)?.status === "Deleted") throw conflict("state_conflict", "所屬系所已刪除");
  i.status = status;
  emit({ event: "instructor.changed", data: { instructor_id: i.instructor_id } });
  return { instructor_id: i.instructor_id, status };
});
on("PUT", "/admin/courses/:code/status", ({ params, body }) => {
  viewerFor("admin");
  const c = courseOf(decodeURIComponent(params[0]));
  if (!c) throw notFound();
  const status = body.status;
  if (status !== "Active" && status !== "Deleted") throw invalid("status", "狀態不正確");
  if (c.status === status) throw conflict("state_conflict", "已是該狀態");
  if (status === "Deleted") {
    if (db.offerings.some((o) => o.course_code === c.course_code)) throw conflict("state_conflict", "這門課仍有班次");
    if (c.merged_into || db.courses.some((x) => x.merged_into === c.course_code)) throw conflict("state_conflict", "這門課有整併關係");
  } else if (db.departments.find((d) => d.dept_code === c.dept_code)?.status === "Deleted") {
    throw conflict("state_conflict", "所屬系所已刪除");
  }
  c.status = status;
  emit({ event: "course.changed", data: { course_code: c.course_code } });
  return { course_code: c.course_code, status };
});
on("PUT", "/admin/offerings/:id/status", ({ params, body }) => {
  viewerFor("admin");
  const o = offeringById(Number(params[0]));
  const status = body.status;
  if (status !== "Active" && status !== "Cancelled") throw invalid("status", "狀態不正確");
  if (o.status === status) throw conflict("state_conflict", "已是該狀態");
  if (status === "Active" && courseOf(o.course_code)?.status === "Deleted") throw conflict("state_conflict", "課程已刪除");
  o.status = status;
  emit({ event: "course.changed", data: { course_code: o.course_code } });
  return { offering_id: o.offering_id, status };
});

// API-57～59 帳號管理與摘要
function targetUser(name: string, self: MUser) {
  const u = db.users.find((x) => x.username.toLowerCase() === decodeURIComponent(name).toLowerCase());
  if (!u) throw notFound("找不到這個使用者");
  if (u.username === "system") throw invalid("username", "不能對 system 帳號操作");
  if (u.user_id === self.user_id) throw invalid("username", "不能對自己操作");
  return u;
}
on("PUT", "/admin/users/:name/status", ({ params, body }) => {
  const v = viewerFor("admin");
  const u = targetUser(params[0], v.user!);
  const status = body.status;
  if (status !== "Active" && status !== "Suspended") throw invalid("status", "狀態不正確");
  if (u.status === "Deleted" || u.status === status) throw conflict("state_conflict", "不允許的狀態變更");
  u.status = status;
  return { user_id: u.user_id, username: u.username, account_status: u.status };
});
on("POST", "/admin/users/:name/admin", ({ params }) => {
  const v = viewerFor("admin");
  const u = targetUser(params[0], v.user!);
  if (u.admin_id !== null) throw conflict("duplicate", "已是 Admin", [{ field: "username", message: "已是 Admin" }]);
  if (u.status !== "Active") throw conflict("state_conflict", "對象不是使用中的帳號");
  u.admin_id = db.seq.admin++;
  return [201, { user_id: u.user_id, admin_id: u.admin_id }];
});
on("POST", "/admin/courses/:code/ai-summary", ({ params }) => {
  viewerFor("admin");
  requireQuery("U02");
  const c = courseOf(decodeURIComponent(params[0]));
  if (!c) throw notFound();
  if (c.merged_into) throw conflict("state_conflict", "課程已併入他課，不生成摘要");
  setTimeout(() => {
    c.ai_summary = `（模擬的 AI 摘要）${c.course_name}目前有 ${publishedRemarksOfCourse(c.course_code).length} 篇已公開評價。`;
    c.ai_summary_updated_at = now();
    subscribers.forEach((fn) => fn({ event: "course.changed", data: { course_code: c.course_code } }));
  }, 1500);
  return [202, { course_code: c.course_code, queued: true }];
});

// API-60 分析：模擬資料只示範欄位與版面，數字是固定的虛構值（X01 的排名、口碑落差與排序依查詢定義由虛構值算出）
on("GET", "/admin/analytics/:id", ({ params, q }) => {
  viewerFor("admin");
  const id = params[0] as AnalyticsId;
  if (!["X01", "X02", "X03", "X04", "X05", "N01", "N02"].includes(id)) throw notFound("沒有這個分析報表");
  requireQuery(id);
  const p = Object.fromEntries(q.entries());
  return { query_id: id, params: p, items: analyticsMock(id, p) };
});

/** X01 的基礎值（虛構）：已公開評價數、甜度平均、有成績的班次數與 A 以上比例 */
const X01_BASE = [
  { course_code: "CHIN1001", course_name: "大一國文：文學與人生", dept_code: "1010", remark_count: 9, avg_sweetness: 4.33, graded_offering_count: 1, high_grade_pct: 80 },
  { course_code: "IM3009", course_name: "資料庫管理", dept_code: "7050", remark_count: 7, avg_sweetness: 3.86, graded_offering_count: 4, high_grade_pct: 37 },
  { course_code: "CSIE3010", course_name: "資料庫系統概論", dept_code: "9020", remark_count: 17, avg_sweetness: 3.24, graded_offering_count: 1, high_grade_pct: 47.38 },
  { course_code: "EE2001", course_name: "電路學", dept_code: "9010", remark_count: 6, avg_sweetness: 2.83, graded_offering_count: 1, high_grade_pct: 40 },
];

const round4 = (v: number) => Math.round(v * 10_000) / 10_000;

/**
 * 依 query_catalog X01 算出排名與口碑落差（P8-r6 建議 3）：
 * 要求 1 的 min_remarks、dept_code 篩選；要求 3 的百分位（名次 − 1）÷（課程數 − 1），同值同名次，只有一門課時為 0，
 * 四捨五入到小數第四位；要求 4 的 gap；要求 5 的方向、排序與 limit。
 */
function x01Mock(p: Record<string, string>): Record<string, string | number | null>[] {
  const minRemarks = Number(p.min_remarks ?? 3) || 0;
  const courses = X01_BASE.filter((c) => c.remark_count >= Math.max(1, minRemarks) && (!p.dept_code || c.dept_code === p.dept_code));
  const rankPct = (values: number[], v: number) =>
    values.length <= 1 ? 0 : round4(values.filter((x) => x < v).length / (values.length - 1));
  const sweet = courses.map((c) => c.avg_sweetness);
  const high = courses.map((c) => c.high_grade_pct);
  const rows = courses.map((c) => {
    const sweetness_rank_pct = rankPct(sweet, c.avg_sweetness);
    const high_grade_rank_pct = rankPct(high, c.high_grade_pct);
    return { ...c, sweetness_rank_pct, high_grade_rank_pct, gap: round4(sweetness_rank_pct - high_grade_rank_pct) };
  });
  const direction = p.direction ?? "both";
  const kept = rows.filter((r) => (direction === "over" ? r.gap > 0 : direction === "under" ? r.gap < 0 : true));
  const key = (r: (typeof rows)[number]) => (direction === "over" ? -r.gap : direction === "under" ? r.gap : -Math.abs(r.gap));
  kept.sort((a, b) => key(a) - key(b) || (a.course_code < b.course_code ? -1 : a.course_code > b.course_code ? 1 : 0));
  const limit = Number(p.limit ?? 20) || 20;
  return kept.slice(0, limit).map((r) => ({
    course_code: r.course_code,
    course_name: r.course_name,
    dept_code: r.dept_code,
    remark_count: r.remark_count,
    avg_sweetness: r.avg_sweetness,
    sweetness_rank_pct: r.sweetness_rank_pct,
    graded_offering_count: r.graded_offering_count,
    high_grade_pct: r.high_grade_pct,
    high_grade_rank_pct: r.high_grade_rank_pct,
    gap: r.gap,
  }));
}

function analyticsMock(id: AnalyticsId, p: Record<string, string>): Record<string, string | number | null>[] {
  switch (id) {
    case "X01":
      return x01Mock(p);
    case "X02":
      return [
        { instructor_id: 107, instructor_name: "黃志明", academic_year: 113, term: 1, remark_count: 8, avg_quality: 4.13, prev_avg_quality: null, delta: null, moving_avg_3: 4.13, cumulative_avg: 4.13 },
        { instructor_id: 107, instructor_name: "黃志明", academic_year: 114, term: 1, remark_count: 11, avg_quality: 4.45, prev_avg_quality: 4.13, delta: 0.32, moving_avg_3: 4.29, cumulative_avg: 4.32 },
        { instructor_id: 108, instructor_name: "吳雅婷", academic_year: 113, term: 1, remark_count: 9, avg_quality: 4.44, prev_avg_quality: null, delta: null, moving_avg_3: 4.44, cumulative_avg: 4.44 },
        { instructor_id: 108, instructor_name: "吳雅婷", academic_year: 113, term: 2, remark_count: 4, avg_quality: 3.75, prev_avg_quality: 4.44, delta: -0.69, moving_avg_3: 4.1, cumulative_avg: 4.23 },
        { instructor_id: 108, instructor_name: "吳雅婷", academic_year: 113, term: 3, remark_count: 3, avg_quality: 4, prev_avg_quality: 3.75, delta: 0.25, moving_avg_3: 4.06, cumulative_avg: 4.19 },
      ];
    case "X03":
      return [
        { dept_code: "1010", dept_name: "中國文學系", college_name: "文學院", course_count: 1, covered_course_count: 1, coverage_ratio: 1, remark_count: 9, internal_count: 9, external_count: 0, like_count: 61, comment_count: 0, bookmark_count: 2, interactions_per_remark: 7, coverage_rank: 1 },
        { dept_code: "9020", dept_name: "資訊工程學系", college_name: "電機資訊學院", course_count: 2, covered_course_count: 2, coverage_ratio: 1, remark_count: 33, internal_count: 32, external_count: 1, like_count: 230, comment_count: 4, bookmark_count: 9, interactions_per_remark: 7.36, coverage_rank: 1 },
        { dept_code: "7050", dept_name: "資訊管理學系", college_name: "管理學院", course_count: 2, covered_course_count: 1, coverage_ratio: 0.5, remark_count: 7, internal_count: 4, external_count: 3, like_count: 42, comment_count: 4, bookmark_count: 3, interactions_per_remark: 7, coverage_rank: 3 },
        { dept_code: "7030", dept_name: "財務金融學系", college_name: "管理學院", course_count: 1, covered_course_count: 0, coverage_ratio: 0, remark_count: 0, internal_count: 0, external_count: 0, like_count: 0, comment_count: 0, bookmark_count: 0, interactions_per_remark: null, coverage_rank: 4 },
      ];
    case "X04":
      return [
        { period_start: "2025-11-16T16:00:00Z", item_type: "remark", decided_count: 6, approved_count: 5, approve_rate: 0.8333, median_latency_hours: 20.5, p90_latency_hours: 41.2, backlog_at_end: 2 },
        { period_start: "2025-11-16T16:00:00Z", item_type: "grade", decided_count: 2, approved_count: 2, approve_rate: 1, median_latency_hours: 30, p90_latency_hours: 45.6, backlog_at_end: 1 },
        { period_start: "2025-11-23T16:00:00Z", item_type: "remark", decided_count: 3, approved_count: 2, approve_rate: 0.6667, median_latency_hours: 12.25, p90_latency_hours: 26, backlog_at_end: 3 },
        { period_start: "2025-11-23T16:00:00Z", item_type: "grade", decided_count: 0, approved_count: 0, approve_rate: null, median_latency_hours: null, p90_latency_hours: null, backlog_at_end: 3 },
      ];
    case "X05":
      return [
        { tag_a: "作業多", tag_b: "很硬", pair_count: 6, tag_a_count: 12, tag_b_count: 9, lift: 2.5, avg_score_with_pair: 3.42, avg_score_overall: 3.71, score_diff: -0.29 },
        { tag_a: "推薦", tag_b: "給分甜", pair_count: 5, tag_a_count: 10, tag_b_count: 11, lift: 2.05, avg_score_with_pair: 4.15, avg_score_overall: 3.71, score_diff: 0.44 },
        { tag_a: "分組報告", tag_b: "點名", pair_count: 3, tag_a_count: 14, tag_b_count: 8, lift: 1.21, avg_score_with_pair: 3.6, avg_score_overall: 3.71, score_diff: -0.11 },
      ];
    case "N01":
      return [
        { q_norm: "機器學習導論", zero_result_count: 41, search_count: 44, zero_ratio: 0.9318, distinct_visitors: 33, last_searched_at: "2025-11-30T21:04:00+08:00", last_result_count: 0 },
        { q_norm: "通識 a8", zero_result_count: 18, search_count: 18, zero_ratio: 1, distinct_visitors: 15, last_searched_at: "2025-11-29T10:12:00+08:00", last_result_count: 0 },
        { q_norm: "體育 羽球", zero_result_count: 9, search_count: 12, zero_ratio: 0.75, distinct_visitors: 8, last_searched_at: "2025-11-28T08:40:00+08:00", last_result_count: 0 },
      ];
    case "N02":
      return [
        { course_code: "FIN3001", course_name: "財務管理", dept_name: "財務金融學系", distinct_visitors: 420, view_count: 611, published_remark_count: 0, recent_remark_count: 0, visitors_per_remark: null, rank: 1 },
        { course_code: "MATH1201", course_name: "微積分甲（上）", dept_name: "數學系", distinct_visitors: 388, view_count: 702, published_remark_count: 2, recent_remark_count: 2, visitors_per_remark: 194, rank: 2 },
        { course_code: "ME3003", course_name: "熱力學", dept_name: "機械工程學系", distinct_visitors: 150, view_count: 233, published_remark_count: 3, recent_remark_count: 1, visitors_per_remark: 50, rank: 3 },
      ];
  }
}

// ── 入口 ─────────────────────────────────────────────────────────────

function delay(): Promise<void> {
  const raw = storage("local")?.getItem("ntucdb_mock_delay");
  const ms = raw === null || raw === undefined ? 120 : Number(raw) || 0;
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function handleMockRequest(method: string, path: string, body: unknown): Promise<{ status: number; body: unknown }> {
  await delay();
  const url = new URL(path, "http://mock.invalid");
  for (const [m, re, handler] of routes) {
    if (m !== method) continue;
    const match = re.exec(url.pathname);
    if (!match) continue;
    try {
      const result = handler({ params: match.slice(1), q: url.searchParams, body: (body ?? {}) as Body });
      if (Array.isArray(result) && result.length === 2 && typeof result[0] === "number") {
        return { status: result[0], body: structuredClone(result[1]) };
      }
      return { status: 200, body: structuredClone(result) };
    } catch (e) {
      if (e instanceof HttpError) {
        return { status: e.status, body: { error: { code: e.code, message: e.message, query_id: e.queryId, details: e.details } } };
      }
      console.error(e);
      return { status: 500, body: { error: { code: "internal_error", message: "模擬後端發生錯誤", query_id: null, details: [] } } };
    }
  }
  return { status: 404, body: { error: { code: "not_found", message: "沒有這個端點", query_id: null, details: [] } } };
}
