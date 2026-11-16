"""合成資料：使用者、站內評價、留言、收藏、按讚、成績投稿與對應的管理紀錄（藍圖 P4）。

真實資料只有課程主檔（台大課程網）與 PTT 文章（含 Gemini 抽取的站外評價）；其餘都由這裡
以固定的亂數種子產生，`docs/report/data_provenance.md` 記錄這條界線。

分布與時間順序：

* 熱門程度：課程的被評價次數、評價的讚數與留言數都依冪律（Zipf）分配。
* 分數：每門課有自己的傾向，各項分數在傾向附近取整數，涼度與甜度正相關。
* 時間：使用者在網站開放（`SITE_OPEN`）之後註冊；評價不早於作者註冊，也不早於該學期開始
  （歷史學期為學期結束後）；核准不早於送出；留言、收藏、按讚不早於評價公開，也不早於該
  使用者註冊；成績投稿不早於學期結束。所有時間都不晚於 `as_of`。
* 站外評價在 ETL 執行時才公開，所以合成的互動只落在站內評價上，不會早於公開時間。
* 狀態：評價有 Pending、Published、Rejected、Hidden、Deleted；留言有 Visible、Hidden、Deleted；
  每個 Admin 動作都寫進 MODERATION_LOG 或 COMMENT_MODERATION_LOG（BR-45），核准者不是作者
  （BR-22）。成績的第一份直接公開，其餘待審或由 Admin 審核（BR-38，審核者不是投稿者）。

整個階段在一個交易中以 COPY 寫入；已經有合成使用者（`syn_` 開頭）時整個略過，所以可以重跑。
`REMARK.like_count` 在 COPY 之後依 `REMARK_LIKE` 重算（資料字典「跨表的衍生資料冗餘」）。
"""

from __future__ import annotations

import bisect
import itertools
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from etl.gemini import TAG_VOCABULARY

SEED = 20261116
USER_PREFIX = "syn_"
SITE_OPEN = datetime(2025, 9, 1, tzinfo=UTC)
TAIPEI_OFFSET = timedelta(hours=8)


@dataclass
class Volumes:
    users: int = 3000
    internal_reviews: int = 12000
    comments: int = 20000
    likes: int = 80000
    bookmarks: int = 15000
    grade_offering_share: float = 0.7  # 歷史班次中有成績投稿的比例


@dataclass
class OfferingInfo:
    offering_id: int
    course_code: str
    academic_year: int
    term: int
    status: str


@dataclass
class SyntheticResult:
    counts: Counter = field(default_factory=Counter)
    skipped: bool = False


def term_start(year: int, term: int) -> datetime:
    """學期開始的大約時間（台北時間 0 點）。學年度 + 1911 為西元年。"""
    ad = year + 1911
    local = {1: datetime(ad, 9, 1), 2: datetime(ad + 1, 2, 15), 3: datetime(ad + 1, 7, 1)}[term]
    return (local - TAIPEI_OFFSET).replace(tzinfo=UTC)


def term_end(year: int, term: int) -> datetime:
    ad = year + 1911
    local = {1: datetime(ad + 1, 1, 15), 2: datetime(ad + 1, 6, 20), 3: datetime(ad + 1, 8, 25)}[
        term
    ]
    return (local - TAIPEI_OFFSET).replace(tzinfo=UTC)


class Zipf:
    """在 n 個項目上依 1 / rank^s 抽樣（rank 由 shuffle 決定）。"""

    def __init__(self, rng: random.Random, items: list, s: float = 1.05) -> None:
        self.items = list(items)
        rng.shuffle(self.items)
        weights = [1 / (rank**s) for rank in range(1, len(self.items) + 1)]
        self.cum = list(itertools.accumulate(weights))
        self.rng = rng

    def draw(self):
        x = self.rng.random() * self.cum[-1]
        return self.items[bisect.bisect_left(self.cum, x)]


def _between(rng: random.Random, start: datetime, end: datetime) -> datetime:
    if end <= start:
        return start
    span = (end - start).total_seconds()
    # 偏向較早的時間（近期的活動較少，避免全部擠在 as_of 前）
    return start + timedelta(seconds=span * rng.random() ** 1.2)


def _clamp(x: float) -> int:
    return max(1, min(5, int(round(x))))


