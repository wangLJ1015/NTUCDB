// 全站外框：跳到主要內容、頁首（登入狀態與後臺入口）、全站提示、提示訊息（aria-live）、同步事件。
import { useEffect, useRef } from "react";
import { Link, NavLink, Outlet, ScrollRestoration, useLocation, useNavigate } from "react-router-dom";

import { USE_MOCK } from "../api/client";
import { useServerEvents } from "../api/events";
import { loginPath, useLogout, useViewer } from "./auth";
import { status, useGlobalStatus } from "./status";

function SiteHeader() {
  const viewer = useViewer();
  const logout = useLogout();
  const navigate = useNavigate();
  const g = useGlobalStatus();

  return (
    <header className="site-header">
      <div className="site-header__inner">
        <Link className="site-header__brand serif" to="/">
          NTUCDB 課程評價
        </Link>
        {USE_MOCK && <span className="site-header__tag">模擬資料</span>}
        <nav className="site-header__nav" aria-label="主要導覽">
          <NavLink to="/search">搜尋課程</NavLink>
          {viewer.user ? (
            <>
              <NavLink to="/me">我的頁面</NavLink>
              {viewer.isAdmin && <NavLink to="/admin/remarks">後臺</NavLink>}
              <button
                type="button"
                className="site-header__button"
                disabled={logout.isPending}
                onClick={() => logout.mutate(undefined, { onSuccess: () => navigate("/") })}
              >
                登出 <span className="visually-hidden">{viewer.user.username}</span>
              </button>
            </>
          ) : (
            !viewer.loading && (
              <>
                <NavLink to="/login">登入</NavLink>
                <NavLink to="/register">註冊</NavLink>
              </>
            )
          )}
        </nav>
      </div>
      {viewer.user && (
        <p className="site-header__who caption">
          目前登入：<span className="user-text">{viewer.user.username}</span>
          {viewer.isAdmin && "（業務經營者）"}
        </p>
      )}
      {g.a02Pending && (
        <p className="site-header__notice caption" role="status">
          登入狀態等待 A02 完成
        </p>
      )}
    </header>
  );
}

function GlobalBanners() {
  const g = useGlobalStatus();
  return (
    <>
      {g.suspended && (
        <div className="banner" role="alert">
          <p>帳號已停權，已為你登出。需要協助時請聯絡業務經營者。</p>
          <button type="button" className="button-text" onClick={() => status.setSuspended(false)}>
            關閉提示
          </button>
        </div>
      )}
      {g.serverDown && (
        <div className="banner" role="alert">
          <p>系統暫時無法使用，請稍後再試。</p>
          <button type="button" className="button-text" onClick={() => status.setServerDown(false)}>
            關閉提示
          </button>
        </div>
      )}
    </>
  );
}

/** 送出結果與同步更新的提示（UI-12：aria-live="polite"） */
function Notices() {
  const g = useGlobalStatus();
  return (
    <div className="notices" aria-live="polite" aria-atomic="false">
      {g.notices.map((n) => (
        <p key={n.id} className={n.tone === "error" ? "notice notice--error" : "notice"}>
          <span>{n.text}</span>
          <button type="button" className="notice__close" aria-label="關閉提示" onClick={() => status.dismiss(n.id)}>
            <span aria-hidden="true">×</span>
          </button>
        </p>
      ))}
    </div>
  );
}

/** 只給螢幕閱讀器的播報：畫面上已經以淡底色標示的變化（UX-4），內容另外在這裡讀出 */
function Announcer() {
  const g = useGlobalStatus();
  return (
    <div className="visually-hidden" aria-live="polite">
      {g.announcement && <p key={g.announcement.id}>{g.announcement.text}</p>}
    </div>
  );
}

/** 需要登入的請求回 401 時導向登入頁，登入後回到原頁（pages.md 4.2） */
function useLoginRedirect() {
  const g = useGlobalStatus();
  const navigate = useNavigate();
  const location = useLocation();
  const seen = useRef(g.loginRequired);
  useEffect(() => {
    if (g.loginRequired === seen.current) return;
    seen.current = g.loginRequired;
    if (location.pathname !== "/login") navigate(loginPath(`${location.pathname}${location.search}`), { replace: true });
  }, [g.loginRequired, location, navigate]);
}

export function Layout() {
  useServerEvents();
  useLoginRedirect();
  return (
    <>
      <a className="skip-link" href="#main">
        跳到主要內容
      </a>
      <SiteHeader />
      <GlobalBanners />
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
      <Notices />
      <Announcer />
      <ScrollRestoration />
    </>
  );
}
