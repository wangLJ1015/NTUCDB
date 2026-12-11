"""ETL 之後的檢查與統計（`docs/report/data_provenance.md` 的數字來源）。

只做資料建置的驗證：各表筆數、儲存量、時間順序、衍生欄位一致、回填的班次都有被引用。
這些都不是 `query_catalog.md` 中任何查詢的功能（`transactions.md` 4.1）。
"""

from __future__ import annotations

import psycopg

from etl.courses import FULL_SEMESTERS
from etl.matching import NAME_CONTAINS, NAME_EXACT, NAME_SHARES_BIGRAM, name_rank, parse_meta
from etl.synthetic import SITE_OPEN

TABLES = (
    "app_user",
    "admin",
    "department",
    "instructor",
    "course",
    "course_term",
    "course_offering",
    "offering_instructor",
    "remark",
    "remark_tag",
    "internal_review",
    "external_article",
    "external_review",
    "comment",
    "bookmark",
    "remark_like",
    "moderation_log",
    "comment_moderation_log",
    "grade_report",
)

# 每條檢查都應該回傳 0（違反的列數）。
CHECKS = {
    "like_count 與 remark_like 列數不一致的評價": """
        SELECT count(*) FROM remark AS r
        WHERE r.like_count <> (
            SELECT count(*) FROM remark_like AS l WHERE l.remark_id = r.remark_id
        )
    """,
    "按讚早於評價公開或使用者註冊": """
        SELECT count(*) FROM remark_like AS l
        JOIN remark AS r ON r.remark_id = l.remark_id
        JOIN app_user AS u ON u.user_id = l.user_id
        WHERE r.published_at IS NULL OR l.created_at < r.published_at OR l.created_at < u.created_at
    """,
    "收藏早於評價公開或使用者註冊": """
        SELECT count(*) FROM bookmark AS b
        JOIN remark AS r ON r.remark_id = b.remark_id
        JOIN app_user AS u ON u.user_id = b.user_id
        WHERE r.published_at IS NULL OR b.created_at < r.published_at OR b.created_at < u.created_at
    """,
    "留言早於評價公開或使用者註冊": """
        SELECT count(*) FROM comment AS c
        JOIN remark AS r ON r.remark_id = c.remark_id
        JOIN app_user AS u ON u.user_id = c.user_id
        WHERE r.published_at IS NULL OR c.created_at < r.published_at OR c.created_at < u.created_at
    """,
    "站內評價早於作者註冊": """
        SELECT count(*) FROM internal_review AS i
        JOIN remark AS r ON r.remark_id = i.remark_id
        JOIN app_user AS u ON u.user_id = i.author_id
        WHERE r.created_at < u.created_at
    """,
    "公開或修改早於建立": """
        SELECT count(*) FROM remark
        WHERE published_at < created_at OR updated_at < created_at
    """,
    "管理紀錄早於評價建立": """
        SELECT count(*) FROM moderation_log AS m
        JOIN remark AS r ON r.remark_id = m.remark_id
        WHERE m.action_at < r.created_at
    """,
    "Admin 核准自己的站內評價": """
        SELECT count(*) FROM moderation_log AS m
        JOIN admin AS a ON a.admin_id = m.admin_id
        JOIN internal_review AS i ON i.remark_id = m.remark_id
        WHERE m.action IN ('Approve', 'Reject') AND i.author_id = a.user_id
    """,
    "已公開的站內評價沒有核准紀錄": """
        SELECT count(*) FROM remark AS r
        JOIN internal_review AS i ON i.remark_id = r.remark_id
        WHERE r.published_at IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM moderation_log AS m
              WHERE m.remark_id = r.remark_id AND m.action = 'Approve'
          )
    """,
    # R-07：審核者對應的使用者就是投稿者，表示 Admin 自己投稿（直接公開）；核准與退回的審核者
    # 一定不是投稿者（R-13）。匯入的成績沒有 Admin 投稿，所以這項應為 0，不以 reviewed_at 判斷。
    "審核者是投稿者本人的成績（R-07：Admin 投稿；匯入的成績沒有）": """
        SELECT count(*) FROM grade_report AS g
        JOIN admin AS a ON a.admin_id = g.reviewer_id
        WHERE a.user_id = g.submitter_id
    """,
    # 學期結束時間與 synthetic.term_end 相同（台北時間 0 點；三種學期都在西元「學年度 + 1912」
    # 年結束），和 grades.check_semester 不匯入的條件一致（P4-r3 建議 1）。
    "成績投稿早於學期結束": """
        SELECT count(*) FROM grade_report AS g
        JOIN course_offering AS o ON o.offering_id = g.offering_id
        WHERE g.submitted_at < make_timestamptz(
            o.academic_year + 1912,
            CASE o.term WHEN 1 THEN 1 WHEN 2 THEN 6 ELSE 8 END,
            CASE o.term WHEN 1 THEN 15 WHEN 2 THEN 20 ELSE 25 END,
            0, 0, 0, 'Asia/Taipei')
    """,
    # P4-16（P4-r2 建議 3）：送出時班次沒有 Published 就直接公開（BR-38、G1a），所以有成績的
    # 班次至少有一份 Published（匯入的資料沒有下架，G4）。
    "有成績投稿卻沒有任何 Published 的班次": """
        SELECT count(DISTINCT g.offering_id) FROM grade_report AS g
        WHERE NOT EXISTS (
            SELECT 1 FROM grade_report AS p
            WHERE p.offering_id = g.offering_id AND p.status = 'Published'
        )
    """,
    # 3.0.7 P4-17：審核時間在網站開放之後且不早於送出時間；Pending 沒有審核者與審核時間。
    "成績的審核早於送出或網站開放，或審核者與審核時間不一致": """
        SELECT count(*) FROM grade_report
        WHERE reviewed_at < submitted_at
           OR (reviewer_id IS NULL) <> (reviewed_at IS NULL)
           OR (status = 'Pending' AND reviewer_id IS NOT NULL)
           OR (reviewer_id IS NOT NULL AND reviewed_at < %(site_open)s)
    """,
    # 開放後的投稿者是當時已註冊的合成使用者；system 是種子資料，註冊時間是 migration 的執行
    # 時間，它的投稿時間是表單時間（網站開放前匯入，BR-47），所以不列入。
    "成績投稿早於投稿者註冊（system 除外）": """
        SELECT count(*) FROM grade_report AS g
        JOIN app_user AS u ON u.user_id = g.submitter_id
        WHERE u.username <> 'system' AND g.submitted_at < u.created_at
    """,
    "沒有任何教師的班次": """
        SELECT count(*) FROM course_offering AS o
        WHERE NOT EXISTS (
            SELECT 1 FROM offering_instructor AS t WHERE t.offering_id = o.offering_id
        )
    """,
    # 完整匯入的學期（D-06、3.0.7 P4-19）以外的班次都是回填的歷史班次。
    "沒有被任何評價或成績引用的歷史班次": """
        SELECT count(*) FROM course_offering AS o
        WHERE (o.academic_year, o.term) NOT IN (
              SELECT * FROM unnest(%(years)s::smallint[], %(terms)s::smallint[])
          )
          AND NOT EXISTS (SELECT 1 FROM remark AS r WHERE r.offering_id = o.offering_id)
          AND NOT EXISTS (SELECT 1 FROM grade_report AS g WHERE g.offering_id = o.offering_id)
    """,
    # 站外評價的分數來自 AI，或 Admin 改過（BR-18、BR-29）；不會是使用者自填。
    "站外評價的分數來源是使用者自填": """
        SELECT count(*) FROM external_review AS e
        JOIN remark AS r ON r.remark_id = e.remark_id
        WHERE r.score_source = 'User'
    """,
    "站內評價的分數來源不是使用者自填": """
        SELECT count(*) FROM internal_review AS i
        JOIN remark AS r ON r.remark_id = i.remark_id
        WHERE r.score_source <> 'User'
    """,
    # COURSE.course_name 是最新學期 COURSE_TERM.course_name 的刻意冗餘（藍圖 3.0.11 P4-33）。
    "課程的課名與最新學期的課名不同": """
        SELECT count(*) FROM course AS c
        JOIN LATERAL (
            SELECT t.course_name FROM course_term AS t
            WHERE t.course_code = c.course_code
            ORDER BY t.academic_year DESC, t.term DESC
            LIMIT 1
        ) AS latest ON true
        WHERE c.course_name <> latest.course_name
    """,
}


