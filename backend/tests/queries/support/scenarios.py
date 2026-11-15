"""多個查詢測試共用的基本資料：使用者、系所、教師、課程與班次。

各測試在這份「校園」上再加自己的評價、留言、成績等資料。內容刻意包含各種主檔狀態：

使用者（user_id）
    1 system（Suspended）、2 alice（Admin 1）、3 bob（Admin 2）、4 carol、5 dave、
    6 erin（Suspended）、7 frank（Deleted）
系所
    CSIE 資訊工程學系、EE 電機工程學系（電機資訊學院）；MATH 數學系（理學院）；
    HIST 歷史學系（文學院，沒有課程）；OLDD 舊系所（理學院，Deleted）
教師（instructor_id）
    1 林老師（CSIE）、2 陳老師（CSIE）、3 王老師（EE）、4 王老師（MATH，同名）、
    5 張老師（沒有系所）、6 退休老師（MATH，Deleted，沒有班次）
課程
    CS1010 程式設計、CS2020 資料結構、CS4040 尚未開課的課（沒有班次）（CSIE）
    CS3030 資料庫管理（CSIE）；CS3001 資料庫系統概論 → CS3002 資料庫系統 → CS3030（已併入）
    EE1000 電路學（EE）、MA1000 微積分（MATH）、MA9000 已刪除的課（MATH，Deleted）
班次（offering_id）
    1 CS1010 114-1 流水號 10001 班次 01 林
    2 CS1010 114-1 流水號 10002 班次 02 陳
    3 CS1010 114-2 流水號 20001          林、陳（合授）
    4 CS2020 114-1 流水號 10003          陳
    5 CS3030 113-2 流水號 09001          林（當期課名「資料庫系統概論」，整併移入）
    6 CS3030 114-1 流水號 10004          林
    7 CS3030 114-2 流水號 20002          林（Cancelled）
    8 EE1000 114-1 流水號 10005          王（EE）
    9 MA1000 114-3 流水號 30001          王（MATH）、張
   10 MA1000 115-1 流水號 40001          王（MATH）
"""

from __future__ import annotations

from types import SimpleNamespace

from tests.queries.support.dataset import Dataset, ts

ENGINEERING = "電機資訊學院"
SCIENCE = "理學院"
ARTS = "文學院"


def campus(ds: Dataset | None = None) -> tuple[Dataset, SimpleNamespace]:
    ds = ds or Dataset()
    c = SimpleNamespace()

    c.system = ds.user("system", status="Suspended")
    c.alice = ds.user("alice", admin=True)
    c.bob = ds.user("bob", admin=True)
    c.carol = ds.user("carol")
    c.dave = ds.user("dave")
    c.erin = ds.user("erin", status="Suspended")
    c.frank = ds.user("frank", status="Deleted")
    c.admin_alice = ds.admin_id_of(c.alice)
    c.admin_bob = ds.admin_id_of(c.bob)

    ds.dept("CSIE", "資訊工程學系", ENGINEERING)
    ds.dept("EE", "電機工程學系", ENGINEERING)
    ds.dept("MATH", "數學系", SCIENCE)
    ds.dept("HIST", "歷史學系", ARTS)
    ds.dept("OLDD", "舊系所", SCIENCE, status="Deleted")

    c.lin = ds.instructor("林老師", "CSIE")
    c.chen = ds.instructor("陳老師", "CSIE")
    c.wang_ee = ds.instructor("王老師", "EE")
    c.wang_math = ds.instructor("王老師", "MATH")
    c.chang = ds.instructor("張老師", None)
    c.retired = ds.instructor("退休老師", "MATH", status="Deleted")

    ds.course("CS1010", "程式設計", "CSIE")
    ds.course("CS2020", "資料結構", "CSIE")
    ds.course("CS3030", "資料庫管理", "CSIE", credits=4)
    ds.course("CS3002", "資料庫系統", "CSIE", merged_into="CS3030")
    ds.course("CS3001", "資料庫系統概論", "CSIE", merged_into="CS3002")
    ds.course("CS4040", "尚未開課的課", "CSIE")
    ds.course("EE1000", "電路學", "EE")
    ds.course("MA1000", "微積分", "MATH", credits=4)
    ds.course("MA9000", "已刪除的課", "MATH", status="Deleted")

    c.o1 = ds.offering("CS1010", 114, 1, "10001", [c.lin], class_code="01", schedule="一 2,3,4")
    c.o2 = ds.offering("CS1010", 114, 1, "10002", [c.chen], class_code="02", location="資 102")
    c.o3 = ds.offering("CS1010", 114, 2, "20001", [c.chen, c.lin])
    c.o4 = ds.offering("CS2020", 114, 1, "10003", [c.chen])
    c.o5 = ds.offering("CS3030", 113, 2, "09001", [c.lin], name="資料庫系統概論")
    c.o6 = ds.offering("CS3030", 114, 1, "10004", [c.lin])
    c.o7 = ds.offering("CS3030", 114, 2, "20002", [c.lin], status="Cancelled")
    c.o8 = ds.offering("EE1000", 114, 1, "10005", [c.wang_ee])
    c.o9 = ds.offering("MA1000", 114, 3, "30001", [c.wang_math, c.chang])
    c.o10 = ds.offering("MA1000", 115, 1, "40001", [c.wang_math])
    return ds, c


