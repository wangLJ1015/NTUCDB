// API 回應與請求的型別，欄位名稱依 docs/spec/api_spec.md。

/** 1 上學期、2 下學期、3 暑期（data_dictionary COURSE_TERM） */
export type Term = 1 | 2 | 3;

export interface AcademicTerm {
  academic_year: number;
  term: Term;
}

export interface Instructor {
  instructor_id: number;
  instructor_name: string;
}

/** api_spec 1.4 OfferingBrief；單班課程的 class_code 為 null（data_dictionary COURSE_OFFERING） */
export interface OfferingBrief extends AcademicTerm {
  offering_id: number;
  serial_no: string;
  class_code: string | null;
  offering_course_name: string;
  instructors: Instructor[];
}

export type MasterStatus = "Active" | "Deleted";

export interface Page<T> {
  items: T[];
  limit: number;
  offset: number;
  has_more: boolean;
}

// ── 帳號（API-01～06） ──────────────────────────────────────────────

export type AccountStatus = "Active" | "Suspended" | "Deleted";

export interface CurrentUser {
  user_id: number;
  username: string;
  email: string;
  account_status: AccountStatus;
  is_admin: boolean;
  admin_id: number | null;
  created_at: string;
}

export interface MeResponse {
  user: CurrentUser | null;
}

export interface LoginResponse {
  user_id: number;
  username: string;
  is_admin: boolean;
}

// ── 主檔與搜尋（API-07～10） ────────────────────────────────────────

/** API-07 系所列表的一筆 */
export interface DepartmentItem {
  dept_code: string;
  dept_name: string;
  college_name: string;
  status: MasterStatus;
  course_count: number;
}

/** API-08 教師搜尋的一筆 */
export interface InstructorItem {
  instructor_id: number;
  instructor_name: string;
  dept_code: string | null;
  dept_name: string | null;
  status: MasterStatus;
  offering_count: number;
}

/** API-09 對應到的班次 */
export interface OfferingLookupItem extends OfferingBrief {
  course_code: string;
  course_name: string;
}

/** 四項平均與總平均；沒有已公開評價時為 null */
export interface ScoreAverages {
  quality: number | null;
  coolness: number | null;
  sweetness: number | null;
  substance: number | null;
  avg_score: number | null;
}

/** api_spec 1.4 Scores：單篇評價的分數 */
export interface Scores {
  quality: number;
  coolness: number;
  sweetness: number;
  substance: number;
  avg_score: number;
}

export type ScoreKey = "quality" | "coolness" | "sweetness" | "substance";

/** API-10 課程搜尋的一筆結果 */
export interface CourseSearchItem {
  course_code: string;
  course_identifier: string;
  course_name: string;
  credits: number;
  dept_code: string;
  dept_name: string;
  avg: ScoreAverages;
  internal_count: number;
  external_count: number;
  top_tags: string[];
  matched_old_name: string | null;
  last_offered: AcademicTerm | null;
  is_recently_offered: boolean;
}

export interface CourseSearchPage extends Page<CourseSearchItem> {
  search_event_id: string | null;
}

export type CourseSort = "avg_score" | "quality" | "coolness" | "sweetness" | "substance" | "remark_count" | "course_code";

// ── 課程頁（API-11～14） ────────────────────────────────────────────

/** API-11 課程基本資料與 AI 摘要 */
export interface CourseDetail {
  course_code: string;
  course_identifier: string;
  course_name: string;
  credits: number;
  status: MasterStatus;
  dept: { dept_code: string; dept_name: string; college_name: string };
  redirect_to: string | null;
  merged_from: { course_code: string; course_name: string }[];
  avg: ScoreAverages;
  internal_count: number;
  external_count: number;
  ai_summary: string | null;
  ai_summary_updated_at: string | null;
  last_offered: AcademicTerm | null;
  is_recently_offered: boolean;
}

export type OfferingStatus = "Active" | "Cancelled";

/** API-12 歷年開課班次的一筆 */
export interface OfferingItem extends OfferingBrief {
  status: OfferingStatus;
  schedule_text: string | null;
  location_text: string | null;
  remark_count: number;
  avg_score: number | null;
  has_grade_report: boolean;
}

export type LinkStatus = "Active" | "Broken" | "Removed";
export type Platform = "PTT" | "Dcard";
export type RemarkStatus = "Pending" | "Published" | "Rejected" | "Hidden" | "Deleted";
export type RemarkKind = "internal" | "external";

/** api_spec 1.4 RemarkItem */
export interface RemarkItem {
  remark_id: number;
  kind: RemarkKind;
  course_code: string;
  course_name: string;
  offering: OfferingBrief;
  scores: Scores;
  score_source: "User" | "AI" | "Admin";
  is_ai_generated: boolean;
  tags: string[];
  like_count: number;
  comment_count: number;
  liked_by_me: boolean;
  bookmarked_by_me: boolean;
  published_at: string | null;
  updated_at: string;
  author_display: string | null;
  is_mine: boolean;
  content: string | null;
  article: {
    article_id: number;
    platform: Platform;
    title: string;
    url: string;
    posted_at: string | null;
    link_status: LinkStatus;
  } | null;
}