# 站外評價的文章標題與對應班次的當期課名（藍圖 3.0.10 P4-31）
ARTICLE_COURSE_NAMES = """
    SELECT a.original_url, a.title, o.academic_year, o.term, o.serial_no, t.course_name
    FROM external_article AS a
    JOIN external_review AS e ON e.article_id = a.article_id
    JOIN remark AS r ON r.remark_id = e.remark_id
    JOIN course_offering AS o ON o.offering_id = r.offering_id
    JOIN course_term AS t
      ON t.course_code = o.course_code AND t.academic_year = o.academic_year AND t.term = o.term
    WHERE a.platform = 'PTT'
    ORDER BY a.original_url"""

RANK_NAMES = {
    NAME_EXACT: "exact",
    NAME_CONTAINS: "contains",
    NAME_SHARES_BIGRAM: "shares_bigram",
    0: "none",
}


def article_name_ranks(conn: psycopg.Connection) -> dict:
    """站外評價的課名相符層級（P4-31）：以 `matching.py` 的 `name_rank` 比較文章標題解析出的
    課名與對應班次的當期課名，並列出只有共同兩字詞的文章。只用標題，不讀文章內文。"""
    counts = dict.fromkeys(RANK_NAMES.values(), 0)
    bigram_only = []
    for url, title, year, term, serial, course_name in conn.execute(ARTICLE_COURSE_NAMES):
        title_name = parse_meta(title, "").course_name or ""
        rank = RANK_NAMES[name_rank(title_name, course_name)]
        counts[rank] += 1
        if rank in ("shares_bigram", "none"):
            bigram_only.append(
                {
                    "url": url,
                    "title": title,
                    "offering": f"{year}-{term}/{serial}",
                    "title_course_name": title_name,
                    "offering_course_name": course_name,
                }
            )
    return {"counts": counts, "shares_bigram_or_none": bigram_only}


