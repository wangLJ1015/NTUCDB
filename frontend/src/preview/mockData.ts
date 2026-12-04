// 預覽頁的模擬資料。課名、教師、評價都是虛構的，只用來示範版面與特殊狀態（藍圖 3.0.14 UI-5）。
// 欄位依 docs/spec/api_spec.md 的回應格式，P8 可以沿用同一份資料做元件測試。
import type {
  CourseDetail,
  DepartmentItem,
  CourseSearchItem,
  OfferingBrief,
  OfferingGrades,
  OfferingItem,
  RemarkItem,
} from "../api/types";

/** 每個情境對應課程頁需要的四個 API 回應；值為字串時表示該區塊的查詢尚未完成（501） */
export interface CoursePreviewCase {
  label: string;
  note: string;
  course: CourseDetail;
  offerings: OfferingItem[] | string;
  remarks: RemarkItem[] | string;
  grades: OfferingGrades[] | string;
}

// ── 一般情境：資料庫管理 ────────────────────────────────────────────

const chen = { instructor_id: 101, instructor_name: "陳怡安" };
const lin = { instructor_id: 102, instructor_name: "林柏宏" };

function offering(
  id: number,
  year: number,
  term: 1 | 2 | 3,
  classCode: string,
  name: string,
  instructors: OfferingBrief["instructors"],
): OfferingBrief {
  return {
    offering_id: id,
    academic_year: year,
    term,
    serial_no: String(30000 + id),
    class_code: classCode,
    offering_course_name: name,
    instructors,
  };
}

const dbm1141 = offering(1, 114, 1, "01", "資料庫管理", [chen]);
const dbm1131 = offering(2, 113, 1, "01", "資料庫管理", [chen]);
const dbm1122 = offering(3, 112, 2, "02", "資料庫管理", [lin]);
const dbm1121 = offering(4, 112, 1, "01", "資料庫管理", [chen]);
const dbm1111 = offering(5, 111, 1, "01", "資料庫系統", [lin]);
const dbm1101 = offering(6, 110, 1, "01", "資料庫系統", [lin]);

const dbmOfferings: OfferingItem[] = [
  { ...dbm1141, status: "Active", schedule_text: "三 7–9", location_text: "管二 103", remark_count: 2, avg_score: 4.1, has_grade_report: false },
  { ...dbm1131, status: "Active", schedule_text: "三 7–9", location_text: "管二 103", remark_count: 9, avg_score: 4.0, has_grade_report: true },
  { ...dbm1122, status: "Cancelled", schedule_text: "四 2–4", location_text: "管一 201", remark_count: 0, avg_score: null, has_grade_report: false },
  { ...dbm1121, status: "Active", schedule_text: "三 7–9", location_text: "管二 103", remark_count: 6, avg_score: 3.8, has_grade_report: true },
  { ...dbm1111, status: "Active", schedule_text: "二 6–8", location_text: "管二 204", remark_count: 4, avg_score: 3.6, has_grade_report: true },
  { ...dbm1101, status: "Active", schedule_text: "二 6–8", location_text: "管二 204", remark_count: 0, avg_score: null, has_grade_report: true },
];

function remark(partial: Partial<RemarkItem> & Pick<RemarkItem, "remark_id" | "offering" | "scores">): RemarkItem {
  return {
    kind: "internal",
    course_code: "IM3009",
    course_name: "資料庫管理",
    score_source: "User",
    is_ai_generated: false,
    tags: [],
    like_count: 0,
    comment_count: 0,
    liked_by_me: false,
    bookmarked_by_me: false,
    published_at: "2025-01-10T12:00:00+08:00",
    updated_at: "2025-01-10T12:00:00+08:00",
    author_display: null,
    is_mine: false,
    content: null,
    article: null,
    ...partial,
  };
}