def reviews() -> tuple[Dataset, SimpleNamespace]:
    """在校園上加入評價、互動、管理紀錄與成績。內容見各行的註解。

    已公開評價的分數（品質, 涼度, 甜度, 扎實度）：
        CS1010：r1 (5,4,3,4)、r2 (4,2,3,3)、r3 (3,3,5,1)、r4 (2,5,4,1)
                → 各項平均 3.50、3.50、3.75、2.25，平均分數 3.25；站內 3、站外 1
        CS3030：r9 (4,4,4,4)、r10 (5,5,5,5)、r11 (3,2,2,3)
                → 各項平均 4.00、3.67、3.67、4.00，平均分數 3.83；站內 2、站外 1
        EE1000：r12 (4,3,2,5)；MA1000、CS2020 沒有已公開評價
    """
    ds, c = campus()

    # ---- 站外文章 ----
    c.a1 = ds.article(
        "[評價] 114-2 程式設計 林陳合授",
        posted_at=ts("2026-02-28 20:00"),
        crawled_at=ts("2026-03-01 08:00"),
    )
    c.a2 = ds.article(
        "資料庫管理修課心得",
        platform="Dcard",
        posted_at=None,
        crawled_at=ts("2026-02-20 08:00"),
        status="Broken",
    )
    c.a3 = ds.article(
        "[評價] 大一必修總整理",
        posted_at=ts("2026-02-24 21:00"),
        crawled_at=ts("2026-02-25 08:00"),
        multi=True,
    )

    # ---- 評價 ----
    c.r1 = ds.internal(
        c.o1,
        c.carol,
        (5, 4, 3, 4),
        created_at=ts("2026-02-01 10:00"),
        published_at=ts("2026-02-02 09:00"),
        tags=("作業多", "推薦"),
        content="老師教得很清楚。" + "作業每週都有。" * 20,
    )
    c.r2 = ds.internal(
        c.o1,
        c.dave,
        (4, 2, 3, 3),
        anonymous=True,
        created_at=ts("2026-02-03 10:00"),
        published_at=ts("2026-02-04 09:00"),
        tags=("作業多",),
    )
    c.r3 = ds.external(
        c.o3,
        c.a1,
        (3, 3, 5, 1),
        created_at=ts("2026-03-01 12:00"),
        published_at=ts("2026-03-01 12:00"),
        tags=("甜", "推薦"),
    )
    # r4：作者帳號已刪除
    c.r4 = ds.internal(
        c.o2,
        c.frank,
        (2, 5, 4, 1),
        created_at=ts("2026-02-09 10:00"),
        published_at=ts("2026-02-10 09:00"),
    )
    # r5：待審，從未公開
    c.r5 = ds.internal(
        c.o1, c.carol, (1, 1, 1, 1), status="Pending", created_at=ts("2026-03-05 10:00")
    )
    # r6：公開後被隱藏
    c.r6 = ds.internal(
        c.o2,
        c.dave,
        (1, 1, 1, 1),
        status="Hidden",
        created_at=ts("2026-02-05 08:00"),
        published_at=ts("2026-02-05 09:00"),
        tags=("雷",),
    )
    # r7：作者撤回
    c.r7 = ds.internal(
        c.o3,
        c.carol,
        (1, 1, 1, 1),
        status="Deleted",
        created_at=ts("2026-03-06 10:00"),
        updated_at=ts("2026-03-07 10:00"),
    )
    # r8：Admin 發表、被另一位 Admin 退回
    c.r8 = ds.internal(
        c.o1, c.alice, (2, 2, 2, 2), status="Rejected", created_at=ts("2026-02-28 10:00")
    )
    # r9：站外，文章連結已失效
    c.r9 = ds.external(
        c.o6,
        c.a2,
        (4, 4, 4, 4),
        created_at=ts("2026-02-20 09:00"),
        published_at=ts("2026-02-20 09:00"),
        tags=("扎實",),
    )
    # r10：匿名；班次是整併移入的
    c.r10 = ds.internal(
        c.o5,
        c.carol,
        (5, 5, 5, 5),
        anonymous=True,
        created_at=ts("2026-01-14 10:00"),
        published_at=ts("2026-01-15 09:00"),
        tags=("扎實", "推薦"),
    )
    # r11：已停開的班次上的評價照常計入
    c.r11 = ds.internal(
        c.o7,
        c.dave,
        (3, 2, 2, 3),
        created_at=ts("2026-03-09 10:00"),
        published_at=ts("2026-03-10 09:00"),
    )
    # r12、r13：同一篇多課文章的兩份站外評價，r13 已隱藏
    c.r12 = ds.external(
        c.o8,
        c.a3,
        (4, 3, 2, 5),
        source="Admin",
        created_at=ts("2026-02-25 09:00"),
        published_at=ts("2026-02-25 09:00"),
    )
    c.r13 = ds.external(
        c.o9,
        c.a3,
        (2, 2, 2, 2),
        source="Admin",
        status="Hidden",
        created_at=ts("2026-02-25 09:30"),
        published_at=ts("2026-02-25 09:30"),
    )

    # ---- 按讚（同步 like_count）：r1 三個、r2 一個、r3 兩個、r6 一個、r10 一個 ----
    for user, remark in (
        (c.dave, c.r1),
        (c.erin, c.r1),
        (c.alice, c.r1),
        (c.carol, c.r2),
        (c.carol, c.r3),
        (c.dave, c.r3),
        (c.carol, c.r6),
        (c.dave, c.r10),
    ):
        ds.like(user, remark, ts("2026-03-11 10:00"))

    # ---- 留言 ----
    c.c1 = ds.comment(c.r1, c.dave, "同意", created_at=ts("2026-02-05 10:00"))
    c.c2 = ds.comment(c.r1, c.frank, "我也修過", created_at=ts("2026-02-05 11:00"))
    c.c3 = ds.comment(
        c.r1, c.carol, "被隱藏的留言", status="Hidden", created_at=ts("2026-02-06 10:00")
    )
    c.c4 = ds.comment(
        c.r1, c.dave, "自己刪掉的留言", status="Deleted", created_at=ts("2026-02-07 10:00")
    )
    c.c5 = ds.comment(
        c.r3,
        c.carol,
        "感謝整理",
        created_at=ts("2026-03-02 10:00"),
        updated_at=ts("2026-03-02 10:30"),
    )
    c.c6 = ds.comment(c.r6, c.carol, "隱藏評價上的留言", created_at=ts("2026-02-05 12:00"))

    # ---- 收藏 ----
    ds.bookmark(c.carol, c.r10, ts("2026-01-20 10:00"))
    ds.bookmark(c.carol, c.r6, ts("2026-02-06 10:00"))  # 收藏後評價被隱藏
    ds.bookmark(c.carol, c.r2, ts("2026-03-02 10:00"))
    ds.bookmark(c.carol, c.r3, ts("2026-03-02 10:00"))  # 與上一筆同一時間
    ds.bookmark(c.dave, c.r1, ts("2026-03-03 10:00"))

    # ---- 評價的管理紀錄（log_id 1～11）----
    c.log1 = ds.log(c.r10, c.admin_alice, "Approve", ts("2026-01-15 09:00"))
    c.log2 = ds.log(c.r1, c.admin_bob, "Approve", ts("2026-02-02 09:00"))
    c.log3 = ds.log(c.r2, c.admin_alice, "Approve", ts("2026-02-04 09:00"))
    c.log4 = ds.log(c.r6, c.admin_alice, "Approve", ts("2026-02-05 09:00"))
    c.log5 = ds.log(c.r6, c.admin_bob, "Hide", ts("2026-02-08 09:00"), "不當內容")
    c.log6 = ds.log(c.r4, c.admin_alice, "Approve", ts("2026-02-10 09:00"))
    c.log7 = ds.log(c.r12, c.admin_alice, "Create", ts("2026-02-25 09:00"))
    c.log8 = ds.log(c.r13, c.admin_alice, "Create", ts("2026-02-25 09:30"))
    c.log9 = ds.log(c.r13, c.admin_bob, "Hide", ts("2026-02-26 09:00"), "對應錯班次")
    c.log10 = ds.log(c.r8, c.admin_bob, "Reject", ts("2026-03-01 09:00"), "內容空泛")
    c.log11 = ds.log(c.r11, c.admin_alice, "Approve", ts("2026-03-10 09:00"))

    # ---- 留言的管理紀錄（log_id 也從 1 開始）----
    c.clog1 = ds.comment_log(c.c3, c.admin_alice, "Hide", ts("2026-02-06 12:00"), "人身攻擊")

    # ---- 成績 ----
    # g1：匯入的第一份，直接公開，沒有審核者
    c.g1 = ds.grade(
        c.o1,
        c.system,
        {
            "a_plus": 10,
            "a": 20,
            "a_minus": 20,
            "b_plus": 20,
            "b": 10,
            "b_minus": 10,
            "c_plus": 5,
            "c": 5,
        },
        class_size=60,
        submitted_at=ts("2026-01-10 10:00"),
    )
    # g2：審核通過
    c.g2 = ds.grade(
        c.o1,
        c.carol,
        {
            "a_plus": 15,
            "a": 25,
            "a_minus": 20,
            "b_plus": 15,
            "b": 10,
            "b_minus": 5,
            "c_plus": 5,
            "c": 3,
            "c_minus": 1,
            "f": 1,
        },
        reviewer=c.admin_bob,
        submitted_at=ts("2026-02-15 10:00"),
        reviewed_at=ts("2026-02-16 10:00"),
    )
    # g3：待審
    c.g3 = ds.grade(
        c.o1,
        c.dave,
        {"a_plus": 30, "a": 30, "a_minus": 40},
        status="Pending",
        submitted_at=ts("2026-03-01 10:00"),
    )
    # g4：退回
    c.g4 = ds.grade(
        c.o1,
        c.carol,
        {"a": 100},
        status="Rejected",
        reviewer=c.admin_alice,
        submitted_at=ts("2026-02-20 10:00"),
        reviewed_at=ts("2026-02-21 10:00"),
    )
    # g5：Admin 投稿直接公開，審核者是自己
    c.g5 = ds.grade(
        c.o6,
        c.alice,
        {"a_plus": 50, "a": 50},
        class_size=30,
        reviewer=c.admin_alice,
        submitted_at=ts("2026-02-18 10:00"),
        reviewed_at=ts("2026-02-18 10:00"),
    )
    # g6：第一份，直接公開
    c.g6 = ds.grade(c.o3, c.dave, {"a": 100}, submitted_at=ts("2026-03-03 10:00"))
    # g7：待審，該班次已有一份公開的
    c.g7 = ds.grade(
        c.o6,
        c.dave,
        {"a_plus": 40, "a": 40, "b": 20},
        status="Pending",
        submitted_at=ts("2026-03-04 10:00"),
    )
    # g8：與 g2 同一時間送出、report_id 較大，是 o1 最新的一份
    c.g8 = ds.grade(
        c.o1,
        c.dave,
        {"a_plus": 20, "a": 20, "a_minus": 20, "b_plus": 40},
        class_size=58,
        reviewer=c.admin_alice,
        submitted_at=ts("2026-02-15 10:00"),
        reviewed_at=ts("2026-02-17 10:00"),
    )
    return ds, c