def run_checks(
    conn: psycopg.Connection, *, full_semesters: tuple[str, ...] = FULL_SEMESTERS
) -> dict[str, int]:
    """執行 CHECKS，回傳各項違反的列數。不提交也不回滾，可以在進行中的交易內使用
    （`scripts/public_branch.py` 在提交前檢查，藍圖 3.0.40）。"""
    full = [tuple(int(x) for x in s.split("-")) for s in full_semesters]
    params = {
        "years": [y for y, _ in full],
        "terms": [t for _, t in full],
        "site_open": SITE_OPEN,
    }
    return {name: conn.execute(sql, params).fetchone()[0] for name, sql in CHECKS.items()}


def collect(conn: psycopg.Connection, *, full_semesters: tuple[str, ...] = FULL_SEMESTERS) -> dict:
    counts = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES}
    sizes = {
        t: conn.execute("SELECT pg_total_relation_size(%(t)s::regclass)", {"t": t}).fetchone()[0]
        for t in TABLES
    }
    checks = run_checks(conn, full_semesters=full_semesters)
    semesters = conn.execute(
        "SELECT academic_year, term, count(*) FROM course_offering "
        "GROUP BY academic_year, term ORDER BY academic_year, term"
    ).fetchall()
    split = {
        "synthetic_users": conn.execute(
            "SELECT count(*) FROM app_user WHERE username LIKE 'syn\\_%%'"
        ).fetchone()[0],
        "ai_remarks": conn.execute(
            "SELECT count(*) FROM remark WHERE score_source = 'AI'"
        ).fetchone()[0],
        "user_remarks": conn.execute(
            "SELECT count(*) FROM remark WHERE score_source = 'User'"
        ).fetchone()[0],
        "multi_course_articles": conn.execute(
            "SELECT count(*) FROM external_article WHERE is_multi_course"
        ).fetchone()[0],
        # 站內（合成）與站外（PTT＋AI）分開統計（P4-r1 問題 2）
        "internal_review_status": dict(
            conn.execute(
                "SELECT r.status, count(*) FROM remark AS r "
                "JOIN internal_review AS i ON i.remark_id = r.remark_id "
                "GROUP BY r.status ORDER BY r.status"
            )
        ),
        "external_review_status": dict(
            conn.execute(
                "SELECT r.status, count(*) FROM remark AS r "
                "JOIN external_review AS e ON e.remark_id = r.remark_id "
                "GROUP BY r.status ORDER BY r.status"
            )
        ),
        "comment_status": dict(
            conn.execute("SELECT status, count(*) FROM comment GROUP BY status ORDER BY status")
        ),
        "grade_status": dict(
            conn.execute(
                "SELECT status, count(*) FROM grade_report GROUP BY status ORDER BY status"
            )
        ),
        # 投稿者：system（網站開放前匯入，BR-47）或合成使用者（開放後，3.0.7 P4-17）
        "grade_status_by_submitter": {
            f"{kind}：{status}": n
            for kind, status, n in conn.execute(
                "SELECT CASE WHEN u.username = 'system' THEN 'system' "
                "WHEN u.username LIKE 'syn\\_%%' THEN '合成使用者' ELSE '其他' END, "
                "g.status, count(*) FROM grade_report AS g "
                "JOIN app_user AS u ON u.user_id = g.submitter_id "
                "GROUP BY 1, 2 ORDER BY 1, 2"
            )
        },
        # 直接公開（G1a，沒有審核者）與由 Admin 核准（G2）分開（P4-r2 建議 2）
        "grade_published_directly": conn.execute(
            "SELECT count(*) FROM grade_report WHERE status = 'Published' AND reviewer_id IS NULL"
        ).fetchone()[0],
        "grade_offerings": conn.execute(
            "SELECT count(DISTINCT offering_id) FROM grade_report"
        ).fetchone()[0],
    }
    name_ranks = article_name_ranks(conn)
    database_size = conn.execute("SELECT pg_database_size(current_database())").fetchone()[0]
    conn.rollback()
    return {
        "counts": counts,
        "table_bytes": sizes,
        "database_bytes": database_size,
        "offerings_by_semester": [f"{y}-{t}: {n}" for y, t, n in semesters],
        "split": split,
        "article_name_ranks": name_ranks,
        "checks": checks,
    }
