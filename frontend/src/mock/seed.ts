// 模擬後端的種子資料。課名、教師、使用者、評價都是虛構的，只用來在沒有後端時開發與跑 Playwright。
// 帳號密碼是只存在於模擬後端的測試值（MOCK_PASSWORD），不對應任何真實服務。
import type { AccountStatus, GradePct, LinkStatus, MasterStatus, OfferingStatus, Platform, RemarkKind, RemarkStatus, Term } from "../api/types";

/** 模擬後端的「目前學期」；正式環境由後端設定檔決定（api_spec 1.1） */
export const MOCK_CURRENT = { academic_year: 114, term: 1 as Term };
export const MOCK_PASSWORD = "ntucdb-demo";

export interface MUser {
  user_id: number;
  username: string;
  email: string;
  password: string;
  status: AccountStatus;
  admin_id: number | null;
  created_at: string;
}
export interface MDept {
  dept_code: string;
  dept_name: string;
  college_name: string;
  status: MasterStatus;
}
export interface MInstructor {
  instructor_id: number;
  instructor_name: string;
  dept_code: string | null;
  status: MasterStatus;
}
export interface MCourse {
  course_code: string;
  course_identifier: string;
  course_name: string;
  credits: number;
  dept_code: string;
  status: MasterStatus;
  merged_into: string | null;
  ai_summary: string | null;
  ai_summary_updated_at: string | null;
}
export interface MOffering {
  offering_id: number;
  course_code: string;
  academic_year: number;
  term: Term;
  serial_no: string;
  class_code: string | null;
  offering_course_name: string;
  instructor_ids: number[];
  status: OfferingStatus;
  schedule_text: string | null;
  location_text: string | null;
}
export interface MRemark {
  remark_id: number;
  kind: RemarkKind;
  offering_id: number;
  quality: number;
  coolness: number;
  sweetness: number;
  substance: number;
  score_source: "User" | "AI" | "Admin";
  tags: string[];
  status: RemarkStatus;
  author_id: number | null;
  is_anonymous: boolean;
  content: string | null;
  article_id: number | null;
  created_at: string;
  published_at: string | null;
  updated_at: string;
  likes: Set<number>;
  bookmarks: Map<number, string>;
}
export interface MComment {
  comment_id: number;
  remark_id: number;
  user_id: number;
  content: string;
  status: "Visible" | "Hidden" | "Deleted";
  created_at: string;
  updated_at: string;
}
export interface MGrade {
  report_id: number;
  offering_id: number;
  class_size: number | null;
  pct: GradePct;
  status: "Pending" | "Published" | "Rejected";
  submitter_id: number;
  submitted_at: string;
  reviewer_admin_id: number | null;
  reviewed_at: string | null;
}
export interface MArticle {
  article_id: number;
  platform: Platform;
  url: string;
  title: string;
  posted_at: string | null;
  crawled_at: string;
  is_multi_course: boolean;
  status: LinkStatus;
}
export interface MLog {
  target_type: "remark" | "comment";
  log_id: number;
  action: string;
  reason: string | null;
  action_at: string;
  admin_id: number;
  remark_id: number;
  comment_id: number | null;
}

export interface MockDb {
  users: MUser[];
  departments: MDept[];
  instructors: MInstructor[];
  courses: MCourse[];
  offerings: MOffering[];
  remarks: MRemark[];
  comments: MComment[];
  grades: MGrade[];
  articles: MArticle[];
  logs: MLog[];
  seq: Record<string, number>;
}

/** 固定種子的亂數，每次產生相同的資料 */
function rng(seed: number) {
  let s = seed;
  return () => {
    s = (s * 1103515245 + 12345) % 2147483648;
    return s / 2147483648;
  };
}

const pct = (values: (number | null)[]): GradePct => {
  const [a_plus, a, a_minus, b_plus, b, b_minus, c_plus, c, c_minus, f] = values;
  return { a_plus, a, a_minus, b_plus, b, b_minus, c_plus, c, c_minus, f };
};