const dbmRemarks: RemarkItem[] = [
  remark({
    remark_id: 9001,
    offering: dbm1131,
    scores: { quality: 4, coolness: 3, sweetness: 4, substance: 5, avg_score: 4 },
    author_display: "匿名",
    like_count: 24,
    comment_count: 3,
    tags: ["作業多", "分組報告"],
    content:
      "每週的 SQL 作業很練功，助教在課程網回覆很快。期末專案要從 ER 圖做到能跑的網站，做完對整個系統很有感。",
  }),
  remark({
    remark_id: 9002,
    offering: dbm1121,
    scores: { quality: 5, coolness: 2, sweetness: 3, substance: 5, avg_score: 3.75 },
    author_display: "mingyu",
    like_count: 11,
    content: "考試偏重正規化和交易隔離等級，考古題有幫助，但只背題目會在申論題吃虧。",
  }),
  remark({
    remark_id: 9003,
    offering: dbm1141,
    scores: { quality: 4, coolness: 4, sweetness: 4, substance: 4, avg_score: 4 },
    author_display: "已刪除的使用者",
    like_count: 2,
    content: "組員分工會直接影響成績，開學第一週就找好人。",
  }),
  remark({
    remark_id: 9004,
    offering: dbm1111,
    scores: { quality: 3, coolness: 3, sweetness: 4, substance: 4, avg_score: 3.5 },
    author_display: "匿名",
    like_count: 5,
    content:
      "那年課名還叫資料庫系統，內容偏理論，作業是手寫關聯代數。現在聽說改成實作導向，參考價值可能有限，但正規化的部分講得非常清楚，推薦想打底的人。",
  }),
];

const dbmExternal: RemarkItem[] = [
  remark({
    remark_id: 9101,
    kind: "external",
    offering: dbm1131,
    scores: { quality: 5, coolness: 3, sweetness: 4, substance: 5, avg_score: 4.25 },
    score_source: "AI",
    is_ai_generated: true,
    article: {
      article_id: 501,
      platform: "PTT",
      title: "[評價] 113-1 陳怡安 資料庫管理",
      url: "https://www.ptt.cc/bbs/NTUcourse/M.1700000000.A.001.html",
      posted_at: "2025-01-20T21:14:00+08:00",
      link_status: "Active",
    },
  }),
  remark({
    remark_id: 9102,
    kind: "external",
    offering: dbm1121,
    scores: { quality: 4, coolness: 2, sweetness: 3, substance: 5, avg_score: 3.5 },
    score_source: "AI",
    is_ai_generated: true,
    article: {
      article_id: 502,
      platform: "PTT",
      title: "[心得] 期末專案分組血淚",
      url: "https://www.ptt.cc/bbs/NTUcourse/M.1680000000.A.002.html",
      posted_at: "2024-01-15T10:02:00+08:00",
      link_status: "Broken",
    },
  }),
  remark({
    remark_id: 9103,
    kind: "external",
    offering: dbm1131,
    scores: { quality: 4, coolness: 3, sweetness: 4, substance: 4, avg_score: 3.75 },
    score_source: "Admin",
    is_ai_generated: false,
    article: {
      article_id: 503,
      platform: "Dcard",
      title: "資管系必修資料庫管理修課心得",
      url: "https://www.dcard.tw/f/ntu/p/250000001",
      posted_at: "2025-02-02T18:40:00+08:00",
      link_status: "Active",
    },
  }),
];

const dbmGrades: OfferingGrades[] = [
  {
    offering: dbm1131,
    reports: [
      {
        report_id: 71,
        class_size: 87,
        pct: { a_plus: 18, a: 25, a_minus: 20, b_plus: 14, b: 10, b_minus: 5, c_plus: 3, c: 2, c_minus: 1, f: 2 },
        submitted_at: "2025-02-10T09:00:00+08:00",
        is_latest: true,
      },
    ],
  },
  {
    offering: dbm1121,
    reports: [
      {
        report_id: 64,
        class_size: 92,
        pct: { a_plus: 12, a: 22, a_minus: 21.5, b_plus: 17.5, b: 11, b_minus: 7, c_plus: 4, c: 2, c_minus: 1, f: 2 },
        submitted_at: "2024-02-08T09:00:00+08:00",
        is_latest: true,
      },
    ],
  },
  {
    offering: dbm1111,
    reports: [
      {
        report_id: 52,
        class_size: null,
        pct: { a_plus: 12, a: 18, a_minus: 16, b_plus: 15, b: 13, b_minus: 8, c_plus: null, c: null, c_minus: null, f: 4 },
        submitted_at: "2023-02-11T09:00:00+08:00",
        is_latest: true,
      },
    ],
  },
  {
    offering: dbm1101,
    reports: [
      {
        report_id: 40,
        class_size: null,
        pct: { a_plus: null, a: 30, a_minus: null, b_plus: null, b: null, b_minus: null, c_plus: null, c: null, c_minus: null, f: null },
        submitted_at: "2022-02-11T09:00:00+08:00",
        is_latest: true,
      },
    ],
  },
];

