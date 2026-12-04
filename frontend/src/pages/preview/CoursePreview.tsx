// 課程頁（P-03）預覽：帳冊版面。情境以網址參數 case 切換（typical、sparse、long）。
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import type { OfferingItem, RemarkItem } from "../../api/types";
import { ClampText } from "../../components/ClampText";
import { GradeTable } from "../../components/GradeTable";
import { Flag, QueryPending, ScoreBoard } from "../../components/ledger";
import { formatInstructors, formatInt, formatMonthDay, formatScore, formatTerm } from "../../lib/format";
import { coursePreviewCases, isCoursePreviewCase, type CoursePreviewCaseKey } from "../../preview/mockData";
import { PreviewFrame } from "./PreviewFrame";

/** 預覽用的「目前學期」；正式環境由後端設定檔決定 */
const CURRENT = { academic_year: 114, term: 1 } as const;

function currentOffering(offerings: OfferingItem[] | string): OfferingItem | undefined {
  if (typeof offerings === "string") return undefined;
  return offerings.find(
    (o) => o.status === "Active" && o.academic_year === CURRENT.academic_year && o.term === CURRENT.term,
  );
}

function offeringText(o: OfferingItem): string {
  return [`${formatTerm(o)} ${formatInstructors(o.instructors)}`, o.schedule_text && `週${o.schedule_text} 節`, o.location_text]
    .filter(Boolean)
    .join("・");
}

function scoreLine(r: RemarkItem): string {
  const s = r.scores;
  return `品 ${s.quality}、涼 ${s.coolness}、甜 ${s.sweetness}、扎 ${s.substance}`;
}

function CaseSwitcher({ active }: { active: CoursePreviewCaseKey }) {
  return (
    <nav className="case-switcher" aria-label="預覽情境">
      {(Object.keys(coursePreviewCases) as CoursePreviewCaseKey[]).map((key) => (
        <Link key={key} to={`/preview/course?case=${key}`} aria-current={key === active ? "page" : undefined}>
          {coursePreviewCases[key].label}
        </Link>
      ))}
    </nav>
  );
}

/** total 是課程的站內評價數（API-11 internal_count），不是這一頁載入的筆數（API-13 會分頁） */
function ReviewList({ remarks, total, courseCode }: { remarks: RemarkItem[]; total: number; courseCode: string }) {
  const [showAll, setShowAll] = useState(false);
  if (remarks.length === 0) {
    return (
      <div className="empty">
        <p>還沒有站內評價。修過這門課的人可以分享上課方式、作業與考試的經驗。</p>
        <Link className="button-text" to={`/remarks/new?course=${courseCode}`}>
          發表第一篇評價
        </Link>
      </div>
    );
  }
  return (
    <>
      <ol className={showAll ? "reviews reviews--all" : "reviews"}>
        {remarks.map((r) => (
          <li key={r.remark_id} className="review">
            <ClampText className="review__body serif" mobileLines={5} desktopLines={6} moreLabel="展開全文">
              {r.content}
            </ClampText>
            <p className="review__meta caption num">
              <span className={r.author_display === "已刪除的使用者" ? "review__author mute" : "review__author"}>
                {r.author_display}
              </span>
              ，{formatTerm(r.offering)}。{scoreLine(r)}。
              <span aria-hidden="true">♥</span>
              <span className="visually-hidden">讚數</span> {formatInt(r.like_count)}
              {r.tags.length > 0 && <span className="review__tags">{r.tags.map((t) => `＃${t}`).join(" ")}</span>}
            </p>
          </li>
        ))}
      </ol>
      {total > 2 && !showAll && (
        <button type="button" className="button-text only-mobile" onClick={() => setShowAll(true)}>
          看全部 {formatInt(total)} 篇
        </button>
      )}
    </>
  );
}

