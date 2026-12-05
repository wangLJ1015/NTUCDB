// P-10 我的頁面：分頁（我的評價、我的留言、我的投稿、我的收藏）；分頁與頁碼放在網址（UI-11）。
// API-27（U07）、API-28（U08）、API-18、API-25。
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api } from "../api/endpoints";
import { keys } from "../api/keys";
import { COMMENT_STATUS, GRADE_STATUS, REMARK_STATUS } from "../api/labels";
import type { ActivityItem, ActivityType, RemarkItem, RemarkStatus } from "../api/types";
import { useViewer } from "../app/auth";
import { status } from "../app/status";
import { Async, Skeleton } from "../components/Async";
import { ConfirmAction } from "../components/ConfirmAction";
import { Flag } from "../components/ledger";
import { Pager, useOffset, useUrlParams } from "../components/Pager";
import { ArticleEntry, ReviewEntry } from "../components/remarks";
import { formatDateTime, formatTerm } from "../lib/format";
import { useDocumentTitle } from "../lib/useDocumentTitle";

const LIMIT = 20;
const TABS = [
  ["remark", "我的評價"],
  ["comment", "我的留言"],
  ["grade", "我的投稿"],
  ["bookmark", "我的收藏"],
] as const;
type Tab = (typeof TABS)[number][0];

function statusText(item: ActivityItem): string {
  if (item.item_type === "remark") return REMARK_STATUS[item.status as RemarkStatus] ?? item.status;
  if (item.item_type === "comment") return COMMENT_STATUS[item.status] ?? item.status;
  return GRADE_STATUS[item.status] ?? item.status;
}

function ActivityRow({ item }: { item: ActivityItem }) {
  const client = useQueryClient();
  const refresh = () => void client.invalidateQueries({ queryKey: keys.my.all });
  const course = (
    <Link to={`/courses/${encodeURIComponent(item.course_code)}`}>
      <span className="mono">{item.course_code}</span> {item.course_name}
    </Link>
  );
  return (
    <li className="activity">
      <p className="activity__head">
        {course}
        <span className="caption num">
          {formatTerm(item.offering)}・流水號 {item.offering.serial_no}
        </span>
      </p>
      <p className="activity__flags">
        <Flag>{statusText(item)}</Flag>
        {item.is_anonymous && <Flag>匿名</Flag>}
        <span className="caption">
          {formatDateTime(item.created_at)} 送出
          {item.updated_at !== item.created_at && `・${formatDateTime(item.updated_at)} 更新`}
        </span>
      </p>
      {item.excerpt && <p className="activity__excerpt">{item.excerpt}</p>}
      {item.item_type === "remark" && item.status === "Rejected" && (
        <p className="caption">被退回的評價可以修改後重新送審。</p>
      )}
      <div className="row-actions">
        {item.item_type !== "grade" && item.remark_id !== null && item.status !== "Deleted" && (
          <Link className="button-text" to={`/remarks/${item.remark_id}`}>
            {item.item_type === "remark" ? "查看評價" : "查看留言所在的評價"}
          </Link>
        )}
        {item.item_type === "remark" && item.status !== "Deleted" && item.status !== "Hidden" && (
          <Link className="button-text" to={`/remarks/${item.item_id}/edit`}>
            修改評價
          </Link>
        )}
        {item.item_type === "remark" && item.status !== "Deleted" && (
          <ConfirmAction
            variant="text"
            label="撤回評價"
            title="撤回這篇評價？"
            description="撤回後評價不再公開，也不能恢復。"
            danger
            onConfirm={async () => {
              await api.withdrawRemark(item.item_id);
              status.notify("已撤回評價");
              refresh();
            }}
          />
        )}
        {item.item_type === "comment" && item.status === "Visible" && (
          <ConfirmAction
            variant="text"
            label="刪除留言"
            title="刪除這則留言？"
            description="刪除後不能恢復。"
            danger
            onConfirm={async () => {
              await api.deleteComment(item.item_id);
              status.notify("已刪除留言");
              refresh();
            }}
          />
        )}
      </div>
    </li>
  );
}

