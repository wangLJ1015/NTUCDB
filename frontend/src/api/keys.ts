// TanStack Query 的 key factory（藍圖 3.0.14 UI-14）：依「資源 → 識別碼 → 篩選條件」分層，
// 讓 SSE 事件（pages.md 第 5 節）只讓對應的快取失效。所有 query key 都從這裡取得。
import type { QueryValue } from "./client";

type Filters = Record<string, QueryValue>;

export const keys = {
  me: ["me"] as const,
  health: ["health"] as const,
  departments: {
    all: ["departments"] as const,
    list: (f: Filters) => ["departments", f] as const,
  },
  instructors: {
    all: ["instructors"] as const,
    search: (f: Filters) => ["instructors", f] as const,
  },
  offeringsLookup: (f: Filters) => ["offerings-lookup", f] as const,
  courses: {
    all: ["courses"] as const,
    searchAll: ["courses", "search"] as const,
    search: (f: Filters) => ["courses", "search", f] as const,
    one: (code: string) => ["courses", "one", code] as const,
    detail: (code: string) => ["courses", "one", code, "detail"] as const,
    offerings: (code: string) => ["courses", "one", code, "offerings"] as const,
    remarksAll: (code: string) => ["courses", "one", code, "remarks"] as const,
    remarks: (code: string, f: Filters) => ["courses", "one", code, "remarks", f] as const,
    grades: (code: string) => ["courses", "one", code, "grades"] as const,
  },
  remarks: {
    all: ["remarks"] as const,
    detail: (id: number) => ["remarks", id] as const,
  },
  my: {
    all: ["my"] as const,
    activityAll: ["my", "activity"] as const,
    activity: (f: Filters) => ["my", "activity", f] as const,
    bookmarksAll: ["my", "bookmarks"] as const,
    bookmarks: (f: Filters) => ["my", "bookmarks", f] as const,
  },
  admin: {
    all: ["admin"] as const,
    remarks: (f: Filters) => ["admin", "remarks", f] as const,
    remarksAll: ["admin", "remarks"] as const,
    articles: (f: Filters) => ["admin", "articles", f] as const,
    articlesAll: ["admin", "articles"] as const,
    grades: (f: Filters) => ["admin", "grades", f] as const,
    gradesAll: ["admin", "grades"] as const,
    logs: (f: Filters) => ["admin", "logs", f] as const,
    logsAll: ["admin", "logs"] as const,
    mergePreview: (from: string, into: string) => ["admin", "merge-preview", from, into] as const,
    analytics: (id: string, f: Filters) => ["admin", "analytics", id, f] as const,
  },
};
