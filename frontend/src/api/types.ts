// API 回應的型別，欄位名稱依 docs/spec/api_spec.md。
// P7 只定義預覽頁用到的部分（API-07、API-10～14），其餘在 P8 補上。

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

/** api_spec 1.2 OfferingBrief */
export interface OfferingBrief extends AcademicTerm {
  offering_id: number;
  serial_no: string;
  class_code: string;
  offering_course_name: string;
  instructors: Instructor[];
}

/** API-07 系所列表的一筆 */
export interface DepartmentItem {
  dept_code: string;
  dept_name: string;
  college_name: string;
  status: "Active" | "Deleted";
  course_count: number;
}

/** 四項平均與總平均；沒有已公開評價時為 null */
export interface ScoreAverages {
  quality: number | null;
  coolness: number | null;
  sweetness: number | null;
  substance: number | null;
  avg_score: number | null;
}

/** api_spec 1.2 Scores：單篇評價的分數 */
export interface Scores {
  quality: number;
  coolness: number;
  sweetness: number;
  substance: number;
  avg_score: number;
}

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

/** API-11 課程基本資料與 AI 摘要 */
export interface CourseDetail {
  course_code: string;
  course_identifier: string;
  course_name: string;
  credits: number;
  status: "Active" | "Deleted";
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

/** API-12 歷年開課班次的一筆 */
export interface OfferingItem extends OfferingBrief {
  status: "Active" | "Cancelled";
  schedule_text: string | null;
  location_text: string | null;
  remark_count: number;
  avg_score: number | null;
  has_grade_report: boolean;
}

export type LinkStatus = "Active" | "Broken" | "Removed";

/** api_spec 1.2 RemarkItem（預覽頁用到的欄位） */
export interface RemarkItem {
  remark_id: number;
  kind: "internal" | "external";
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
  published_at: string;
  updated_at: string;
  author_display: string | null;
  is_mine: boolean;
  content: string | null;
  article: {
    article_id: number;
    platform: "PTT" | "Dcard";
    title: string;
    url: string;
    posted_at: string;
    link_status: LinkStatus;
  } | null;
}

export type GradeKey =
  | "a_plus"
  | "a"
  | "a_minus"
  | "b_plus"
  | "b"
  | "b_minus"
  | "c_plus"
  | "c"
  | "c_minus"
  | "f";

/** API-14 一份成績資料 */
export interface GradeReport {
  report_id: number;
  class_size: number | null;
  pct: Record<GradeKey, number | null>;
  submitted_at: string;
  is_latest: boolean;
}

/** API-14 一個班次的成績 */
export interface OfferingGrades {
  offering: OfferingBrief;
  reports: GradeReport[];
}
