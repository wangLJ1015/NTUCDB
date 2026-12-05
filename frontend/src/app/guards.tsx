// 依身分決定頁面可否開啟（pages.md 第 3 節）。這只是介面導向，權限一律由 API 檢查。
import { Navigate, Outlet } from "react-router-dom";

import { Loading, Skeleton } from "../components/Async";
import { ForbiddenPage } from "../pages/StatusPages";
import { useLoginPathHere, useViewer } from "./auth";

/** P-07～P-11：訪客導向登入頁，登入後回到原頁 */
export function RequireUser() {
  const viewer = useViewer();
  const login = useLoginPathHere();
  if (viewer.loading) return <Loading skeleton={<Skeleton lines={4} />} />;
  if (!viewer.user) return <Navigate to={login} replace />;
  return <Outlet />;
}

/** P-12～P-19：訪客導向登入頁；註冊使用者看到 403 頁面 */
export function RequireAdmin() {
  const viewer = useViewer();
  const login = useLoginPathHere();
  if (viewer.loading) return <Loading skeleton={<Skeleton lines={4} />} />;
  if (!viewer.user) return <Navigate to={login} replace />;
  if (!viewer.isAdmin) return <ForbiddenPage message="需要業務經營者權限" />;
  return <Outlet />;
}