const typical: CoursePreviewCase = {
  label: "一般",
  note: "資料齊全：AI 摘要、匿名與已刪除使用者的評價、AI 生成的站外評價、原文連結失效、已停開的班次、併入本課的舊課程；較早的成績只有部分等第。",
  course: {
    course_code: "IM3009",
    course_identifier: "403 34110",
    course_name: "資料庫管理",
    credits: 3,
    status: "Active",
    dept: { dept_code: "7050", dept_name: "資訊管理學系", college_name: "管理學院" },
    redirect_to: null,
    merged_from: [{ course_code: "IM5011", course_name: "資料庫系統" }],
    avg: { quality: 4.3, coolness: 3.1, sweetness: 3.8, substance: 4.5, avg_score: 3.9 },
    internal_count: 4,
    external_count: 3,
    ai_summary:
      "多數修課者認為每週 SQL 作業份量重但很練功，期末要分組實作完整系統；考試偏重正規化與交易。近三年給分逐漸變寬，A 以上由 46% 增加到 63%。也有人提醒組員分工會直接影響成績，建議開學第一週就找好組員。",
    ai_summary_updated_at: "2025-11-28T03:00:00+08:00",
    last_offered: { academic_year: 114, term: 1 },
    is_recently_offered: true,
  },
  offerings: dbmOfferings,
  remarks: [...dbmRemarks, ...dbmExternal],
  grades: dbmGrades,
};

// ── 資料不足情境：近期未開課、尚未產生摘要、評價查詢未完成 ─────────────

const greek = offering(21, 110, 2, "01", "古典希臘文（一）", [{ instructor_id: 201, instructor_name: "周文" }]);

const sparse: CoursePreviewCase = {
  label: "資料不足",
  note: "近期未開課、尚未產生摘要、評價區塊等待查詢 U04、成績只有部分等第有資料。",
  course: {
    course_code: "FL2045",
    course_identifier: "102 21450",
    course_name: "古典希臘文（一）",
    credits: 2,
    status: "Active",
    dept: { dept_code: "1020", dept_name: "外國語文學系", college_name: "文學院" },
    redirect_to: null,
    merged_from: [],
    avg: { quality: 4.5, coolness: 2, sweetness: 3.5, substance: 4, avg_score: 3.5 },
    internal_count: 2,
    external_count: 0,
    ai_summary: null,
    ai_summary_updated_at: null,
    last_offered: { academic_year: 110, term: 2 },
    is_recently_offered: false,
  },
  offerings: [
    { ...greek, status: "Active", schedule_text: "五 3–4", location_text: "文學院 23", remark_count: 2, avg_score: 3.5, has_grade_report: true },
  ],
  remarks: "U04",
  grades: [
    {
      offering: greek,
      reports: [
        {
          report_id: 12,
          class_size: null,
          pct: { a_plus: 30, a: 25, a_minus: null, b_plus: 15, b: null, b_minus: null, c_plus: null, c: null, c_minus: null, f: 4 },
          submitted_at: "2022-07-01T09:00:00+08:00",
          is_latest: true,
        },
      ],
    },
  ],
};

// ── 極長內容情境：長課名、多位教師、長短評價、沒有成績與站外文章 ──────

