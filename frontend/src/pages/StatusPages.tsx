// P-20 找不到頁面，以及 403 頁面（pages.md 第 3 節、4.2）。
import { Link } from "react-router-dom";

import { useDocumentTitle } from "../lib/useDocumentTitle";

export function NotFoundPage({ message }: { message?: string }) {
  useDocumentTitle("找不到頁面");
  return (
    <div className="page status-page">
      <h1 className="page-title">找不到頁面</h1>
      <p>{message ?? "這個網址沒有對應的頁面，可能是連結打錯，或內容已被刪除、尚未公開。"}</p>
      <p className="status-page__actions">
        <Link className="button-primary" to="/">
          回到首頁
        </Link>
        <Link className="button-secondary" to="/search">
          搜尋課程
        </Link>
      </p>
    </div>
  );
}

export function ForbiddenPage({ message = "沒有權限開啟這個頁面" }: { message?: string }) {
  useDocumentTitle("沒有權限");
  return (
    <div className="page status-page">
      <h1 className="page-title">{message}</h1>
      <p>這個頁面只開放給有權限的帳號使用。如果你認為這是錯誤，請聯絡業務經營者。</p>
      <p className="status-page__actions">
        <Link className="button-primary" to="/">
          回到首頁
        </Link>
      </p>
    </div>
  );
}