const EMPTY_TEXT: Record<Tab, string> = {
  remark: "你還沒有發表評價。",
  comment: "你還沒有留言。",
  grade: "你還沒有投稿成績。",
  bookmark: "你還沒有收藏評價。在評價旁按「收藏」就會出現在這裡。",
};

function ActivityTab({ type, offset }: { type: ActivityType; offset: number }) {
  const f = { type, limit: LIMIT, offset };
  const q = useQuery({ queryKey: keys.my.activity(f), queryFn: () => api.activity(f), placeholderData: keepPreviousData });
  return (
    <Async query={q} skeleton={<Skeleton lines={8} />}>
      {(data) =>
        data.items.length === 0 ? (
          <div className="empty">
            <p className="mute">{EMPTY_TEXT[type]}</p>
            {type === "remark" && (
              <Link className="button-text" to="/remarks/new">
                發表評價
              </Link>
            )}
            {type === "grade" && (
              <Link className="button-text" to="/grades/new">
                投稿成績
              </Link>
            )}
          </div>
        ) : (
          <>
            <ol className="activity-list">
              {data.items.map((item) => (
                <ActivityRow key={`${item.item_type}-${item.item_id}`} item={item} />
              ))}
            </ol>
            <Pager offset={offset} limit={LIMIT} hasMore={data.has_more} />
          </>
        )
      }
    </Async>
  );
}

function BookmarkTab({ offset }: { offset: number }) {
  const f = { limit: LIMIT, offset };
  const q = useQuery({ queryKey: keys.my.bookmarks(f), queryFn: () => api.bookmarks(f), placeholderData: keepPreviousData });
  return (
    <Async query={q} skeleton={<Skeleton lines={8} />}>
      {(data) =>
        data.items.length === 0 ? (
          <p className="mute">{EMPTY_TEXT.bookmark}</p>
        ) : (
          <>
            <ol className="reviews reviews--all">
              {data.items.map((b) =>
                b.is_available ? (
                  (b.remark as RemarkItem).kind === "internal" ? (
                    <ReviewEntry key={b.remark.remark_id} remark={b.remark as RemarkItem} invalidate={[keys.my.bookmarksAll]} />
                  ) : (
                    <ArticleEntry key={b.remark.remark_id} remark={b.remark as RemarkItem} invalidate={[keys.my.bookmarksAll]} />
                  )
                ) : (
                  <li key={b.remark.remark_id} className="review">
                    <p className="mute">這篇評價目前沒有公開（可能已被撤回或隱藏）。</p>
                    <p className="caption">{formatDateTime(b.bookmarked_at)} 收藏</p>
                  </li>
                ),
              )}
            </ol>
            <Pager offset={offset} limit={LIMIT} hasMore={data.has_more} />
          </>
        )
      }
    </Async>
  );
}

export function MePage() {
  useDocumentTitle("我的頁面");
  const viewer = useViewer();
  const [params] = useUrlParams();
  const offset = useOffset();
  const tabParam = params.get("tab");
  const tab: Tab = TABS.some(([k]) => k === tabParam) ? (tabParam as Tab) : "remark";

  return (
    <div className="page">
      <header className="page-head">
        <h1 className="page-title">我的頁面</h1>
        <p className="mute">
          <span className="user-text">{viewer.user?.username}</span>・
          <Link to="/me/settings">帳號設定</Link>
        </p>
      </header>
      <nav className="tabs" aria-label="我的頁面分頁">
        {TABS.map(([key, label]) => (
          <Link key={key} to={`/me?tab=${key}`} aria-current={tab === key ? "page" : undefined}>
            {label}
          </Link>
        ))}
      </nav>
      <section className="tab-panel" aria-label={TABS.find(([k]) => k === tab)![1]}>
        {tab === "bookmark" ? <BookmarkTab offset={offset} /> : <ActivityTab type={tab} offset={offset} />}
      </section>
    </div>
  );
}