function ArticleList({ remarks }: { remarks: RemarkItem[] }) {
  if (remarks.length === 0) {
    return <p className="empty mute">還沒有收錄 PTT 或 Dcard 的文章。</p>;
  }
  return (
    <ul className="articles">
      {remarks.map((r) => {
        const a = r.article!;
        const linked = a.link_status === "Active";
        return (
          <li key={r.remark_id} className={linked ? "article article--linked" : "article"}>
            <span className="article__platform mono">{a.platform}</span>
            <div className="article__main">
              {linked ? (
                <a className="article__title" href={a.url} target="_blank" rel="noopener noreferrer">
                  {a.title}
                  <span className="visually-hidden">（另開新分頁）</span>
                </a>
              ) : (
                <span className="article__title">{a.title}</span>
              )}
              <span className="article__meta caption num">
                {formatTerm(r.offering)}・平均 {formatScore(r.scores.avg_score)}
                {r.is_ai_generated && <Flag>此評價由 AI 生成</Flag>}
                {!linked && <Flag>原文連結失效</Flag>}
              </span>
            </div>
            <span className="article__arrow mute" aria-hidden="true">
              {linked ? "↗" : ""}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export function CoursePreview() {
  const [params] = useSearchParams();
  const caseParam = params.get("case");
  const caseKey: CoursePreviewCaseKey = isCoursePreviewCase(caseParam) ? caseParam : "typical";
  const data = coursePreviewCases[caseKey];
  const { course } = data;
  const now = currentOffering(data.offerings);
  const cancelled = typeof data.offerings === "string" ? [] : data.offerings.filter((o) => o.status === "Cancelled");
  const internal = typeof data.remarks === "string" ? data.remarks : data.remarks.filter((r) => r.kind === "internal");
  const external = typeof data.remarks === "string" ? data.remarks : data.remarks.filter((r) => r.kind === "external");

  return (
    <PreviewFrame>
      <div className="page">
        <CaseSwitcher active={caseKey} />
        <p className="case-note caption">{data.note}</p>

        <article className="course">
          {/* 上排（3.0.16）：左側課程資料，右側平均與四項分數 */}
          <header className="course-top">
            <div className="course-top__ident">
              <p className="caption course-top__meta">
                {course.dept.dept_name}・<span className="mono">{course.course_code}</span>・識別碼{" "}
                <span className="mono">{course.course_identifier}</span>・{formatInt(course.credits)} 學分
              </p>
              <h1 className="course-title">{course.course_name}</h1>
              <p className="course-top__sub">{now ? offeringText(now) : "本學期沒有開課"}</p>
              {!course.is_recently_offered && (
                <p className="course-top__flags">
                  <Flag>近期未開課</Flag>
                  {course.last_offered && <span className="caption">最近一次是 {formatTerm(course.last_offered)}</span>}
                </p>
              )}
              {course.merged_from.length > 0 && (
                <p className="caption course-top__merged">
                  併入本課的舊課程：
                  {course.merged_from.map((m, i) => (
                    <span key={m.course_code}>
                      {i > 0 && "、"}
                      <span className="mono">{m.course_code}</span> {m.course_name}
                    </span>
                  ))}
                </p>
              )}
            </div>

            <div className="course-top__scores">
              <ScoreBoard avg={course.avg} size="page" />
              <p className="caption course-top__basis">
                站內評價 {formatInt(course.internal_count)} 篇、站外評價 {formatInt(course.external_count)} 篇，各項 1 到 5 分
              </p>
            </div>
          </header>

          {/* AI 摘要帶 */}
          <section className="summary-band" aria-labelledby="summary-title">
            <h2 id="summary-title" className="eyebrow summary-band__title">
              AI 摘要
              {course.ai_summary && course.ai_summary_updated_at && <>，{formatMonthDay(course.ai_summary_updated_at)} 更新</>}
            </h2>
            {course.ai_summary ? (
              <ClampText className="summary-band__text serif" mobileLines={3} desktopLines={0}>
                {course.ai_summary}
              </ClampText>
            ) : (
              <p className="summary-band__text mute">尚未產生摘要</p>
            )}
          </section>

          <div className="course-body">
            <section className="course-body__grades" aria-labelledby="grades-title">
              <h2 id="grades-title" className="section-title">
                歷年成績分布（%）
                {typeof data.grades !== "string" && data.grades.length > 0 && (
                  <span className="section-title__count">{formatInt(data.grades.length)} 個學期</span>
                )}
              </h2>
              {typeof data.grades === "string" ? (
                <QueryPending queryId={data.grades} />
              ) : data.grades.length === 0 ? (
                <div className="empty">
                  <p className="mute">還沒有成績資料。修過這門課的人可以投稿成績分布，第一份會直接公開。</p>
                  <Link className="button-text" to={`/grades/new?course=${course.course_code}`}>
                    投稿成績
                  </Link>
                </div>
              ) : (
                <>
                  <GradeTable grades={data.grades} />
                  <p className="caption grade-note">
                    「—」表示來源沒有提供。A 以上＝A+、A、A- 合計；及格＝100% 減去 F。人數有提供時才顯示。
                  </p>
                </>
              )}
              {cancelled.map((o) => (
                <p key={o.offering_id} className="caption grade-note">
                  {formatTerm(o)} 第 {o.class_code} 班（{formatInstructors(o.instructors)}）<Flag>已停開</Flag>，沒有成績
                </p>
              ))}
            </section>

            <section className="course-body__reviews" aria-labelledby="reviews-title">
              <div className="section-head">
                <h2 id="reviews-title" className="section-title">
                  評語
                  <span className="section-title__count">{formatInt(course.internal_count)} 篇</span>
                </h2>
                <Link className="button-primary only-desktop" to={`/remarks/new?course=${course.course_code}`}>
                  發表評價
                </Link>
              </div>
              {typeof internal === "string" ? (
                <QueryPending queryId={internal} />
              ) : (
                <ReviewList remarks={internal} total={course.internal_count} courseCode={course.course_code} />
              )}
            </section>

            <section className="course-body__articles" aria-labelledby="articles-title">
              <h2 id="articles-title" className="section-title">
                站外文章
                <span className="section-title__count">{formatInt(course.external_count)} 篇</span>
              </h2>
              {typeof external === "string" ? <QueryPending queryId={external} /> : <ArticleList remarks={external} />}
            </section>
          </div>
        </article>
      </div>

      {/* 手機底部按鈕列 */}
      <div className="action-bar only-mobile">
        <span className="caption">修過這門課嗎？</span>
        <Link className="button-primary" to={`/remarks/new?course=${course.course_code}`}>
          發表評價
        </Link>
      </div>
    </PreviewFrame>
  );
}