export type RemarkSort = "newest" | "likes" | "avg_score";

export type GradeKey = "a_plus" | "a" | "a_minus" | "b_plus" | "b" | "b_minus" | "c_plus" | "c" | "c_minus" | "f";

export type GradePct = Record<GradeKey, number | null>;

/** API-14 一份成績資料 */
export interface GradeReport {
  report_id: number;
  class_size: number | null;
  pct: GradePct;
  submitted_at: string;
  is_latest: boolean;
}

/** API-14 一個班次的成績 */
export interface OfferingGrades {
  offering: OfferingBrief;
  reports: GradeReport[];
}

// ── 單篇評價與互動（API-15～26） ────────────────────────────────────

export type CommentStatus = "Visible" | "Hidden" | "Deleted";

export interface CommentItem {
  comment_id: number;
  user_display: string;
  content: string;
  status: CommentStatus;
  created_at: string;
  updated_at: string;
  is_mine: boolean;
}

/** API-15 */
export interface RemarkDetail extends RemarkItem {
  status: RemarkStatus;
  comments: CommentItem[];
}

export interface RemarkWriteResult {
  remark_id: number;
  status: RemarkStatus;
  updated_at: string;
}

export interface RemarkInput {
  quality: number;
  coolness: number;
  sweetness: number;
  substance: number;
  content: string;
  is_anonymous: boolean;
}

export type GradeReportStatus = "Pending" | "Published" | "Rejected";

// ── 我的頁面（API-27、28） ──────────────────────────────────────────

export type ActivityType = "remark" | "comment" | "grade";

export interface ActivityItem {
  item_type: ActivityType;
  item_id: number;
  remark_id: number | null;
  course_code: string;
  course_name: string;
  offering: { academic_year: number; term: Term; serial_no: string };
  status: string;
  is_anonymous: boolean | null;
  excerpt: string | null;
  created_at: string;
  updated_at: string;
}

export interface BookmarkItem {
  bookmarked_at: string;
  is_available: boolean;
  remark: RemarkItem | { remark_id: number };
}

// ── 管理（API-29～60） ─────────────────────────────────────────────

export interface ModerationBrief {
  action: string;
  action_at: string;
  reason: string | null;
}

/** API-29 */
export interface AdminRemarkItem extends RemarkItem {
  status: RemarkStatus;
  created_at: string;
  is_own: boolean;
  last_log: ModerationBrief | null;
}

/** API-39 */
export interface ArticleItem {
  article_id: number;
  platform: Platform;
  url: string;
  title: string;
  posted_at: string | null;
  crawled_at: string;
  is_multi_course: boolean;
  status: LinkStatus;
  review_count: number;
  reviewed_offerings: { offering_id: number; course_code: string; academic_year: number; term: Term }[];
  is_pending: boolean;
}

/** API-43 */
export interface AdminGradeItem {
  report_id: number;
  status: GradeReportStatus;
  offering: OfferingBrief & { course_code: string; course_name: string };
  class_size: number | null;
  pct: GradePct;
  submitter_display: string;
  submitted_at: string;
  is_own: boolean;
  current: { report_id: number; class_size: number | null; pct: GradePct } | null;
  max_abs_diff: number | null;
  published_count: number;
}

/** API-46 */
export interface LogItem {
  target_type: "remark" | "comment";
  log_id: number;
  action: string;
  reason: string | null;
  action_at: string;
  admin: { admin_id: number; username: string };
  remark: { remark_id: number; kind: RemarkKind; course_code: string; course_name: string };
  comment_id: number | null;
}

export interface MergeCounts {
  internal_count: number;
  external_count: number;
  published_remark_count: number;
  grade_report_count: number;
  comment_count: number;
  like_count: number;
}

/** API-47 */
export interface MergePreview {
  from: string;
  into: string;
  offerings: (OfferingBrief & MergeCounts)[];
  totals: MergeCounts;
}

export interface MergeResult {
  from: string;
  into: string;
  moved_offering_count: number;
  logged_remark_count: number;
}

export type AnalyticsId = "X01" | "X02" | "X03" | "X04" | "X05" | "N01" | "N02";

/** API-60：欄位依 query_catalog.md 各查詢的回傳欄位 */
export interface AnalyticsResult {
  query_id: AnalyticsId;
  params: Record<string, unknown>;
  items: Record<string, string | number | boolean | null>[];
}

// ── 同步（API-61） ──────────────────────────────────────────────────

export type ServerEvent =
  | { event: "remark.changed"; data: { remark_id: number; course_code: string } }
  | { event: "remark.liked"; data: { remark_id: number; course_code: string } }
  | { event: "comment.changed"; data: { remark_id: number; comment_id: number } }
  | { event: "grade.changed"; data: { course_code: string; offering_id: number } }
  | { event: "article.changed"; data: { article_id: number } }
  | { event: "course.changed"; data: { course_code: string } }
  | { event: "department.changed"; data: { dept_code: string } }
  | { event: "instructor.changed"; data: { instructor_id: number } }
  | { event: "queue.changed"; data: { queue: "remarks" | "grades" } };

export type ServerEventName = ServerEvent["event"];
