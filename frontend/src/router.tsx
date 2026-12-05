// 路由：pages.md 第 1 節的 P-01～P-20。P-07～P-11 需要登入，P-12～P-19 需要 Admin（pages.md 第 3 節）。
// P7 的風格預覽頁保留在 /preview。後臺與預覽頁以 lazy 分開載入，訪客不必下載。
import { createBrowserRouter, Navigate } from "react-router-dom";

import { RequireAdmin, RequireUser } from "./app/guards";
import { Layout } from "./app/Layout";
import { AdminLayout } from "./pages/admin/AdminLayout";
import { LoginPage, RegisterPage } from "./pages/AuthPages";
import { CoursePage } from "./pages/CoursePage";
import { GradeNewPage } from "./pages/GradeNewPage";
import { HealthPage } from "./pages/HealthPage";
import { HomePage } from "./pages/HomePage";
import { MePage } from "./pages/MePage";
import { RemarkEditPage, RemarkNewPage } from "./pages/RemarkFormPages";
import { RemarkPage } from "./pages/RemarkPage";
import { SearchPage } from "./pages/SearchPage";
import { SettingsPage } from "./pages/SettingsPage";
import { NotFoundPage } from "./pages/StatusPages";

export const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <HomePage /> },
      { path: "/search", element: <SearchPage /> },
      { path: "/courses/:courseCode", element: <CoursePage /> },
      { path: "/remarks/:remarkId", element: <RemarkPage /> },
      { path: "/login", element: <LoginPage /> },
      { path: "/register", element: <RegisterPage /> },
      { path: "/health", element: <HealthPage /> },
      {
        element: <RequireUser />,
        children: [
          { path: "/remarks/new", element: <RemarkNewPage /> },
          { path: "/remarks/:remarkId/edit", element: <RemarkEditPage /> },
          { path: "/grades/new", element: <GradeNewPage /> },
          { path: "/me", element: <MePage /> },
          { path: "/me/settings", element: <SettingsPage /> },
        ],
      },
      {
        path: "/admin",
        element: <RequireAdmin />,
        children: [
          {
            element: <AdminLayout />,
            children: [
              { index: true, element: <Navigate to="/admin/remarks" replace /> },
              { path: "remarks", lazy: () => import("./pages/admin/RemarksPage").then((m) => ({ Component: m.AdminRemarksPage })) },
              { path: "articles", lazy: () => import("./pages/admin/ArticlesPage").then((m) => ({ Component: m.AdminArticlesPage })) },
              { path: "grades", lazy: () => import("./pages/admin/GradesPage").then((m) => ({ Component: m.AdminGradesPage })) },
              { path: "logs", lazy: () => import("./pages/admin/LogsPage").then((m) => ({ Component: m.AdminLogsPage })) },
              { path: "merge", lazy: () => import("./pages/admin/MergePage").then((m) => ({ Component: m.AdminMergePage })) },
              { path: "master", lazy: () => import("./pages/admin/MasterPage").then((m) => ({ Component: m.AdminMasterPage })) },
              { path: "users", lazy: () => import("./pages/admin/UsersPage").then((m) => ({ Component: m.AdminUsersPage })) },
              { path: "analytics", lazy: () => import("./pages/admin/AnalyticsPage").then((m) => ({ Component: m.AdminAnalyticsPage })) },
            ],
          },
        ],
      },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
  { path: "/preview", lazy: () => import("./pages/preview/PreviewIndex").then((m) => ({ Component: m.PreviewIndex })) },
  { path: "/preview/home", lazy: () => import("./pages/preview/HomePreview").then((m) => ({ Component: m.HomePreview })) },
  { path: "/preview/course", lazy: () => import("./pages/preview/CoursePreview").then((m) => ({ Component: m.CoursePreview })) },
  { path: "/preview/search", lazy: () => import("./pages/preview/SearchPreview").then((m) => ({ Component: m.SearchPreview })) },
]);
