// 全站狀態提示（pages.md 4.1、4.2）：帳號已停權、登入狀態等待 A02、系統暫時無法使用，
// 以及送出結果的提示訊息（放在 aria-live 區域，UI-12）。用 useSyncExternalStore 讀取。
import { useSyncExternalStore } from "react";

export interface Notice {
  id: number;
  text: string;
  tone: "info" | "error";
}

export interface GlobalStatus {
  suspended: boolean;
  a02Pending: boolean;
  serverDown: boolean;
  /** 需要登入時遞增，Layout 依此導向登入頁 */
  loginRequired: number;
  notices: Notice[];
  /** 只給螢幕閱讀器的播報（visually-hidden 的 aria-live 區域），例如 SSE 新增的評價或留言 */
  announcement: Notice | null;
}

let state: GlobalStatus = { suspended: false, a02Pending: false, serverDown: false, loginRequired: 0, notices: [], announcement: null };
const listeners = new Set<() => void>();
let nextId = 1;

function set(patch: Partial<GlobalStatus>) {
  state = { ...state, ...patch };
  listeners.forEach((l) => l());
}

export const status = {
  get: () => state,
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  setSuspended: (value: boolean) => state.suspended !== value && set({ suspended: value }),
  setA02Pending: (value: boolean) => state.a02Pending !== value && set({ a02Pending: value }),
  setServerDown: (value: boolean) => state.serverDown !== value && set({ serverDown: value }),
  requireLogin: () => set({ loginRequired: state.loginRequired + 1 }),
  /** 提示訊息：顯示幾秒後自動消失 */
  notify(text: string, tone: Notice["tone"] = "info") {
    const notice = { id: nextId++, text, tone };
    set({ notices: [...state.notices, notice].slice(-3) });
    window.setTimeout(() => set({ notices: state.notices.filter((n) => n.id !== notice.id) }), 6000);
  },
  announce(text: string) {
    set({ announcement: { id: nextId++, text, tone: "info" } });
  },
  dismiss: (id: number) => set({ notices: state.notices.filter((n) => n.id !== id) }),
};

export function useGlobalStatus(): GlobalStatus {
  return useSyncExternalStore(status.subscribe, status.get, status.get);
}
