// 預覽頁的外框：跳到主要內容、頁首與預覽導覽。P8 的正式頁首會沿用同樣的樣式。
import type { ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";

export function PreviewFrame({ children }: { children: ReactNode }) {
  return (
    <>
      <a className="skip-link" href="#main">
        跳到主要內容
      </a>
      <header className="site-header">
        <div className="site-header__inner">
          <Link className="site-header__brand serif" to="/preview">
            NTUCDB 課程評價
          </Link>
          <span className="site-header__tag">預覽頁・模擬資料</span>
          <nav className="site-header__nav" aria-label="預覽頁">
            <NavLink to="/preview" end>
              狀態目錄
            </NavLink>
            <NavLink to="/preview/home">首頁</NavLink>
            <NavLink to="/preview/course">課程頁</NavLink>
            <NavLink to="/preview/search">搜尋結果</NavLink>
          </nav>
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        {children}
      </main>
    </>
  );
}
