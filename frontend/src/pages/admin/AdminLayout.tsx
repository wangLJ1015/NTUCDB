// 後臺共用外框：後臺各頁的導覽（P-12～P-19）。
import { NavLink, Outlet } from "react-router-dom";

const LINKS = [
  ["/admin/remarks", "評價管理"],
  ["/admin/articles", "站外文章"],
  ["/admin/grades", "成績審核"],
  ["/admin/logs", "管理紀錄"],
  ["/admin/merge", "課程整併"],
  ["/admin/master", "主檔維護"],
  ["/admin/users", "帳號管理"],
  ["/admin/analytics", "分析"],
] as const;

export function AdminLayout() {
  return (
    <div className="page admin">
      <nav className="tabs admin-nav" aria-label="後臺">
        {LINKS.map(([to, label]) => (
          <NavLink key={to} to={to}>
            {label}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </div>
  );
}