PHRASES = {
    "quality_hi": ["老師講解很清楚", "上課節奏掌握得很好", "非常推薦這門課", "老師很用心準備教材"],
    "quality_lo": ["上課有點混亂", "老師常常離題", "投影片和課本差不多", "不太推薦"],
    "cool_hi": ["作業不多", "幾乎不用花課外時間", "期末只有一份報告", "很輕鬆"],
    "cool_lo": ["每週都有作業", "需要花很多時間準備", "報告和小考很多", "負擔不小"],
    "sweet_hi": ["給分很甜", "認真上課大多能拿到 A", "老師給分大方"],
    "sweet_lo": ["給分偏硬", "考試很難拿高分", "有不少人被當"],
    "subst_hi": ["內容很扎實", "學到很多東西", "對之後的課很有幫助"],
    "subst_lo": ["內容比較淺", "學到的東西有限", "偏向概論"],
    "closing": ["整體來說", "總結一下", "給學弟妹參考", "以上是個人心得"],
}


def review_text(rng: random.Random, scores: tuple[int, int, int, int]) -> str:
    q, c, s, u = scores
    parts = [
        rng.choice(PHRASES["quality_hi" if q >= 3 else "quality_lo"]),
        rng.choice(PHRASES["cool_hi" if c >= 3 else "cool_lo"]),
        rng.choice(PHRASES["sweet_hi" if s >= 3 else "sweet_lo"]),
        rng.choice(PHRASES["subst_hi" if u >= 3 else "subst_lo"]),
    ]
    rng.shuffle(parts)
    return "，".join(parts) + f"。{rng.choice(PHRASES['closing'])}，推薦指數 {q}/5。（合成資料）"


def tags_for(rng: random.Random, scores: tuple[int, int, int, int]) -> list[str]:
    """依分數挑標籤（模擬 W-28 的 AI 標籤抽取），只用固定字彙。"""
    q, c, s, u = scores
    candidates = []
    if c >= 4:
        candidates += ["涼課", "作業少"]
    if c <= 2:
        candidates += ["作業多", "報告多"]
    if s >= 4:
        candidates.append("甜課")
    if s <= 2:
        candidates += ["給分嚴格", "考試難"]
    if u >= 4 and c <= 2:
        candidates.append("硬課")
    if q >= 4:
        candidates += ["教學清楚", "老師用心", "內容有趣"]
    if u >= 4:
        candidates.append("內容實用")
    candidates += ["會點名", "不點名", "分組報告", "有錄影", "英文授課"][: rng.randint(0, 2)]
    picked = sorted(set(rng.sample(candidates, k=min(len(candidates), rng.randint(0, 4)))))
    assert all(tag in TAG_VOCABULARY for tag in picked)
    return picked


COMMENT_TEXTS = [
    "謝謝分享！",
    "請問期中考是什麼形式？",
    "同意，老師真的很好",
    "這學期好像有改評分方式",
    "推推，很有參考價值",
    "請問需要先修什麼課嗎？",
    "我修的那學期作業比較多",
    "感謝詳細的心得",
]
REJECT_REASONS = ["內容與課程無關", "含有人身攻擊", "內容過短，無法提供參考"]
HIDE_REASONS = ["經檢舉後隱藏", "內容需要再確認"]


