// P-03 課程頁（pages.md 第 2 節；版面依藍圖 3.0.15、3.0.16）：
// 上排（課程資料、平均與四項分數）→ AI 摘要帶 → 歷年成績、開課班次、站外文章、評語。
// 每個區塊各自讀取，查詢未完成（501）只影響用到該查詢的區塊（pages.md 4.1）。
// 評價的站內／站外切換、班次與標籤篩選、排序放在網址的查詢參數（UI-11）。
import { useInfiniteQuery, useQuery, type UseQueryResult } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useParams } from "react-router-dom";

import { api } from "../api/endpoints";
import { isApiError } from "../api/errors";
import { keys } from "../api/keys";
import type { CourseDetail, OfferingGrades, OfferingItem, RemarkItem, RemarkKind, RemarkSort } from "../api/types";
import { useViewer } from "../app/auth";
import { Async, BlockError, Loading, Refresh, Skeleton } from "../components/Async";
import { ClampText, Expand } from "../components/ClampText";
import { SelectField, TextField } from "../components/forms";
import { GradeTable } from "../components/GradeTable";
import { Flag, ScoreBoard } from "../components/ledger";
import { useUrlParams } from "../components/Pager";
import { Segmented } from "../components/Segmented";
import { ArticleEntry, ReviewEntry } from "../components/remarks";
import { formatClass, formatDate, formatInstructors, formatInt, formatMonthDay, formatOffering, formatScore, formatTerm } from "../lib/format";
import { currentTerm, sameTerm } from "../lib/term";
import { useDocumentTitle } from "../lib/useDocumentTitle";
import { useFreshIds } from "../lib/useFreshIds";
import { useMediaQuery } from "../lib/useMediaQuery";
import { NotFoundPage } from "./StatusPages";

const PAGE = 10;
const SORTS: Record<RemarkSort, string> = { newest: "最新", likes: "讚數多到少", avg_score: "平均分數高到低" };
const KINDS = [
  ["", "全部"],
  ["internal", "站內評價"],
  ["external", "站外文章"],
] as const;

function offeringText(o: OfferingItem): string {
  return [`${formatTerm(o)} ${formatInstructors(o.instructors)}`, o.schedule_text && `週${o.schedule_text} 節`, o.location_text]
    .filter(Boolean)
    .join("・");
}

/** 上排左側的「本學期」一行：目前學期的 Active 班次（多班時列第一班並註明班數） */
function CurrentLine({ offerings }: { offerings: UseQueryResult<{ items: OfferingItem[] }> }) {
  if (offerings.isPending) return <p className="course-top__sub">　</p>;
  if (offerings.isError) return null;
  const now = offerings.data.items.filter((o) => o.status === "Active" && sameTerm(o, currentTerm()));
  if (now.length === 0) return <p className="course-top__sub">本學期沒有開課</p>;
  return (
    <p className="course-top__sub">
      本學期：{offeringText(now[0])}
      {now.length > 1 && `，共 ${formatInt(now.length)} 班`}
    </p>
  );
}

