// API-61 的同步事件（pages.md 第 5 節）：收到事件後只讓對應的快取失效並重新讀取。
// 模擬後端時改接模擬後端在行程內發出的事件。
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { USE_MOCK } from "./client";
import { keys } from "./keys";
import type { ServerEvent, ServerEventName } from "./types";

const EVENT_NAMES: ServerEventName[] = [
  "remark.changed",
  "remark.liked",
  "comment.changed",
  "grade.changed",
  "article.changed",
  "course.changed",
  "department.changed",
  "instructor.changed",
  "queue.changed",
];

export function invalidateFor(client: QueryClient, e: ServerEvent): void {
  const inv = (queryKey: readonly unknown[]) => void client.invalidateQueries({ queryKey });
  switch (e.event) {
    case "remark.changed":
      inv(keys.courses.one(e.data.course_code));
      inv(keys.courses.searchAll);
      inv(keys.remarks.detail(e.data.remark_id));
      inv(keys.my.all);
      break;
    case "remark.liked":
      inv(keys.courses.remarksAll(e.data.course_code));
      inv(keys.remarks.detail(e.data.remark_id));
      inv(keys.my.bookmarksAll);
      break;
    case "comment.changed":
      inv(keys.remarks.detail(e.data.remark_id));
      inv(keys.my.activityAll);
      break;
    case "grade.changed":
      inv(keys.courses.grades(e.data.course_code));
      inv(keys.courses.offerings(e.data.course_code));
      break;
    case "article.changed":
      inv(keys.admin.articlesAll);
      break;
    case "course.changed":
      inv(keys.courses.one(e.data.course_code));
      inv(keys.courses.searchAll);
      break;
    case "department.changed":
      inv(keys.departments.all);
      break;
    case "instructor.changed":
      inv(keys.instructors.all);
      break;
    case "queue.changed":
      inv(e.data.queue === "remarks" ? keys.admin.remarksAll : keys.admin.gradesAll);
      break;
  }
}

/** 同步事件涵蓋的查詢（上面 invalidateFor 用到的各類快取） */
const SYNCED_KEYS = [
  keys.courses.all,
  keys.remarks.all,
  keys.my.all,
  keys.departments.all,
  keys.instructors.all,
  keys.admin.remarksAll,
  keys.admin.gradesAll,
  keys.admin.articlesAll,
] as const;

/**
 * 重新連上 SSE 時（藍圖 3.0.25 P10-2）：斷線期間的事件不會補送，所以讓同步事件涵蓋的查詢全部失效、
 * 重新讀取，畫面回到和伺服器一致的狀態。只有正在顯示的查詢會立即重新讀取。
 */
export function invalidateSynced(client: QueryClient): void {
  SYNCED_KEYS.forEach((queryKey) => void client.invalidateQueries({ queryKey }));
}

/** 全站掛一次（Layout）；斷線由瀏覽器自動重連，重連後重新讀取（第一次連上時不重新讀取） */
export function useServerEvents(): void {
  const client = useQueryClient();
  useEffect(() => {
    if (USE_MOCK) {
      let unsubscribe: (() => void) | undefined;
      let cancelled = false;
      void import("../mock/server").then(({ subscribeMockEvents }) => {
        if (!cancelled) unsubscribe = subscribeMockEvents((e) => invalidateFor(client, e));
      });
      return () => {
        cancelled = true;
        unsubscribe?.();
      };
    }
    const source = new EventSource("/api/events");
    let connected = false;
    const onOpen = () => {
      if (connected) invalidateSynced(client);
      connected = true;
    };
    source.addEventListener("open", onOpen);
    const handlers = EVENT_NAMES.map((name) => {
      const handler = (msg: MessageEvent<string>) => {
        try {
          invalidateFor(client, { event: name, data: JSON.parse(msg.data) } as ServerEvent);
        } catch {
          // 格式不符的事件忽略
        }
      };
      source.addEventListener(name, handler);
      return [name, handler] as const;
    });
    return () => {
      source.removeEventListener("open", onOpen);
      handlers.forEach(([name, handler]) => source.removeEventListener(name, handler));
      source.close();
    };
  }, [client]);
}
