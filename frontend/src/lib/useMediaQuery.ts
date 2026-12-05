import { useSyncExternalStore } from "react";

/** 目前是否符合媒體查詢；寬度改變（轉向、縮放）時跟著更新 */
export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (onChange) => {
      const list = window.matchMedia(query);
      list.addEventListener("change", onChange);
      return () => list.removeEventListener("change", onChange);
    },
    () => window.matchMedia(query).matches,
    () => false,
  );
}