function CourseTop({ course, offerings }: { course: CourseDetail; offerings: UseQueryResult<{ items: OfferingItem[] }> }) {
  const viewer = useViewer();
  return (
    <header className="course-top">
      <div className="course-top__ident">
        <p className="caption course-top__meta">
          {course.dept.dept_name}・<span className="mono">{course.course_code}</span>・識別碼{" "}
          <span className="mono">{course.course_identifier}</span>・{formatInt(course.credits)} 學分
        </p>
        <h1 className="course-title">{course.course_name}</h1>
        <CurrentLine offerings={offerings} />
        {(course.status === "Deleted" || !course.is_recently_offered) && (
          <p className="course-top__flags">
            {course.status === "Deleted" && <Flag>已刪除</Flag>}
            {course.status === "Deleted" && viewer.isAdmin && (
              <Link className="button-text" to={`/admin/master?${new URLSearchParams({ tab: "courses", q: course.course_code })}`}>
                到主檔維護恢復這門課
              </Link>
            )}
            {!course.is_recently_offered && <Flag>近期未開課</Flag>}
            {!course.is_recently_offered && course.last_offered && (
              <span className="caption">最近一次是 {formatTerm(course.last_offered)}</span>
            )}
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
  );
}

function SummaryBand({ course }: { course: CourseDetail }) {
  return (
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
  );
}

/** 歷年成績：每個班次預設最新一份，有多份時可切換（BR-39） */
function GradesSection({ courseCode }: { courseCode: string }) {
  const grades = useQuery({ queryKey: keys.courses.grades(courseCode), queryFn: () => api.courseGrades(courseCode) });
  const [choice, setChoice] = useState<Record<number, number>>({});
  const multi = (grades.data?.items ?? []).filter((g) => g.reports.length > 1);
  return (
    <section className="course-body__grades" aria-labelledby="grades-title">
      <h2 id="grades-title" className="section-title">
        歷年成績分布（%）
        {grades.data && grades.data.items.length > 0 && (
          <span className="section-title__count">{formatInt(grades.data.items.length)} 個班次</span>
        )}
      </h2>
      <Async query={grades} skeleton={<Skeleton lines={5} />}>
        {(data) =>
          data.items.length === 0 ? (
            <div className="empty">
              <p className="mute">還沒有成績資料。修過這門課的人可以投稿成績分布，第一份會直接公開。</p>
              <Link className="button-text" to={`/grades/new?course=${encodeURIComponent(courseCode)}`}>
                投稿成績
              </Link>
            </div>
          ) : (
            <>
              <GradeTable grades={data.items} choice={choice} />
              <p className="caption grade-note">
                「—」表示來源沒有提供。A 以上＝A+、A、A- 合計；及格＝100% 減去 F。人數有提供時才顯示。
              </p>
              {multi.length > 0 && <ReportSwitch grades={multi} choice={choice} onChange={setChoice} />}
            </>
          )
        }
      </Async>
    </section>
  );
}

function ReportSwitch({
  grades,
  choice,
  onChange,
}: {
  grades: OfferingGrades[];
  choice: Record<number, number>;
  onChange: (c: Record<number, number>) => void;
}) {
  return (
    <div className="report-switch">
      <p className="caption">以下班次有多份成績資料，各份不合併計算，可以切換要看哪一份：</p>
      {grades.map((g) => (
        <SelectField
          key={g.offering.offering_id}
          label={formatOffering(g.offering)}
          value={String(choice[g.offering.offering_id] ?? g.reports[0].report_id)}
          onChange={(e) => onChange({ ...choice, [g.offering.offering_id]: Number(e.target.value) })}
        >
          {g.reports.map((r, i) => (
            <option key={r.report_id} value={r.report_id}>
              {i === 0 ? "最新一份" : `第 ${g.reports.length - i} 份`}（{formatDate(r.submitted_at)} 送出）
            </option>
          ))}
        </SelectField>
      ))}
    </div>
  );
}

function OfferingsSection({ offerings, onPick }: { offerings: UseQueryResult<{ items: OfferingItem[] }>; onPick: (id: number) => void }) {
  return (
    <section className="course-body__offerings" aria-labelledby="offerings-title">
      <h2 id="offerings-title" className="section-title">
        歷年開課
        {offerings.data && <span className="section-title__count">{formatInt(offerings.data.items.length)} 個班次</span>}
      </h2>
      <Async query={offerings} skeleton={<Skeleton lines={4} />}>
        {(data) =>
          data.items.length === 0 ? (
            <p className="mute">沒有開課紀錄。</p>
          ) : (
            <ul className="offering-list">
              {data.items.map((o) => (
                <li key={o.offering_id} className="offering-row">
                  <div className="offering-row__main">
                    <p>
                      <span className="grade-term">{formatTerm(o)}</span> {formatClass(o.class_code)}{" "}
                      <span className="overflow-text">{formatInstructors(o.instructors)}</span>
                      {o.status === "Cancelled" && (
                        <>
                          {" "}
                          <Flag>已停開</Flag>
                        </>
                      )}
                    </p>
                    <p className="caption num">
                      {[o.schedule_text && `週${o.schedule_text} 節`, o.location_text, `流水號 ${o.serial_no}`].filter(Boolean).join("・")}
                      {o.offering_course_name && <>・當期課名 {o.offering_course_name}</>}
                    </p>
                  </div>
                  <p className="offering-row__stats caption num">
                    評價 {formatInt(o.remark_count)} 篇・平均 {formatScore(o.avg_score)}
                    {o.has_grade_report && "・有成績"}
                  </p>
                  {o.remark_count > 0 && (
                    <button type="button" className="button-text" onClick={() => onPick(o.offering_id)}>
                      只看這班的評價
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )
        }
      </Async>
    </section>
  );
}

/** 評價列表：useInfiniteQuery 依 limit／offset 載入更多（API-13 分頁） */
function useRemarkList(courseCode: string, kind: RemarkKind, filters: { offering_id?: number; tag?: string; sort: RemarkSort }, enabled: boolean) {
  const f = { kind, ...filters };
  return useInfiniteQuery({
    queryKey: keys.courses.remarks(courseCode, f),
    queryFn: ({ pageParam }) => api.courseRemarks(courseCode, { ...f, limit: PAGE, offset: pageParam }),
    initialPageParam: 0,
    getNextPageParam: (last) => (last.has_more ? last.offset + last.limit : undefined),
    enabled,
    // 換篩選或排序時保留上一份結果（3.0.18 UX-3），換課程時不保留
    placeholderData: (previous, previousQuery) => (previousQuery?.queryKey[2] === courseCode ? previous : undefined),
  });
}

function RemarkFilters({
  offerings,
  kind,
  offeringId,
  tag,
  sort,
  update,
}: {
  offerings: OfferingItem[];
  kind: string;
  offeringId: string;
  tag: string;
  sort: RemarkSort;
  update: (c: Record<string, string | null>) => void;
}) {
  // 網址的 tag 改變時（例如按上一頁），呼叫端以 key 重新建立這個元件，輸入框跟著更新
  const [draft, setDraft] = useState(tag);
  const submitTag = (e: FormEvent) => {
    e.preventDefault();
    update({ tag: draft.trim() });
  };
  return (
    <div className="remark-filters" role="group" aria-label="評價的篩選與排序">
      <div className="field">
        <span className="field__label" id="kind-label">
          評價來源
        </span>
        <Segmented name="remark-kind" labelledBy="kind-label" options={KINDS} value={kind} onChange={(value) => update({ kind: value })} />
      </div>
      <SelectField label="班次" value={offeringId} onChange={(e) => update({ offering: e.target.value })}>
        <option value="">全部班次</option>
        {offerings.map((o) => (
          <option key={o.offering_id} value={o.offering_id}>
            {formatOffering(o)}
            {o.status === "Cancelled" ? "（已停開）" : ""}
          </option>
        ))}
      </SelectField>
      <form className="remark-filters__tag" onSubmit={submitTag}>
        <TextField label="標籤" value={draft} onChange={(e) => setDraft(e.target.value)} autoComplete="off" />
        <button type="submit" className="button-secondary">
          套用標籤
        </button>
      </form>
      <SelectField label="排序" value={sort} onChange={(e) => update({ sort: e.target.value === "newest" ? null : e.target.value })}>
        {(Object.keys(SORTS) as RemarkSort[]).map((k) => (
          <option key={k} value={k}>
            {SORTS[k]}
          </option>
        ))}
      </SelectField>
      {(offeringId || tag || kind) && (
        <button type="button" className="button-text" onClick={() => update({ kind: null, offering: null, tag: null })}>
          清除評價篩選
        </button>
      )}
    </div>
  );
}

/** 列表的範圍：篩選條件與已載入的頁數。範圍改變（換篩選、載入更多）時多出來的項目不算 SSE 新增 */
function listScope(list: ReturnType<typeof useRemarkList>): string {
  return list.isPlaceholderData ? "placeholder" : `${list.data?.pageParams.length ?? 0}`;
}

function preview(text: string | null): string {
  const t = (text ?? "").replace(/\s+/g, " ").trim();
  return t.length > 60 ? `${t.slice(0, 60)}…` : t;
}

function ReviewsSection({ courseCode, total, list, filtered }: { courseCode: string; total: number; list: ReturnType<typeof useRemarkList>; filtered: boolean }) {
  const [showAll, setShowAll] = useState(false);
  const mobile = useMediaQuery("(max-width: 899.98px)");
  const write = `/remarks/new?course=${encodeURIComponent(courseCode)}`;
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const byId = new Map(items.map((r) => [r.remark_id, r]));
  const fresh = useFreshIds(listScope(list), items.map((r) => r.remark_id), (id) => `新的站內評價：${preview(byId.get(id)?.content ?? null)}`);
  // 手機版先列兩篇，「看全部」以 grid-template-rows 展開其餘（3.0.18 UX-3）；桌面一律全部顯示
  const collapsed = mobile && !showAll;
  const entry = (r: RemarkItem) => <ReviewEntry key={r.remark_id} remark={r} fresh={fresh.has(r.remark_id)} />;
  return (
    <section className="course-body__reviews" aria-labelledby="reviews-title">
      <div className="section-head">
        <h2 id="reviews-title" className="section-title">
          評語
          <span className="section-title__count">{formatInt(total)} 篇</span>
        </h2>
        <Link className="button-primary only-desktop" to={write}>
          發表評價
        </Link>
      </div>
      {list.isPending ? (
        <Loading skeleton={<Skeleton lines={8} />} />
      ) : list.isError ? (
        <BlockError error={list.error} onRetry={() => void list.refetch()} />
      ) : items.length === 0 ? (
        <div className="empty">
          <p>{filtered ? "沒有符合篩選條件的站內評價。" : "還沒有站內評價。修過這門課的人可以分享上課方式、作業與考試的經驗。"}</p>
          {!filtered && (
            <Link className="button-text" to={write}>
              發表第一篇評價
            </Link>
          )}
        </div>
      ) : (
        <Refresh stale={list.isPlaceholderData}>
          <ol className="reviews">{items.slice(0, 2).map(entry)}</ol>
          {items.length > 2 && (
            <Expand id="reviews-rest" open={!collapsed}>
              <ol className="reviews reviews--rest" start={3}>
                {items.slice(2).map(entry)}
              </ol>
            </Expand>
          )}
          {items.length > 2 && collapsed && (
            <button type="button" className="button-text" aria-expanded="false" aria-controls="reviews-rest" onClick={() => setShowAll(true)}>
              看全部 {formatInt(Math.max(items.length, total))} 篇
            </button>
          )}
          {list.hasNextPage && !collapsed && <MoreButton list={list} label="載入更多評語" />}
        </Refresh>
      )}
    </section>
  );
}

function MoreButton({ list, label }: { list: ReturnType<typeof useRemarkList>; label: string }) {
  return (
    <button type="button" className="button-secondary load-more" disabled={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>
      {list.isFetchingNextPage ? "讀取中…" : label}
    </button>
  );
}

function ArticlesSection({ total, list, filtered }: { total: number; list: ReturnType<typeof useRemarkList>; filtered: boolean }) {
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const byId = new Map(items.map((r) => [r.remark_id, r]));
  const fresh = useFreshIds(listScope(list), items.map((r) => r.remark_id), (id) => `新的站外文章：${byId.get(id)?.article?.title ?? ""}`);
  return (
    <section className="course-body__articles" aria-labelledby="articles-title">
      <h2 id="articles-title" className="section-title">
        站外文章
        <span className="section-title__count">{formatInt(total)} 篇</span>
      </h2>
      {list.isPending ? (
        <Loading skeleton={<Skeleton lines={4} />} />
      ) : list.isError ? (
        <BlockError error={list.error} onRetry={() => void list.refetch()} />
      ) : items.length === 0 ? (
        <p className="empty mute">{filtered ? "沒有符合篩選條件的站外文章。" : "還沒有收錄 PTT 或 Dcard 的文章。"}</p>
      ) : (
        <Refresh stale={list.isPlaceholderData}>
          <ul className="articles">
            {items.map((r) => (
              <ArticleEntry key={r.remark_id} remark={r} fresh={fresh.has(r.remark_id)} />
            ))}
          </ul>
          {list.hasNextPage && <MoreButton list={list} label="載入更多文章" />}
        </Refresh>
      )}
    </section>
  );
}

export function CoursePage() {
  const { courseCode = "" } = useParams();
  const location = useLocation();
  const [params, update] = useUrlParams();
  const from = params.get("from");
  const referrer = from === "search" || from === "remark" || from === "bookmark" ? from : "direct";
  const mergedNote = (location.state as { mergedFrom?: string } | null)?.mergedFrom;

  const course = useQuery({
    queryKey: keys.courses.detail(courseCode),
    queryFn: () => api.course(courseCode, { referrer, search_event_id: params.get("sid") }),
  });
  const offerings = useQuery({ queryKey: keys.courses.offerings(courseCode), queryFn: () => api.courseOfferings(courseCode) });

  const kind = params.get("kind") ?? "";
  const offeringId = params.get("offering") ?? "";
  const tag = params.get("tag") ?? "";
  const sortParam = params.get("sort") ?? "newest";
  const sort: RemarkSort = sortParam in SORTS ? (sortParam as RemarkSort) : "newest";
  const filters = { offering_id: offeringId ? Number(offeringId) : undefined, tag: tag || undefined, sort };
  const internal = useRemarkList(courseCode, "internal", filters, kind !== "external");
  const external = useRemarkList(courseCode, "external", filters, kind !== "internal");
  const filtered = Boolean(offeringId || tag);
  // 與 styles/layout.css 下方兩欄的斷點一致
  const wide = useMediaQuery("(min-width: 1200px)");

  useDocumentTitle(course.data?.course_name ?? null);

  // 課程已併入他課：以取代歷史紀錄的方式導向（pages.md 第 2 節）
  if (course.data?.redirect_to) {
    return <Navigate to={`/courses/${encodeURIComponent(course.data.redirect_to)}`} replace state={{ mergedFrom: `${course.data.course_code} ${course.data.course_name}` }} />;
  }
  if (course.isError && isApiError(course.error) && course.error.status === 404) {
    return <NotFoundPage message="找不到這門課，可能是課號打錯，或這門課已被刪除。" />;
  }

  const write = `/remarks/new?course=${encodeURIComponent(courseCode)}`;
  const pickOffering = (id: number) => {
    update({ offering: String(id), kind: null }, { keepOffset: true });
    document.getElementById("reviews-title")?.scrollIntoView({ block: "start" });
  };
  const articles = kind !== "internal" && <ArticlesSection total={course.data?.external_count ?? 0} list={external} filtered={filtered} />;

  return (
    <>
      <div className="page">
        {mergedNote && (
          <p className="merged-note" role="status">
            此課程已併入 {course.data ? `${course.data.course_code} ${course.data.course_name}` : courseCode}
            <span className="caption">（原本開啟的是 {mergedNote}）</span>
          </p>
        )}
        <article className="course">
          {course.isPending ? (
            <Loading skeleton={<Skeleton lines={6} height="220px" />} />
          ) : course.isError ? (
            <BlockError error={course.error} onRetry={() => void course.refetch()} />
          ) : (
            <>
              <CourseTop course={course.data} offerings={offerings} />
              <SummaryBand course={course.data} />
            </>
          )}

          {/*
            兩欄（1200px 以上）時站外文章在左欄；單欄時依 3.0.15 手機版的順序放在評語之後。
            依寬度決定 DOM 位置，讓 Tab 的焦點順序和畫面順序一致（P8-r1 建議 9）。
          */}
          <div className="course-body course-body--full">
            <div className="course-body__left">
              <GradesSection courseCode={courseCode} />
              <OfferingsSection offerings={offerings} onPick={pickOffering} />
              {wide && articles}
            </div>
            <div className="course-body__right">
              <RemarkFilters key={tag} offerings={offerings.data?.items ?? []} kind={kind} offeringId={offeringId} tag={tag} sort={sort} update={(c) => update(c, { keepOffset: true })} />
              {kind !== "external" && (
                <ReviewsSection courseCode={courseCode} total={course.data?.internal_count ?? 0} list={internal} filtered={filtered} />
              )}
              {kind === "external" && wide && <p className="caption">目前只顯示站外文章（在左欄）。切回「全部」或「站內評價」可以看站內評語。</p>}
              {!wide && articles}
            </div>
          </div>
        </article>
      </div>

      {/* 手機底部按鈕列 */}
      <div className="action-bar only-mobile">
        <span className="caption">修過這門課嗎？</span>
        <Link className="button-primary" to={write}>
          發表評價
        </Link>
      </div>
    </>
  );
}