const ts = (date: string) => `${date}T12:00:00+08:00`;

export function createSeed(): MockDb {
  const users: MUser[] = [
    { user_id: 1, username: "system", email: "system@ntucdb.invalid", password: "", status: "Active", admin_id: null, created_at: ts("2024-01-01") },
    { user_id: 2, username: "admin_kuan", email: "kuan@example.com", password: MOCK_PASSWORD, status: "Active", admin_id: 1, created_at: ts("2024-02-01") },
    { user_id: 3, username: "admin_mei", email: "mei@example.com", password: MOCK_PASSWORD, status: "Active", admin_id: 2, created_at: ts("2024-02-01") },
    { user_id: 4, username: "alice", email: "alice@example.com", password: MOCK_PASSWORD, status: "Active", admin_id: null, created_at: ts("2024-03-01") },
    { user_id: 5, username: "mingyu", email: "mingyu@example.com", password: MOCK_PASSWORD, status: "Active", admin_id: null, created_at: ts("2024-03-02") },
    { user_id: 6, username: "spam_bot", email: "spam@example.com", password: MOCK_PASSWORD, status: "Suspended", admin_id: null, created_at: ts("2024-04-01") },
    { user_id: 7, username: "gone_user", email: "gone@example.com", password: MOCK_PASSWORD, status: "Deleted", admin_id: null, created_at: ts("2024-04-02") },
    { user_id: 8, username: "very_long_username_layout_test", email: "long@example.com", password: MOCK_PASSWORD, status: "Active", admin_id: null, created_at: ts("2024-05-01") },
  ];

  const departments: MDept[] = [
    ["1010", "中國文學系", "文學院"],
    ["1020", "外國語文學系", "文學院"],
    ["2010", "數學系", "理學院"],
    ["5020", "機械工程學系", "工學院"],
    ["7030", "財務金融學系", "管理學院"],
    ["7050", "資訊管理學系", "管理學院"],
    ["7250", "資訊管理學研究所", "管理學院"],
    ["9010", "電機工程學系", "電機資訊學院"],
    ["9020", "資訊工程學系", "電機資訊學院"],
    ["Z010", "共同教育中心永續發展與社會創新學分學程", "共同教育中心"],
  ].map(([dept_code, dept_name, college_name]) => ({ dept_code, dept_name, college_name, status: "Active" as const }));
  departments.push({ dept_code: "9990", dept_name: "已停辦的示範學程", college_name: "共同教育中心", status: "Deleted" });

  const instructorNames: [string, string | null][] = [
    ["陳怡安", "7050"],
    ["林柏宏", "7050"],
    ["周文", "1020"],
    ["歐陽可馨", "Z010"],
    ["Alexander Montgomery-Whitfield", "Z010"],
    ["司徒振宇", "Z010"],
    ["黃志明", "9020"],
    ["吳雅婷", "9020"],
    ["張國華", "7030"],
    ["李淑芬", "1010"],
    ["王建民", "2010"],
    ["蔡佩君", "9010"],
    ["許文彥", "5020"],
    ["鄭雅文", "7250"],
    ["退休的示範教師", null],
  ];
  const instructors: MInstructor[] = instructorNames.map(([instructor_name, dept_code], i) => ({
    instructor_id: 101 + i,
    instructor_name,
    dept_code,
    status: i === instructorNames.length - 1 ? "Deleted" : "Active",
  }));

  const longName = "永續發展與社會創新跨領域實作專題：從在地社區行動到全球氣候治理的系統思考（一）";
  const course = (
    course_code: string,
    course_identifier: string,
    course_name: string,
    credits: number,
    dept_code: string,
    ai_summary: string | null = null,
  ): MCourse => ({
    course_code,
    course_identifier,
    course_name,
    credits,
    dept_code,
    status: "Active",
    merged_into: null,
    ai_summary,
    ai_summary_updated_at: ai_summary ? "2025-11-28T03:00:00+08:00" : null,
  });
  const courses: MCourse[] = [
    course(
      "IM3009",
      "403 34110",
      "資料庫管理",
      3,
      "7050",
      "多數修課者認為每週 SQL 作業份量重但很練功，期末要分組實作完整系統；考試偏重正規化與交易。近三年給分逐漸變寬。也有人提醒組員分工會直接影響成績，建議開學第一週就找好組員。",
    ),
    { ...course("IM5011", "725 50110", "資料庫系統", 3, "7050"), merged_into: "IM3009" },
    course("CSIE3010", "902 31000", "資料庫系統概論", 3, "9020", "內容扎實、考試偏難，作業以實作 B+ tree 與查詢最佳化為主；適合打算走後端或資料工程的人。"),
    course("IM5020", "725 50200", "巨量資料分析與應用", 3, "7250", "以分組報告與 Spark 實作為主，期末專題可自選資料集。"),
    course("FL2045", "102 21450", "古典希臘文（一）", 2, "1020"),
    course("IPCS50120", "Z01 E0120", longName, 3, "Z010", "評價很少，目前只能看出課程以分組實作為主、出席要求寬鬆。"),
    course("FIN3001", "703 30010", "財務管理", 3, "7030"),
    course("CSIE1212", "902 10120", "資料結構與演算法", 3, "9020", "作業量大、助教課很有幫助；期中考比期末考難。"),
    course("CHIN1001", "101 10010", "大一國文：文學與人生", 3, "1010", "以閱讀與寫作為主，每兩週一篇短文，給分穩定。"),
    course("MATH1201", "201 12010", "微積分甲（上）", 4, "2010"),
    course("EE2001", "901 20010", "電路學", 3, "9010", "觀念多、習題多，考前一定要把歷屆考古題做完。"),
    course("ME3003", "502 30030", "熱力學", 3, "5020"),
    course("IM2001", "403 20010", "會計學原理", 3, "7050"),
  ];
  courses.push({ ...course("Z9990", "999 99900", "示範用已刪除課程", 1, "9990"), status: "Deleted" });

  const offerings: MOffering[] = [];
  const addOffering = (
    course_code: string,
    academic_year: number,
    term: Term,
    class_code: string | null,
    name: string,
    instructor_ids: number[],
    extra: Partial<MOffering> = {},
  ) => {
    const offering_id = offerings.length + 1;
    offerings.push({
      offering_id,
      course_code,
      academic_year,
      term,
      serial_no: String(30000 + offering_id * 7),
      class_code,
      offering_course_name: name,
      instructor_ids,
      status: "Active",
      schedule_text: "三 7–9",
      location_text: "管二 103",
      ...extra,
    });
    return offering_id;
  };
  // IM3009 資料庫管理（含 IM5011 併入前的班次）
  const dbm1141 = addOffering("IM3009", 114, 1, null, "資料庫管理", [101]);
  const dbm1131 = addOffering("IM3009", 113, 1, null, "資料庫管理", [101]);
  addOffering("IM3009", 112, 2, "02", "資料庫管理", [102], { status: "Cancelled", schedule_text: "四 2–4", location_text: "管一 201" });
  const dbm1121 = addOffering("IM3009", 112, 1, "01", "資料庫管理", [101]);
  const dbm1111 = addOffering("IM3009", 111, 1, null, "資料庫系統", [102], { schedule_text: "二 6–8", location_text: "管二 204" });
  const dbm1101 = addOffering("IM3009", 110, 1, null, "資料庫系統", [102], { schedule_text: "二 6–8", location_text: "管二 204" });
  const cs1141 = addOffering("CSIE3010", 114, 1, null, "資料庫系統概論", [107], { schedule_text: "二 2–4", location_text: "資 103" });
  const cs1132 = addOffering("CSIE3010", 113, 2, null, "資料庫系統概論", [108], { schedule_text: "四 7–9", location_text: "資 102" });
  const cs1131 = addOffering("CSIE3010", 113, 1, null, "資料庫系統概論", [107], { schedule_text: "二 2–4", location_text: "資 103" });
  const bd1132 = addOffering("IM5020", 113, 2, null, "巨量資料分析與應用", [114], { schedule_text: "一 7–9", location_text: "管一 401" });
  const bd1122 = addOffering("IM5020", 112, 2, null, "資料庫與資料探勘", [114], { schedule_text: "一 7–9", location_text: "管一 401" });
  const greek = addOffering("FL2045", 110, 2, null, "古典希臘文（一）", [103], { schedule_text: "五 3–4", location_text: "文學院 23" });
  const longOff = addOffering("IPCS50120", 114, 1, null, longName, [104, 105, 106], { schedule_text: "一 6–9", location_text: "共同教學館 204" });
  addOffering("FIN3001", 114, 1, "01", "財務管理", [109], { schedule_text: "三 3–4", location_text: "管一 101" });
  addOffering("FIN3001", 114, 1, "02", "財務管理", [109], { schedule_text: "五 3–4", location_text: "管一 101" });
  const dsa1141 = addOffering("CSIE1212", 114, 1, null, "資料結構與演算法", [107, 108], { schedule_text: "二 7–9", location_text: "資 104" });
  const dsa1131 = addOffering("CSIE1212", 113, 1, null, "資料結構與演算法", [108], { schedule_text: "二 7–9", location_text: "資 104" });
  const chin1141 = addOffering("CHIN1001", 114, 1, "05", "大一國文：文學與人生", [110], { schedule_text: "四 3–4", location_text: "普 201" });
  const chin1131 = addOffering("CHIN1001", 113, 1, "05", "大一國文：文學與人生", [110], { schedule_text: "四 3–4", location_text: "普 201" });
  const calc1141 = addOffering("MATH1201", 114, 1, "03", "微積分甲（上）", [111], { schedule_text: "一 2–4、三 2", location_text: "新 101" });
  const ee1132 = addOffering("EE2001", 113, 2, null, "電路學", [112], { schedule_text: "二 3–5", location_text: "電二 102" });
  const ee1141 = addOffering("EE2001", 114, 1, null, "電路學", [112], { schedule_text: "二 3–5", location_text: "電二 102" });
  const me1131 = addOffering("ME3003", 113, 1, null, "熱力學", [113], { schedule_text: "三 2–4", location_text: "工綜 204" });
  addOffering("IM2001", 114, 1, "01", "會計學原理", [102], { schedule_text: "一 3–4", location_text: "管二 101" });
  // 暑期班次（分析頁以「113-暑」顯示學期）
  const bdSummer = addOffering("IM5020", 113, 3, null, "巨量資料分析與應用", [114], { schedule_text: "一至五 2–4", location_text: "管一 401" });

  // ── 評價 ──
  const remarks: MRemark[] = [];
  const addRemark = (r: Partial<MRemark> & Pick<MRemark, "offering_id" | "quality" | "coolness" | "sweetness" | "substance">) => {
    const remark_id = 9000 + remarks.length + 1;
    const created = r.created_at ?? ts("2025-01-10");
    remarks.push({
      remark_id,
      kind: "internal",
      score_source: "User",
      tags: [],
      status: "Published",
      author_id: 5,
      is_anonymous: false,
      content: null,
      article_id: null,
      created_at: created,
      published_at: r.status && r.status !== "Published" && r.status !== "Hidden" ? null : created,
      updated_at: created,
      likes: new Set(),
      bookmarks: new Map(),
      ...r,
    });
    return remark_id;
  };
  const likeSet = (n: number) => new Set(Array.from({ length: n }, (_, i) => 1000 + i));

  addRemark({
    offering_id: dbm1131,
    quality: 4, coolness: 3, sweetness: 4, substance: 5,
    author_id: 4, is_anonymous: true, tags: ["作業多", "分組報告"], likes: likeSet(24),
    content: "每週的 SQL 作業很練功，助教在課程網回覆很快。期末專案要從 ER 圖做到能跑的網站，做完對整個系統很有感。",
    created_at: ts("2025-01-12"),
  });
  addRemark({
    offering_id: dbm1121,
    quality: 5, coolness: 2, sweetness: 3, substance: 5,
    author_id: 5, tags: ["考試難"], likes: likeSet(11),
    content: "考試偏重正規化和交易隔離等級，考古題有幫助，但只背題目會在申論題吃虧。",
    created_at: ts("2024-02-01"),
  });
  addRemark({
    offering_id: dbm1141,
    quality: 4, coolness: 4, sweetness: 4, substance: 4,
    author_id: 7, likes: likeSet(2), content: "組員分工會直接影響成績，開學第一週就找好人。",
    created_at: ts("2025-10-20"),
  });
  addRemark({
    offering_id: dbm1111,
    quality: 3, coolness: 3, sweetness: 4, substance: 4,
    author_id: 4, is_anonymous: true, likes: likeSet(5), tags: ["給分甜"],
    content:
      "那年課名還叫資料庫系統，內容偏理論，作業是手寫關聯代數。現在聽說改成實作導向，參考價值可能有限，但正規化的部分講得非常清楚，推薦想打底的人。",
    created_at: ts("2023-02-01"),
  });
  addRemark({
    offering_id: longOff,
    quality: 3, coolness: 5, sweetness: 4, substance: 2,
    author_id: 8, likes: likeSet(1), tags: ["分組報告", "出席寬鬆", "實地訪談"],
    content:
      "這門課是三位老師合開，每一週由不同老師負責，主題從社區營造、循環經濟一路講到國際氣候協商。上課形式以小組討論為主，每組要找一個在地社區合作，學期中要實地拜訪至少三次，並寫訪談紀錄。期末要交一份二十頁的行動方案，還要上台簡報給合作單位聽。老師們都很願意花時間討論，但三位老師的評分標準不太一樣，期中回饋有時候互相矛盾，需要自己整合。整體來說收穫很多，但時間成本很高，如果同學期還有其他重課，建議斟酌。交通費要自己出，有些社區在郊區，來回要兩個小時以上。",
    created_at: ts("2025-11-01"),
  });
  addRemark({ offering_id: longOff, quality: 4, coolness: 4, sweetness: 4, substance: 4, author_id: 5, is_anonymous: true, content: "推。", created_at: ts("2025-11-03") });
  addRemark({ offering_id: greek, quality: 5, coolness: 2, sweetness: 3, substance: 4, author_id: 5, content: "文法進度很快，每週都有小考，但老師講希臘神話很好聽。", created_at: ts("2022-07-01") });
  addRemark({ offering_id: greek, quality: 4, coolness: 2, sweetness: 4, substance: 4, author_id: 4, is_anonymous: true, content: "要背的變格很多，期末翻譯一段原文。", created_at: ts("2022-07-03") });

  // 其他課程：以固定亂數產生一般評價
  const rand = rng(20261204);
  const pick = <T,>(list: T[]) => list[Math.floor(rand() * list.length)];
  const around = (center: number) => Math.min(5, Math.max(1, Math.round(center + (rand() - 0.5) * 2.2)));
  const snippets = [
    "作業每週都有，份量不輕但助教很願意幫忙。",
    "考試範圍很明確，認真寫完講義的練習題就沒問題。",
    "老師上課很有條理，投影片放在課程網，缺課也能自己補。",
    "期末專題要分組，找到好組員很重要。",
    "點名不多，但小考是隨堂，常缺席會吃虧。",
    "內容很實用，修完之後對後面的課幫助很大。",
    "進度偏快，第一次接觸的人要多花時間。",
    "給分算公道，有做完作業的人大多拿得到 A-。",
  ];
  const tagPool = ["作業多", "考試難", "給分甜", "分組報告", "點名", "很硬", "推薦"];
  const generated: [number, number, [number, number, number, number]][] = [
    [cs1141, 5, [4.1, 2.4, 3.2, 4.7]],
    [cs1131, 8, [4.1, 2.4, 3.2, 4.7]],
    [cs1132, 4, [3.8, 2.8, 3.4, 4.3]],
    [bd1132, 5, [3.8, 3.6, 4, 3.4]],
    [bd1122, 2, [3.6, 3.6, 3.8, 3.2]],
    [dsa1141, 6, [4.6, 1.8, 3, 4.9]],
    [dsa1131, 9, [4.5, 2, 3, 4.8]],
    [chin1141, 3, [3.9, 4.4, 4.2, 3]],
    [chin1131, 6, [4, 4.3, 4.4, 3.1]],
    [calc1141, 2, [3.6, 2.6, 3, 4]],
    [ee1132, 5, [4, 2.1, 2.8, 4.6]],
    [ee1141, 1, [4.2, 2.2, 3, 4.6]],
    [me1131, 3, [3.4, 2.8, 3.2, 4]],
  ];
  for (const [offering_id, count, [q, c, s, b]] of generated) {
    for (let i = 0; i < count; i++) {
      const day = 1 + Math.floor(rand() * 27);
      addRemark({
        offering_id,
        quality: around(q),
        coolness: around(c),
        sweetness: around(s),
        substance: around(b),
        author_id: pick([4, 5, 8, 7]),
        is_anonymous: rand() < 0.4,
        tags: Array.from(new Set([pick(tagPool), pick(tagPool)])).sort(),
        likes: likeSet(Math.floor(rand() * 15)),
        content: `${pick(snippets)}${pick(snippets)}`,
        created_at: ts(`2025-${String(1 + Math.floor(rand() * 10)).padStart(2, "0")}-${String(day).padStart(2, "0")}`),
      });
    }
  }

  // 待審、退回、隱藏等狀態（後臺佇列與「我的頁面」用）
  addRemark({ offering_id: dbm1141, quality: 5, coolness: 3, sweetness: 4, substance: 5, author_id: 4, status: "Pending", content: "今年改成每兩週一次作業，負擔比學長姐說的輕一些。", created_at: ts("2025-11-20") });
  addRemark({ offering_id: cs1141, quality: 2, coolness: 1, sweetness: 2, substance: 5, author_id: 5, is_anonymous: true, status: "Pending", content: "期中考平均不到四十分，請斟酌。", created_at: ts("2025-11-21") });
  addRemark({ offering_id: dsa1141, quality: 4, coolness: 3, sweetness: 3, substance: 4, author_id: 2, status: "Pending", content: "（Admin 自己發表的評價，用來示範不能審核自己的評價。）", created_at: ts("2025-11-22") });
  addRemark({ offering_id: chin1141, quality: 1, coolness: 5, sweetness: 5, substance: 1, author_id: 4, status: "Rejected", content: "爽課！！！", created_at: ts("2025-11-02") });
  addRemark({ offering_id: ee1132, quality: 3, coolness: 2, sweetness: 2, substance: 4, author_id: 5, status: "Hidden", content: "（被隱藏的評價：含有對助教的人身攻擊。）", created_at: ts("2025-06-01") });

  // ── 站外文章與站外評價 ──
  const articles: MArticle[] = [
    { article_id: 501, platform: "PTT", url: "https://www.ptt.cc/bbs/NTUcourse/M.1700000000.A.001.html", title: "[評價] 113-1 陳怡安 資料庫管理", posted_at: "2025-01-20T21:14:00+08:00", crawled_at: ts("2025-11-01"), is_multi_course: false, status: "Active" },
    { article_id: 502, platform: "PTT", url: "https://www.ptt.cc/bbs/NTUcourse/M.1680000000.A.002.html", title: "[心得] 期末專案分組血淚", posted_at: "2024-01-15T10:02:00+08:00", crawled_at: ts("2025-11-01"), is_multi_course: false, status: "Broken" },
    { article_id: 503, platform: "Dcard", url: "https://www.dcard.tw/f/ntu/p/250000001", title: "資管系必修資料庫管理修課心得", posted_at: "2025-02-02T18:40:00+08:00", crawled_at: ts("2025-11-01"), is_multi_course: false, status: "Active" },
    { article_id: 504, platform: "PTT", url: "https://www.ptt.cc/bbs/NTUcourse/M.1710000000.A.004.html", title: "[評價] 資工系大二必修一次整理", posted_at: "2025-03-10T22:00:00+08:00", crawled_at: ts("2025-11-01"), is_multi_course: true, status: "Active" },
    { article_id: 505, platform: "PTT", url: "https://www.ptt.cc/bbs/NTUcourse/M.1720000000.A.005.html", title: "[評價] 電路學（沒寫學期）", posted_at: "2025-04-01T09:00:00+08:00", crawled_at: ts("2025-11-01"), is_multi_course: false, status: "Active" },
    { article_id: 506, platform: "Dcard", url: "https://www.dcard.tw/f/ntu/p/250000006", title: "資料結構與演算法到底有多硬", posted_at: "2025-05-01T20:00:00+08:00", crawled_at: ts("2025-11-01"), is_multi_course: false, status: "Active" },
  ];
  addRemark({ kind: "external", offering_id: dbm1131, quality: 5, coolness: 3, sweetness: 4, substance: 5, score_source: "AI", author_id: null, article_id: 501, tags: ["作業多", "推薦"], created_at: "2025-01-20T21:14:00+08:00" });
  addRemark({ kind: "external", offering_id: dbm1121, quality: 4, coolness: 2, sweetness: 3, substance: 5, score_source: "AI", author_id: null, article_id: 502, tags: ["分組報告"], created_at: "2024-01-15T10:02:00+08:00" });
  addRemark({ kind: "external", offering_id: dbm1131, quality: 4, coolness: 3, sweetness: 4, substance: 4, score_source: "Admin", author_id: null, article_id: 503, tags: ["給分甜"], created_at: "2025-02-02T18:40:00+08:00" });
  addRemark({ kind: "external", offering_id: dsa1131, quality: 5, coolness: 1, sweetness: 3, substance: 5, score_source: "AI", author_id: null, article_id: 506, tags: ["很硬"], created_at: "2025-05-01T20:00:00+08:00" });
  addRemark({ offering_id: bdSummer, quality: 4, coolness: 4, sweetness: 4, substance: 3, author_id: 4, content: "暑期密集班，三週上完，每天都有實作。", created_at: ts("2025-08-20") });

  // ── 留言 ──
  const comments: MComment[] = [
    { comment_id: 1, remark_id: 9001, user_id: 5, content: "同意，助教真的很用心。", status: "Visible", created_at: ts("2025-01-13"), updated_at: ts("2025-01-13") },
    { comment_id: 2, remark_id: 9001, user_id: 4, content: "補充：期末專案可以用任何框架。", status: "Visible", created_at: ts("2025-01-14"), updated_at: ts("2025-01-14") },
    { comment_id: 3, remark_id: 9001, user_id: 6, content: "（被隱藏的廣告留言）", status: "Hidden", created_at: ts("2025-01-15"), updated_at: ts("2025-01-15") },
    { comment_id: 4, remark_id: 9002, user_id: 7, content: "考古題在系學會借得到。", status: "Visible", created_at: ts("2024-02-03"), updated_at: ts("2024-02-03") },
  ];

  // ── 成績 ──
  const grades: MGrade[] = [];
  const addGrade = (offering_id: number, class_size: number | null, values: (number | null)[], date: string, extra: Partial<MGrade> = {}) => {
    grades.push({
      report_id: grades.length + 1,
      offering_id,
      class_size,
      pct: pct(values),
      status: "Published",
      submitter_id: 1,
      submitted_at: ts(date),
      reviewer_admin_id: null,
      reviewed_at: null,
      ...extra,
    });
  };
  addGrade(dbm1131, 87, [18, 25, 20, 14, 10, 5, 3, 2, 1, 2], "2025-02-10");
  addGrade(dbm1131, 85, [17, 26, 19, 15, 10, 5, 3, 2, 1, 2], "2025-02-15", { submitter_id: 5, reviewer_admin_id: 1, reviewed_at: ts("2025-02-16") });
  addGrade(dbm1121, 92, [12, 22, 21.5, 17.5, 11, 7, 4, 2, 1, 2], "2024-02-08");
  addGrade(dbm1111, null, [12, 18, 16, 15, 13, 8, null, null, null, 4], "2023-02-11");
  addGrade(dbm1101, null, [null, 30, null, null, null, null, null, null, null, null], "2022-02-11");
  addGrade(greek, null, [30, 25, null, 15, null, null, null, null, null, 4], "2022-07-01");
  addGrade(cs1131, 120, [8, 15, 17, 18, 14, 10, 6, 4, 3, 5], "2025-02-12");
  addGrade(dsa1131, 210, [10, 14, 16, 17, 15, 10, 6, 4, 2, 6], "2025-02-12");
  addGrade(chin1131, 60, [25, 35, 20, 10, 5, 3, 1, 0, 0, 1], "2025-02-12");
  addGrade(ee1132, 150, [9, 13, 15, 18, 16, 11, 7, 4, 2, 5], "2025-07-10");
  addGrade(dbm1131, 86, [30, 30, 20, 10, 5, 2, 1, 1, 0, 1], "2025-11-25", { status: "Pending", submitter_id: 4 });
  addGrade(cs1131, 118, [8, 15, 17, 18, 14, 10, 6, 4, 3, 5], "2025-11-26", { status: "Pending", submitter_id: 5 });
  addGrade(ee1132, null, [20, 20, 20, 10, 10, 10, null, null, null, 2], "2025-11-27", { status: "Pending", submitter_id: 2 });

  const logs: MLog[] = [
    { target_type: "remark", log_id: 1, action: "Approve", reason: null, action_at: ts("2025-01-12"), admin_id: 1, remark_id: 9001, comment_id: null },
    { target_type: "remark", log_id: 2, action: "Reject", reason: "內容過短，沒有說明理由", action_at: ts("2025-11-03"), admin_id: 2, remark_id: remarks.find((r) => r.status === "Rejected")!.remark_id, comment_id: null },
    { target_type: "remark", log_id: 3, action: "Hide", reason: "人身攻擊", action_at: ts("2025-06-02"), admin_id: 1, remark_id: remarks.find((r) => r.status === "Hidden")!.remark_id, comment_id: null },
    { target_type: "comment", log_id: 1, action: "Hide", reason: "廣告", action_at: ts("2025-01-16"), admin_id: 2, remark_id: 9001, comment_id: 3 },
  ];

  return {
    users,
    departments,
    instructors,
    courses,
    offerings,
    remarks,
    comments,
    grades,
    articles,
    logs,
    seq: {
      user: users.length + 1,
      admin: 3,
      remark: 9000 + remarks.length + 1,
      comment: comments.length + 1,
      grade: grades.length + 1,
      article: 600,
      offering: offerings.length + 1,
      instructor: 101 + instructors.length,
      remarkLog: 10,
      commentLog: 10,
    },
  };
}
