// 評價的呈現：站內評語與站外文章（課程頁、單篇評價、我的收藏、後臺佇列共用）。
// AI 生成的評價標示「此評價由 AI 生成」（BR-18）；匿名顯示「匿名」；原文連結失效時標示（UI-4）。
import type { QueryKey } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { RemarkItem, Scores } from "../api/types";
import { formatInt, formatOffering, formatScore, formatTerm } from "../lib/format";
import { ClampText } from "./ClampText";
import { InteractionButtons } from "./Interactions";
import { Flag } from "./ledger";

export function scoreLine(s: Scores): string {
  return `品質 ${s.quality}、涼度 ${s.coolness}、甜度 ${s.sweetness}、扎實度 ${s.substance}`;
}

/** 作者顯示：已刪除的使用者用次要色，但仍是文字 */
export function Author({ remark }: { remark: RemarkItem }) {
  if (remark.author_display === null) return null;
  return (
    <span className={remark.author_display === "已刪除的使用者" ? "review__author mute" : "review__author"}>
      {remark.author_display}
      {remark.is_mine && "（我）"}
    </span>
  );
}

/** 站內評語：內文、作者、學期、分數、讚數；可按讚、收藏，並連到單篇評價。fresh：SSE 同步新增（3.0.18 UX-4） */
export function ReviewEntry({ remark, invalidate, extra, fresh }: { remark: RemarkItem; invalidate?: QueryKey[]; extra?: ReactNode; fresh?: boolean }) {
  return (
    <li className={fresh ? "review fresh" : "review"}>
      <ClampText className="review__body serif" mobileLines={5} desktopLines={6} moreLabel="展開全文">
        {remark.content}
      </ClampText>
      <p className="review__meta caption num">
        <Author remark={remark} />，{formatOffering(remark.offering)}。{scoreLine(remark.scores)}。
        {remark.tags.length > 0 && <span className="review__tags">{remark.tags.map((t) => `＃${t}`).join(" ")}</span>}
      </p>
      <p className="review__actions">
        <InteractionButtons remark={remark} invalidate={invalidate} />
        <Link className="button-text review__link" to={`/remarks/${remark.remark_id}`}>
          留言 {formatInt(remark.comment_count)}
          <span className="visually-hidden">，開啟這篇評價</span>
        </Link>
        {extra}
      </p>
    </li>
  );
}

/** 站外文章：只存連結與標題（H-14），點擊連到原文 */
export function ArticleEntry({ remark, invalidate, fresh }: { remark: RemarkItem; invalidate?: QueryKey[]; fresh?: boolean }) {
  const a = remark.article!;
  const linked = a.link_status === "Active";
  return (
    <li className={fresh ? "article fresh" : "article"}>
      <span className="article__platform mono">{a.platform}</span>
      <div className="article__main">
        {linked ? (
          <a className="article__title" href={a.url} target="_blank" rel="noopener noreferrer">
            {a.title}
            <span aria-hidden="true"> ↗</span>
            <span className="visually-hidden">（另開新分頁）</span>
          </a>
        ) : (
          <span className="article__title">{a.title}</span>
        )}
        <span className="article__meta caption num">
          {formatTerm(remark.offering)}・平均 {formatScore(remark.scores.avg_score)}（{scoreLine(remark.scores)}）
          {remark.is_ai_generated && <Flag>此評價由 AI 生成</Flag>}
          {a.link_status === "Broken" && <Flag>原文連結失效</Flag>}
          {a.link_status === "Removed" && <Flag>文章已下架</Flag>}
        </span>
        <span className="article__actions">
          <InteractionButtons remark={remark} invalidate={invalidate} />
          <Link className="button-text" to={`/remarks/${remark.remark_id}`}>
            留言 {formatInt(remark.comment_count)}
            <span className="visually-hidden">，開啟這篇站外評價</span>
          </Link>
        </span>
      </div>
    </li>
  );
}
