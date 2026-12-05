// 狀態與動作的中文名稱（UI-4：狀態一律以文字呈現）。
import type { LinkStatus, RemarkStatus } from "./types";

export const REMARK_STATUS: Record<RemarkStatus, string> = {
  Pending: "待審",
  Published: "已公開",
  Rejected: "退回",
  Hidden: "已隱藏",
  Deleted: "已刪除",
};

export const GRADE_STATUS: Record<string, string> = {
  Pending: "待審",
  Published: "已公開",
  Rejected: "退回",
};

export const COMMENT_STATUS: Record<string, string> = {
  Visible: "顯示中",
  Hidden: "已隱藏",
  Deleted: "已刪除",
};

export const LINK_STATUS: Record<LinkStatus, string> = {
  Active: "連結正常",
  Broken: "原文連結失效",
  Removed: "已下架",
};

export const ACTIONS: Record<string, string> = {
  Create: "建立站外評價",
  Approve: "核准",
  Reject: "退回",
  Hide: "隱藏",
  Delete: "刪除",
  Restore: "恢復",
  EditScore: "修改分數",
  EditTag: "修改標籤",
  Move: "移動",
};

export const SCORE_SOURCE: Record<string, string> = {
  User: "作者自填",
  AI: "AI 生成",
  Admin: "業務經營者給定",
};