const longName = "永續發展與社會創新跨領域實作專題：從在地社區行動到全球氣候治理的系統思考（一）";
const longOffering = offering(31, 114, 1, "01", longName, [
  { instructor_id: 301, instructor_name: "歐陽可馨" },
  { instructor_id: 302, instructor_name: "Alexander Montgomery-Whitfield" },
  { instructor_id: 303, instructor_name: "司徒振宇" },
]);

const longCase: CoursePreviewCase = {
  label: "極長內容",
  note: "極長課名與教師名、極長與極短的評價、還沒有成績資料，也沒有站外文章。",
  course: {
    course_code: "IPCS50120",
    course_identifier: "Z01 E0120",
    course_name: longName,
    credits: 3,
    status: "Active",
    dept: { dept_code: "Z010", dept_name: "共同教育中心永續發展與社會創新學分學程", college_name: "共同教育中心" },
    redirect_to: null,
    merged_from: [],
    avg: { quality: 3.5, coolness: 4.5, sweetness: 4, substance: 3, avg_score: 3.8 },
    internal_count: 2,
    external_count: 0,
    ai_summary: "評價很少，目前只能看出課程以分組實作為主、出席要求寬鬆。",
    ai_summary_updated_at: "2025-12-01T03:00:00+08:00",
    last_offered: { academic_year: 114, term: 1 },
    is_recently_offered: true,
  },
  offerings: [
    { ...longOffering, status: "Active", schedule_text: "一 6–9", location_text: "共同教學館 204", remark_count: 2, avg_score: 3.8, has_grade_report: false },
  ],
  remarks: [
    remark({
      remark_id: 9301,
      course_code: "IPCS50120",
      course_name: longName,
      offering: longOffering,
      scores: { quality: 3, coolness: 5, sweetness: 4, substance: 2, avg_score: 3.5 },
      author_display: "a_very_long_username_for_layout_test",
      like_count: 1,
      content:
        "這門課是三位老師合開，每一週由不同老師負責，主題從社區營造、循環經濟一路講到國際氣候協商。上課形式以小組討論為主，每組要找一個在地社區合作，學期中要實地拜訪至少三次，並寫訪談紀錄。期末要交一份二十頁的行動方案，還要上台簡報給合作單位聽。老師們都很願意花時間討論，但三位老師的評分標準不太一樣，期中回饋有時候互相矛盾，需要自己整合。整體來說收穫很多，但時間成本很高，如果同學期還有其他重課，建議斟酌。交通費要自己出，有些社區在郊區，來回要兩個小時以上。",
    }),
    remark({
      remark_id: 9302,
      course_code: "IPCS50120",
      course_name: longName,
      offering: longOffering,
      scores: { quality: 4, coolness: 4, sweetness: 4, substance: 4, avg_score: 4 },
      author_display: "匿名",
      content: "推。",
    }),
  ],
  grades: [],
};

export const coursePreviewCases = { typical, sparse, long: longCase } as const;
export type CoursePreviewCaseKey = keyof typeof coursePreviewCases;

export function isCoursePreviewCase(value: string | null): value is CoursePreviewCaseKey {
  return value !== null && Object.hasOwn(coursePreviewCases, value);
}

// ── 搜尋結果 ──────────────────────────────────────────────────────

/** 搜尋的模擬資料另外帶舊課名，用來示範「原課名：…」（實際比對由查詢 U01 負責） */
export interface SearchMockItem extends Omit<CourseSearchItem, "matched_old_name"> {
  old_names: string[];
  /** 點進課程頁時使用的預覽情境；沒有對應情境的課程連到正式路徑（P8 實作） */
  preview_case?: CoursePreviewCaseKey;
}

function searchItem(
  partial: Omit<SearchMockItem, "top_tags" | "old_names"> & Partial<Pick<SearchMockItem, "top_tags" | "old_names">>,
): SearchMockItem {
  return { top_tags: [], old_names: [], ...partial };
}