def grade_distribution(rng: random.Random) -> list[Decimal | None]:
    """十個等第的比例：加總 100（四捨五入到小數兩位後不超過 102）；少數等第留空。"""
    center = rng.uniform(1.5, 4.0)  # 越小越甜
    weights = [math.exp(-((i - center) ** 2) / rng.uniform(2, 6)) for i in range(10)]
    total = sum(weights)
    values: list[Decimal | None] = []
    for w in weights:
        pct = Decimal(100 * w / total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        values.append(pct)
    if rng.random() < 0.3:
        # 論壇整理的資料常常只列前幾個等第
        cut = rng.randint(4, 8)
        values = values[:cut] + [None] * (10 - cut)
    return values


def _copy(cur: psycopg.Cursor, table: str, columns: list[str], rows: list[tuple]) -> None:
    if not rows:
        return
    with cur.copy(f"COPY {table} ({', '.join(columns)}) FROM STDIN") as copy:
        for row in rows:
            copy.write_row(row)


def _next_id(cur: psycopg.Cursor, table: str, column: str) -> int:
    return cur.execute(f"SELECT coalesce(max({column}), 0) + 1 FROM {table}").fetchone()[0]


def _sync_identity(cur: psycopg.Cursor, table: str, column: str) -> None:
    cur.execute(
        f"SELECT setval(pg_get_serial_sequence('{table}', '{column}'), "
        f"(SELECT coalesce(max({column}), 1) FROM {table}))"
    )


def generate(
    conn: psycopg.Connection,
    *,
    as_of: datetime,
    volumes: Volumes | None = None,
    seed: int = SEED,
) -> SyntheticResult:
    """在目前的交易中寫入合成資料；呼叫端負責提交。"""
    volumes = volumes or Volumes()
    rng = random.Random(seed)
    result = SyntheticResult()
    cur = conn.cursor()

    exists = cur.execute(
        "SELECT 1 FROM app_user WHERE username LIKE %(p)s LIMIT 1", {"p": USER_PREFIX + "%"}
    ).fetchone()
    if exists:
        result.skipped = True
        return result

    admins = cur.execute("SELECT admin_id, user_id FROM admin ORDER BY admin_id").fetchall()
    if len(admins) < 2:
        raise RuntimeError("至少要有兩位 Admin（種子資料 admin1、admin2）")
    admin_ids = [a for a, _ in admins]

    offerings = [
        OfferingInfo(*row)
        for row in cur.execute(
            "SELECT offering_id, course_code, academic_year, term, status FROM course_offering "
            "ORDER BY offering_id"
        ).fetchall()
    ]
    if not offerings:
        raise RuntimeError("沒有任何班次，請先匯入課程資料")
    by_course: dict[str, list[OfferingInfo]] = defaultdict(list)
    for off in offerings:
        if off.status == "Active":  # 已停開的班次不能再發表評價（BR-59）
            by_course[off.course_code].append(off)

    # ---- 使用者 --------------------------------------------------------
    first_user = _next_id(cur, "app_user", "user_id")
    user_rows = []
    users = []  # (user_id, created_at, status)
    for i in range(volumes.users):
        user_id = first_user + i
        created = _between(rng, SITE_OPEN, as_of - timedelta(days=3))
        roll = rng.random()
        status = "Active" if roll < 0.97 else ("Suspended" if roll < 0.99 else "Deleted")
        name = f"{USER_PREFIX}u{i + 1:05d}"
        user_rows.append((user_id, name, f"{name}@ntucdb.invalid", "!", status, created))
        users.append((user_id, created, status))
    _copy(
        cur,
        "app_user",
        ["user_id", "username", "email", "password_hash", "account_status", "created_at"],
        user_rows,
    )
    _sync_identity(cur, "app_user", "user_id")
    result.counts["app_user"] = len(user_rows)
    active_users = [u for u in users if u[2] == "Active"]
    interacting_users = [u for u in users if u[2] != "Deleted"]

    # ---- 站內評價 ------------------------------------------------------
    course_codes = sorted(by_course)
    course_pick = Zipf(rng, course_codes, s=0.9)
    bias = {
        code: (rng.gauss(3.6, 0.7), rng.gauss(3.2, 0.8), rng.gauss(3.0, 0.6))
        for code in course_codes
    }
    author_pick = Zipf(rng, interacting_users, s=0.6)

    first_remark = _next_id(cur, "remark", "remark_id")
    remark_rows, internal_rows, tag_rows, log_rows = [], [], [], []
    published = []  # (remark_id, published_at)
    next_remark = first_remark
    for _ in range(volumes.internal_reviews):
        code = course_pick.draw()
        off = rng.choice(by_course[code])
        user_id, user_created, _status = author_pick.draw()
        current = term_end(off.academic_year, off.term) > as_of
        earliest = max(
            user_created,
            term_start(off.academic_year, off.term) + timedelta(days=30)
            if current
            else term_end(off.academic_year, off.term),
        )
        if earliest >= as_of - timedelta(days=1):
            continue
        created = _between(rng, earliest, as_of - timedelta(hours=6))
        qb, cb, sb = bias[code]
        q = _clamp(rng.gauss(qb, 0.9))
        c = _clamp(rng.gauss(cb, 0.9))
        s = _clamp(0.5 * c + 0.5 * rng.gauss(sb, 0.9))
        u = _clamp(rng.gauss(6 - cb, 0.9) * 0.6 + q * 0.4)
        scores = (q, c, s, u)

        roll = rng.random()
        status = (
            "Published"
            if roll < 0.85
            else "Pending"
            if roll < 0.92
            else "Rejected"
            if roll < 0.95
            else "Hidden"
            if roll < 0.97
            else "Deleted"
        )
        approver = rng.choice(admin_ids)
        reviewed = min(created + timedelta(hours=rng.uniform(1, 72)), as_of - timedelta(hours=1))
        published_at = None
        updated = created
        remark_id = next_remark
        next_remark += 1
        if status in ("Published", "Hidden", "Deleted") and not (
            status == "Deleted" and rng.random() < 0.4
        ):
            published_at = reviewed
            log_rows.append((remark_id, approver, "Approve", None, reviewed))
        if status == "Rejected":
            log_rows.append((remark_id, approver, "Reject", rng.choice(REJECT_REASONS), reviewed))
        if status == "Hidden":
            hide_at = _between(rng, reviewed, as_of - timedelta(minutes=30))
            log_rows.append(
                (remark_id, rng.choice(admin_ids), "Hide", rng.choice(HIDE_REASONS), hide_at)
            )
        if status == "Deleted":
            base = published_at or created
            withdraw = _between(rng, base, as_of - timedelta(minutes=30))
            if published_at is not None and rng.random() < 0.3:
                log_rows.append((remark_id, rng.choice(admin_ids), "Delete", "違反板規", withdraw))
            else:
                updated = withdraw  # 作者撤回（R9）更新 updated_at
        remark_rows.append(
            (
                remark_id,
                off.offering_id,
                q,
                c,
                s,
                u,
                "User",
                status,
                0,
                created,
                updated,
                published_at,
            )
        )
        internal_rows.append((remark_id, user_id, review_text(rng, scores), rng.random() < 0.3))
        if published_at is not None:
            for tag in tags_for(rng, scores):
                tag_rows.append((remark_id, tag))
        if status == "Published":
            published.append((remark_id, published_at))

    _copy(
        cur,
        "remark",
        [
            "remark_id", "offering_id", "quality_score", "coolness_score", "sweetness_score",
            "substance_score", "score_source", "status", "like_count", "created_at", "updated_at",
            "published_at",
        ],
        remark_rows,
    )  # fmt: skip
    _copy(
        cur, "internal_review", ["remark_id", "author_id", "content", "is_anonymous"], internal_rows
    )
    _copy(cur, "remark_tag", ["remark_id", "tag"], tag_rows)
    _sync_identity(cur, "remark", "remark_id")
    result.counts["remark"] = len(remark_rows)
    result.counts["internal_review"] = len(internal_rows)
    result.counts["remark_tag"] = len(tag_rows)

    first_log = _next_id(cur, "moderation_log", "log_id")
    _copy(
        cur,
        "moderation_log",
        ["log_id", "remark_id", "admin_id", "action", "reason", "action_at"],
        [(first_log + i, *row) for i, row in enumerate(sorted(log_rows, key=lambda r: r[4]))],
    )
    _sync_identity(cur, "moderation_log", "log_id")
    result.counts["moderation_log"] = len(log_rows)

    # ---- 互動：留言、收藏、按讚（只在已公開的站內評價上）-----------------
    remark_pick = Zipf(rng, published, s=0.8)
    user_pick = Zipf(rng, interacting_users, s=0.5)

    def interaction_time(remark_published: datetime, user_created: datetime) -> datetime | None:
        start = max(remark_published, user_created) + timedelta(minutes=1)
        if start >= as_of:
            return None
        return _between(rng, start, as_of - timedelta(seconds=1))

    def unique_pairs(target: int) -> list[tuple[int, int, datetime]]:
        seen: set[tuple[int, int]] = set()
        rows = []
        attempts = 0
        while len(rows) < target and attempts < target * 5:
            attempts += 1
            remark_id, pub = remark_pick.draw()
            user_id, created, _ = user_pick.draw()
            if (user_id, remark_id) in seen:
                continue
            at = interaction_time(pub, created)
            if at is None:
                continue
            seen.add((user_id, remark_id))
            rows.append((user_id, remark_id, at))
        return rows

    likes = unique_pairs(volumes.likes)
    _copy(cur, "remark_like", ["user_id", "remark_id", "created_at"], likes)
    bookmarks = unique_pairs(volumes.bookmarks)
    _copy(cur, "bookmark", ["user_id", "remark_id", "created_at"], bookmarks)
    result.counts["remark_like"] = len(likes)
    result.counts["bookmark"] = len(bookmarks)
    cur.execute(
        """
        UPDATE remark AS r SET like_count = l.n
        FROM (SELECT remark_id, count(*) AS n FROM remark_like GROUP BY remark_id) AS l
        WHERE r.remark_id = l.remark_id AND r.like_count <> l.n
        """
    )

    first_comment = _next_id(cur, "comment", "comment_id")
    comment_rows, comment_logs = [], []
    for _ in range(volumes.comments):
        remark_id, pub = remark_pick.draw()
        user_id, created, _ = user_pick.draw()
        at = interaction_time(pub, created)
        if at is None:
            continue
        comment_id = first_comment + len(comment_rows)
        roll = rng.random()
        status = "Visible" if roll < 0.94 else ("Hidden" if roll < 0.97 else "Deleted")
        updated = at
        if status == "Deleted":
            updated = _between(rng, at, as_of - timedelta(seconds=1))
        if status == "Hidden" or (status == "Visible" and rng.random() < 0.01):
            hide_at = _between(rng, at, as_of - timedelta(minutes=10))
            comment_logs.append(
                (comment_id, rng.choice(admin_ids), "Hide", "經檢舉後隱藏", hide_at)
            )
            if status == "Visible":  # 被隱藏後恢復（BR-58）
                restore_at = _between(rng, hide_at, as_of - timedelta(seconds=1))
                comment_logs.append(
                    (comment_id, rng.choice(admin_ids), "Restore", None, restore_at)
                )
        comment_rows.append(
            (comment_id, remark_id, user_id, rng.choice(COMMENT_TEXTS), status, at, updated)
        )
    _copy(
        cur,
        "comment",
        ["comment_id", "remark_id", "user_id", "content", "status", "created_at", "updated_at"],
        comment_rows,
    )
    _sync_identity(cur, "comment", "comment_id")
    first_clog = _next_id(cur, "comment_moderation_log", "log_id")
    _copy(
        cur,
        "comment_moderation_log",
        ["log_id", "comment_id", "admin_id", "action", "reason", "action_at"],
        [(first_clog + i, *row) for i, row in enumerate(sorted(comment_logs, key=lambda r: r[4]))],
    )
    _sync_identity(cur, "comment_moderation_log", "log_id")
    result.counts["comment"] = len(comment_rows)
    result.counts["comment_moderation_log"] = len(comment_logs)

    # ---- 成績投稿（只在已結束的學期、未停開的班次，BR-59）----------------
    finished = [
        o for o in offerings if o.status == "Active" and term_end(o.academic_year, o.term) < as_of
    ]
    rng.shuffle(finished)
    chosen = finished[: int(len(finished) * volumes.grade_offering_share)]
    admin_user = {a: u for a, u in admins}
    first_report = _next_id(cur, "grade_report", "report_id")
    grade_rows = []
    for off in sorted(chosen, key=lambda o: o.offering_id):
        n_reports = 1 + (rng.random() < 0.35) + (rng.random() < 0.1)
        submitted_times = sorted(
            _between(
                rng,
                max(term_end(off.academic_year, off.term), SITE_OPEN),
                as_of - timedelta(days=1),
            )
            for _ in range(n_reports)
        )
        for index, submitted in enumerate(submitted_times):
            submitter = rng.choice(
                [u for u in active_users if u[1] <= submitted] or [active_users[0]]
            )
            if submitter[1] > submitted:
                continue
            pct = grade_distribution(rng)
            class_size = rng.randint(15, 180) if rng.random() < 0.8 else None
            if index == 0:
                status, reviewer, reviewed = "Published", None, None
            else:
                roll = rng.random()
                status = "Pending" if roll < 0.4 else ("Published" if roll < 0.8 else "Rejected")
                reviewer = reviewed = None
                if status != "Pending":
                    reviewer = rng.choice([a for a in admin_ids if admin_user[a] != submitter[0]])
                    reviewed = min(submitted + timedelta(hours=rng.uniform(2, 96)), as_of)
            grade_rows.append(
                (first_report + len(grade_rows), class_size, *pct, off.offering_id, submitter[0],
                 reviewer, status, submitted, reviewed)
            )  # fmt: skip
    _copy(
        cur,
        "grade_report",
        [
            "report_id", "class_size", "pct_a_plus", "pct_a", "pct_a_minus", "pct_b_plus",
            "pct_b", "pct_b_minus", "pct_c_plus", "pct_c", "pct_c_minus", "pct_f",
            "offering_id", "submitter_id", "reviewer_id", "status", "submitted_at", "reviewed_at",
        ],
        grade_rows,
    )  # fmt: skip
    _sync_identity(cur, "grade_report", "report_id")
    result.counts["grade_report"] = len(grade_rows)
    return result