export const searchMock: SearchMockItem[] = [
  searchItem({
    course_code: "IM3009",
    course_identifier: "403 34110",
    course_name: "資料庫管理",
    credits: 3,
    dept_code: "7050",
    dept_name: "資訊管理學系",
    avg: typical.course.avg,
    internal_count: 4,
    external_count: 3,
    top_tags: ["作業多", "分組報告", "給分甜"],
    old_names: ["資料庫系統"],
    last_offered: { academic_year: 114, term: 1 },
    is_recently_offered: true,
    preview_case: "typical",
  }),
  searchItem({
    course_code: "CSIE3010",
    course_identifier: "902 31000",
    course_name: "資料庫系統概論",
    credits: 3,
    dept_code: "9020",
    dept_name: "資訊工程學系",
    avg: { quality: 4.1, coolness: 2.4, sweetness: 3.2, substance: 4.7, avg_score: 3.6 },
    internal_count: 31,
    external_count: 14,
    top_tags: ["考試難", "很硬"],
    last_offered: { academic_year: 114, term: 1 },
    is_recently_offered: true,
  }),
  searchItem({
    course_code: "IM5020",
    course_identifier: "725 50200",
    course_name: "巨量資料分析與應用",
    credits: 3,
    dept_code: "7250",
    dept_name: "資訊管理學研究所",
    avg: { quality: 3.8, coolness: 3.6, sweetness: 4, substance: 3.4, avg_score: 3.7 },
    internal_count: 7,
    external_count: 2,
    top_tags: ["分組報告"],
    old_names: ["資料庫與資料探勘"],
    last_offered: { academic_year: 113, term: 2 },
    is_recently_offered: true,
  }),
  searchItem({
    course_code: "FL2045",
    course_identifier: "102 21450",
    course_name: "古典希臘文（一）",
    credits: 2,
    dept_code: "1020",
    dept_name: "外國語文學系",
    avg: sparse.course.avg,
    internal_count: 2,
    external_count: 0,
    last_offered: { academic_year: 110, term: 2 },
    is_recently_offered: false,
    preview_case: "sparse",
  }),
  searchItem({
    course_code: "IPCS50120",
    course_identifier: "Z01 E0120",
    course_name: longName,
    credits: 3,
    dept_code: "Z010",
    dept_name: "共同教育中心永續發展與社會創新學分學程",
    avg: longCase.course.avg,
    internal_count: 2,
    external_count: 0,
    top_tags: ["分組報告", "出席寬鬆", "實地訪談", "需要交通", "三師合授"],
    last_offered: { academic_year: 114, term: 1 },
    is_recently_offered: true,
    preview_case: "long",
  }),
  searchItem({
    course_code: "FIN3001",
    course_identifier: "703 30010",
    course_name: "財務管理",
    credits: 3,
    dept_code: "7030",
    dept_name: "財務金融學系",
    avg: { quality: null, coolness: null, sweetness: null, substance: null, avg_score: null },
    internal_count: 0,
    external_count: 0,
    last_offered: { academic_year: 114, term: 1 },
    is_recently_offered: true,
  }),
];

// ── 系所目錄（API-07）──────────────────────────────────────────────

function dept(dept_code: string, dept_name: string, college_name: string, course_count: number): DepartmentItem {
  return { dept_code, dept_name, college_name, status: "Active", course_count };
}

/** 首頁的系所目錄；課程數是虛構的 */
export const departmentsMock: DepartmentItem[] = [
  dept("1010", "中國文學系", "文學院", 186),
  dept("1020", "外國語文學系", "文學院", 241),
  dept("1030", "歷史學系", "文學院", 132),
  dept("2010", "數學系", "理學院", 158),
  dept("2020", "物理學系", "理學院", 144),
  dept("5010", "土木工程學系", "工學院", 203),
  dept("5020", "機械工程學系", "工學院", 197),
  dept("7030", "財務金融學系", "管理學院", 121),
  dept("7050", "資訊管理學系", "管理學院", 117),
  dept("7250", "資訊管理學研究所", "管理學院", 64),
  dept("9020", "資訊工程學系", "電機資訊學院", 229),
  dept("9010", "電機工程學系", "電機資訊學院", 312),
  dept("Z010", "共同教育中心永續發展與社會創新學分學程", "共同教育中心", 18),
];

export const deptOptions = departmentsMock.map(({ dept_code, dept_name }) => ({ dept_code, dept_name }));
