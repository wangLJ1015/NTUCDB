"""每個查詢的預期結果，以 Python 在記憶體中的測試資料上獨立算出（藍圖第 4 節）。

這裡不是參考答案：沒有任何 SQL 或 MongoDB 查詢，只是把 query_catalog.md 的要求逐條
寫成對 Python 物件的計算。用途有兩個：

* 合約測試拿它和組員查詢的結果逐列比對；
* `fake.py` 的 fake repository 用它回答查詢，讓 API 在查詢檔留空時仍可開發與測試。

每個函式的參數是（World, 查詢參數的 dict），回傳每列一個 dict，鍵的順序就是查詢檔
`returns` 的順序。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta
from fractions import Fraction
from itertools import combinations
from typing import Any

from tests.queries.support.dataset import GRADES, TAIPEI
from tests.queries.support.world import Row, World, mean, order_by, page, rnd

Params = dict[str, Any]


def _user_row(w: World, user: Row, *, with_hash: bool) -> Row:
    row = {"user_id": user["user_id"], "username": user["username"], "email": user["email"]}
    if with_hash:
        row["password_hash"] = user["password_hash"]
    row["account_status"] = user["account_status"]
    if not with_hash:
        row["created_at"] = user["created_at"]
    row["admin_id"] = w.admin_of_user.get(user["user_id"])
    return row


def a01(w: World, p: Params) -> list[Row]:
    login = p["login"]
    return [
        _user_row(w, user, with_hash=True)
        for user in w.users.values()
        if user["username"] == login or user["email"].lower() == login.lower()
    ]


def a02(w: World, p: Params) -> list[Row]:
    user = w.users.get(p["user_id"])
    return [_user_row(w, user, with_hash=False)] if user else []


def m01(w: World, p: Params) -> list[Row]:
    rows = [
        {
            "dept_code": d["dept_code"],
            "dept_name": d["dept_name"],
            "college_name": d["college_name"],
            "status": d["status"],
            "course_count": sum(
                1
                for c in w.courses.values()
                if c["dept_code"] == d["dept_code"] and w.is_final_active(c["course_code"])
            ),
        }
        for d in w.depts.values()
        if d["status"] == "Active" or p["include_deleted"]
    ]
    return order_by(rows, (lambda r: r["college_name"], "asc"), (lambda r: r["dept_code"], "asc"))


def m02(w: World, p: Params) -> list[Row]:
    q = p["q"].strip()
    rows = []
    for i in w.instructors.values():
        if q.lower() not in i["instructor_name"].lower():
            continue
        if p["dept_code"] is not None and i["dept_code"] != p["dept_code"]:
            continue
        if i["status"] != "Active" and not p["include_deleted"]:
            continue
        dept = w.depts.get(i["dept_code"])
        rows.append(
            {
                "instructor_id": i["instructor_id"],
                "instructor_name": i["instructor_name"],
                "dept_code": i["dept_code"],
                "dept_name": dept["dept_name"] if dept else None,
                "status": i["status"],
                "offering_count": sum(
                    1 for ids in w.teachers.values() if i["instructor_id"] in ids
                ),
            }
        )
    rows = order_by(
        rows,
        (lambda r: r["instructor_name"].strip().lower() != q.lower(), "asc"),
        (lambda r: r["offering_count"], "desc"),
        (lambda r: r["instructor_id"], "asc"),
    )
    return page(rows, p["limit"])


def m03(w: World, p: Params) -> list[Row]:
    rows = []
    for o in w.offerings.values():
        course = w.courses[o["course_code"]]
        if (o["academic_year"], o["term"]) != (p["academic_year"], p["term"]):
            continue
        if o["status"] != "Active" or course["status"] != "Active":
            continue
        if p["course_code"] is not None and o["course_code"] != p["course_code"]:
            continue
        if (
            p["instructor_id"] is not None
            and p["instructor_id"] not in w.teachers[o["offering_id"]]
        ):
            continue
        if p["q"] is not None and not (
            p["q"] in course["course_name"] or p["q"] in o["offering_course_name"]
        ):
            continue
        ids, names = w.teacher_arrays(o["offering_id"])
        rows.append(
            {
                "offering_id": o["offering_id"],
                "course_code": o["course_code"],
                "course_name": course["course_name"],
                "offering_course_name": o["offering_course_name"],
                "academic_year": o["academic_year"],
                "term": o["term"],
                "serial_no": o["serial_no"],
                "class_code": o["class_code"],
                "instructor_ids": ids,
                "instructor_names": names,
            }
        )
    rows = order_by(
        rows,
        (lambda r: r["course_code"], "asc"),
        (lambda r: r["class_code"], "asc_nulls_first"),
        (lambda r: r["serial_no"], "asc"),
    )
    return page(rows, p["limit"])


# ---- 前臺 ------------------------------------------------------------------

_U01_SORT = {
    "avg_score": "avg_score",
    "quality": "avg_quality",
    "coolness": "avg_coolness",
    "sweetness": "avg_sweetness",
    "substance": "avg_substance",
}


def _course_summary(w: World, code: str) -> Row:
    """U01、U02、S01 共用：分數、筆數與最近開課學期。"""
    remarks = w.course_remarks(code)
    year, term = w.last_offered(code)
    return {
        **w.stats(remarks),
        "last_offered_year": year,
        "last_offered_term": term,
        "_remarks": remarks,
    }


def u01(w: World, p: Params) -> list[Row]:
    q = p["q"]
    rows = []
    for course in w.courses.values():
        code = course["course_code"]
        if not w.is_final_active(code):
            continue
        offerings = w.course_offerings(code)
        active = [o for o in offerings if o["status"] == "Active"]
        matched_old_name = None
        if q is not None:
            direct = q in code or q in course["course_identifier"] or q in course["course_name"]
            other_names = [o["offering_course_name"] for o in offerings] + [
                w.courses[old]["course_name"] for old in w.merged_from(code)
            ]
            hits = [name for name in other_names if q in name]
            if not direct and not hits:
                continue
            if not direct:
                matched_old_name = min(hits)
        if p["dept_code"] is not None and course["dept_code"] != p["dept_code"]:
            continue
        if p["instructor_id"] is not None and not any(
            p["instructor_id"] in w.teachers[o["offering_id"]] for o in active
        ):
            continue
        if p["academic_year"] is not None and not any(
            o["academic_year"] == p["academic_year"]
            and (p["term"] is None or o["term"] == p["term"])
            for o in active
        ):
            continue
        summary = _course_summary(w, code)
        remarks = summary.pop("_remarks")
        if p["tags"] is not None:
            used = {tag for r in remarks for tag in w.tags[r["remark_id"]]}
            if not set(p["tags"]) <= used:
                continue
        thresholds = {
            "avg_quality": p["min_quality"],
            "avg_coolness": p["min_coolness"],
            "avg_sweetness": p["min_sweetness"],
            "avg_substance": p["min_substance"],
            "avg_score": p["min_avg"],
        }
        if any(
            limit is not None and (summary[key] is None or summary[key] < limit)
            for key, limit in thresholds.items()
        ):
            continue
        rows.append(
            {
                "course_code": code,
                "course_identifier": course["course_identifier"],
                "course_name": course["course_name"],
                "credits": course["credits"],
                "dept_code": course["dept_code"],
                "dept_name": w.depts[course["dept_code"]]["dept_name"],
                "avg_quality": summary["avg_quality"],
                "avg_coolness": summary["avg_coolness"],
                "avg_sweetness": summary["avg_sweetness"],
                "avg_substance": summary["avg_substance"],
                "avg_score": summary["avg_score"],
                "internal_count": summary["internal_count"],
                "external_count": summary["external_count"],
                "top_tags": w.top_tags(remarks, 5),
                "matched_old_name": matched_old_name,
                "last_offered_year": summary["last_offered_year"],
                "last_offered_term": summary["last_offered_term"],
            }
        )

    def remark_count(row: Row) -> int:
        return row["internal_count"] + row["external_count"]

    direction = "desc_nulls_last" if p["order_desc"] else "asc_nulls_last"
    if p["sort"] == "remark_count":
        primary: Callable[[Row], Any] = remark_count
    elif p["sort"] == "course_code":
        primary = lambda r: r["course_code"]  # noqa: E731
    else:
        primary = lambda r: r[_U01_SORT[p["sort"]]]  # noqa: E731
    rows = order_by(
        rows, (primary, direction), (remark_count, "desc"), (lambda r: r["course_code"], "asc")
    )
    return page(rows, p["limit"], p["offset"])


def u02(w: World, p: Params) -> list[Row]:
    course = w.courses.get(p["course_code"])
    if course is None:
        return []
    code = course["course_code"]
    dept = w.depts[course["dept_code"]]
    merged = w.merged_from(code)
    summary = _course_summary(w, code)
    return [
        {
            "course_code": code,
            "course_identifier": course["course_identifier"],
            "course_name": course["course_name"],
            "credits": course["credits"],
            "status": course["status"],
            "dept_code": dept["dept_code"],
            "dept_name": dept["dept_name"],
            "college_name": dept["college_name"],
            "final_course_code": w.final_code(code),
            "merged_from_codes": merged,
            "merged_from_names": [w.courses[c]["course_name"] for c in merged],
            "avg_quality": summary["avg_quality"],
            "avg_coolness": summary["avg_coolness"],
            "avg_sweetness": summary["avg_sweetness"],
            "avg_substance": summary["avg_substance"],
            "avg_score": summary["avg_score"],
            "internal_count": summary["internal_count"],
            "external_count": summary["external_count"],
            "ai_summary": course["ai_summary"],
            "ai_summary_updated_at": course["ai_summary_updated_at"],
            "last_offered_year": summary["last_offered_year"],
            "last_offered_term": summary["last_offered_term"],
        }
    ]


def u03(w: World, p: Params) -> list[Row]:
    rows = []
    for o in w.course_offerings(p["course_code"]):
        ids, names = w.teacher_arrays(o["offering_id"])
        remarks = w.offering_remarks(o["offering_id"])
        rows.append(
            {
                "offering_id": o["offering_id"],
                "academic_year": o["academic_year"],
                "term": o["term"],
                "serial_no": o["serial_no"],
                "class_code": o["class_code"],
                "offering_course_name": o["offering_course_name"],
                "status": o["status"],
                "schedule_text": o["schedule_text"],
                "location_text": o["location_text"],
                "instructor_ids": ids,
                "instructor_names": names,
                "remark_count": len(remarks),
                "avg_score": rnd(mean(w.avg_score(r) for r in remarks)),
                "has_grade_report": bool(w.published_grades(o["offering_id"])),
            }
        )
    return order_by(
        rows,
        (lambda r: r["academic_year"], "desc"),
        (lambda r: r["term"], "desc"),
        (lambda r: r["class_code"], "asc_nulls_first"),
        (lambda r: r["serial_no"], "asc"),
    )


def u04(w: World, p: Params) -> list[Row]:
    selected = []
    for r in w.course_remarks(p["course_code"]):
        remark_id = r["remark_id"]
        if p["kind"] is not None and w.kind(remark_id) != p["kind"]:
            continue
        if p["offering_id"] is not None and r["offering_id"] != p["offering_id"]:
            continue
        if (
            p["instructor_id"] is not None
            and p["instructor_id"] not in w.teachers[r["offering_id"]]
        ):
            continue
        if p["tag"] is not None and p["tag"] not in w.tags[remark_id]:
            continue
        selected.append(r)
    newest = (lambda r: r["published_at"], "desc")
    last = (lambda r: r["remark_id"], "desc")
    if p["sort"] == "likes":
        selected = order_by(selected, (lambda r: r["like_count"], "desc"), newest, last)
    elif p["sort"] == "avg_score":
        selected = order_by(selected, (w.avg_score, "desc"), newest, last)
    else:
        selected = order_by(selected, newest, last)
    return [w.remark_row(r, p["viewer_id"]) for r in page(selected, p["limit"], p["offset"])]


def u05(w: World, p: Params) -> list[Row]:
    remark = w.remarks.get(p["remark_id"])
    if remark is None:
        return []
    viewer = p["viewer_id"]
    if remark["status"] != "Published" and not (
        p["viewer_is_admin"] or w.is_author(remark["remark_id"], viewer)
    ):
        return []
    shown = ("Visible", "Hidden") if p["viewer_is_admin"] else ("Visible",)
    comments = order_by(
        [
            c
            for c in w.comments.values()
            if c["remark_id"] == remark["remark_id"] and c["status"] in shown
        ],
        (lambda c: c["created_at"], "asc"),
        (lambda c: c["comment_id"], "asc"),
    )
    row = w.remark_row(remark, viewer)
    row["status"] = remark["status"]
    row["comments"] = [
        {
            "comment_id": c["comment_id"],
            "user_display": w.user_display(c["user_id"]),
            "content": c["content"],
            "status": c["status"],
            "created_at": c["created_at"],
            "updated_at": c["updated_at"],
            "is_mine": viewer is not None and c["user_id"] == viewer,
        }
        for c in comments
    ]
    return [row]


def _offering_columns(w: World, offering: Row) -> Row:
    ids, names = w.teacher_arrays(offering["offering_id"])
    return {
        "offering_id": offering["offering_id"],
        "academic_year": offering["academic_year"],
        "term": offering["term"],
        "serial_no": offering["serial_no"],
        "class_code": offering["class_code"],
        "offering_course_name": offering["offering_course_name"],
        "instructor_ids": ids,
        "instructor_names": names,
    }


def u06(w: World, p: Params) -> list[Row]:
    rows = []
    for o in w.course_offerings(p["course_code"]):
        if p["offering_id"] is not None and o["offering_id"] != p["offering_id"]:
            continue
        latest = w.latest_grade(o["offering_id"])
        for g in w.published_grades(o["offering_id"]):
            rows.append(
                {
                    **_offering_columns(w, o),
                    "report_id": g["report_id"],
                    "class_size": g["class_size"],
                    **w.pct_columns(g),
                    "submitted_at": g["submitted_at"],
                    "is_latest": g["report_id"] == latest["report_id"],
                }
            )
    return order_by(
        rows,
        (lambda r: r["academic_year"], "desc"),
        (lambda r: r["term"], "desc"),
        (lambda r: r["offering_id"], "asc"),
        (lambda r: r["is_latest"], "desc"),
        (lambda r: r["submitted_at"], "desc"),
        (lambda r: r["report_id"], "desc"),
    )


def u07(w: World, p: Params) -> list[Row]:
    user_id = p["user_id"]

    def item(kind: str, item_id: int, offering_id: int, **extra: Any) -> Row:
        offering = w.offerings[offering_id]
        course = w.courses[offering["course_code"]]
        return {
            "item_type": kind,
            "item_id": item_id,
            "remark_id": extra["remark_id"],
            "course_code": course["course_code"],
            "course_name": course["course_name"],
            "academic_year": offering["academic_year"],
            "term": offering["term"],
            "serial_no": offering["serial_no"],
            "status": extra["status"],
            "is_anonymous": extra["is_anonymous"],
            "excerpt": extra["excerpt"],
            "created_at": extra["created_at"],
            "updated_at": extra["updated_at"],
        }

    rows = []
    for review in w.internal.values():
        if review["author_id"] != user_id:
            continue
        remark = w.remarks[review["remark_id"]]
        rows.append(
            item(
                "remark",
                remark["remark_id"],
                remark["offering_id"],
                remark_id=remark["remark_id"],
                status=remark["status"],
                is_anonymous=review["is_anonymous"],
                excerpt=review["content"][:100],
                created_at=remark["created_at"],
                updated_at=remark["updated_at"],
            )
        )
    for c in w.comments.values():
        if c["user_id"] != user_id:
            continue
        rows.append(
            item(
                "comment",
                c["comment_id"],
                w.remarks[c["remark_id"]]["offering_id"],
                remark_id=c["remark_id"],
                status=c["status"],
                is_anonymous=None,
                excerpt=c["content"][:100],
                created_at=c["created_at"],
                updated_at=c["updated_at"],
            )
        )
    for g in w.grades.values():
        if g["submitter_id"] != user_id:
            continue
        rows.append(
            item(
                "grade",
                g["report_id"],
                g["offering_id"],
                remark_id=None,
                status=g["status"],
                is_anonymous=None,
                excerpt=None,
                created_at=g["submitted_at"],
                updated_at=g["reviewed_at"],
            )
        )
    if p["item_type"] is not None:
        rows = [r for r in rows if r["item_type"] == p["item_type"]]
    rows = order_by(
        rows,
        (lambda r: r["created_at"], "desc"),
        (lambda r: r["item_type"], "desc"),
        (lambda r: r["item_id"], "desc"),
    )
    return page(rows, p["limit"], p["offset"])


def u08(w: World, p: Params) -> list[Row]:
    user_id = p["user_id"]
    marks = order_by(
        [b for (uid, _), b in w.bookmarks.items() if uid == user_id],
        (lambda b: b["created_at"], "desc"),
        (lambda b: b["remark_id"], "desc"),
    )
    rows = []
    for b in page(marks, p["limit"], p["offset"]):
        remark = w.remarks[b["remark_id"]]
        available = remark["status"] == "Published"
        columns = w.remark_row(remark, user_id)
        if not available:
            for key, value in columns.items():
                if key == "remark_id":
                    continue
                if isinstance(value, bool):
                    columns[key] = False
                elif isinstance(value, list):
                    columns[key] = []
                else:
                    columns[key] = None
        rows.append({"bookmarked_at": b["created_at"], "is_available": available, **columns})
    return rows


# ---- 後臺 ------------------------------------------------------------------


def b01(w: World, p: Params) -> list[Row]:
    viewer = p["viewer_user_id"]
    selected = []
    for r in w.remarks.values():
        if r["status"] != p["status"]:
            continue
        if p["kind"] is not None and w.kind(r["remark_id"]) != p["kind"]:
            continue
        if p["course_code"] is not None and w.offering_of(r)["course_code"] != p["course_code"]:
            continue
        selected.append(r)
    direction = "asc" if p["status"] == "Pending" else "desc"
    selected = order_by(
        selected, (lambda r: r["updated_at"], direction), (lambda r: r["remark_id"], "asc")
    )
    rows = []
    for r in page(selected, p["limit"], p["offset"]):
        logs = [log for log in w.logs if log["remark_id"] == r["remark_id"]]
        last = max(logs, key=lambda log: (log["action_at"], log["log_id"])) if logs else None
        rows.append(
            {
                **w.remark_row(r, viewer),
                "status": r["status"],
                "created_at": r["created_at"],
                "is_own": w.is_author(r["remark_id"], viewer),
                "last_log_action": last["action"] if last else None,
                "last_log_at": last["action_at"] if last else None,
                "last_log_reason": last["reason"] if last else None,
            }
        )
    return rows


def b02(w: World, p: Params) -> list[Row]:
    rows = []
    for a in w.articles.values():
        reviews = [
            w.remarks[rid]
            for rid, link in w.external.items()
            if link["article_id"] == a["article_id"] and w.remarks[rid]["status"] != "Deleted"
        ]
        is_pending = a["status"] in ("Active", "Broken") and not reviews
        if p["pending_only"] and not is_pending:
            continue
        if p["status"] is not None and a["status"] != p["status"]:
            continue
        if p["platform"] is not None and a["platform"] != p["platform"]:
            continue
        if p["is_multi_course"] is not None and a["is_multi_course"] != p["is_multi_course"]:
            continue
        if p["q"] is not None and p["q"] not in a["title"]:
            continue
        offerings = sorted(
            {r["offering_id"] for r in reviews},
        )
        rows.append(
            {
                "article_id": a["article_id"],
                "platform": a["platform"],
                "original_url": a["original_url"],
                "title": a["title"],
                "posted_at": a["posted_at"],
                "crawled_at": a["crawled_at"],
                "is_multi_course": a["is_multi_course"],
                "status": a["status"],
                "review_count": len(reviews),
                "reviewed_offerings": [
                    {
                        "offering_id": oid,
                        "course_code": w.offerings[oid]["course_code"],
                        "academic_year": w.offerings[oid]["academic_year"],
                        "term": w.offerings[oid]["term"],
                    }
                    for oid in offerings
                ],
                "is_pending": is_pending,
            }
        )
    direction = "asc" if p["pending_only"] else "desc"
    rows = order_by(
        rows, (lambda r: r["crawled_at"], direction), (lambda r: r["article_id"], "asc")
    )
    return page(rows, p["limit"], p["offset"])


def b03(w: World, p: Params) -> list[Row]:
    rows = []
    for g in w.grades.values():
        offering = w.offerings[g["offering_id"]]
        course = w.courses[offering["course_code"]]
        if g["status"] != p["status"]:
            continue
        if p["course_code"] is not None and course["course_code"] != p["course_code"]:
            continue
        current = w.latest_grade(g["offering_id"], exclude=g["report_id"])
        submitter = w.users[g["submitter_id"]]
        max_abs_diff = None
        if current is not None:
            max_abs_diff = max(
                abs((g[f"pct_{name}"] or 0) - (current[f"pct_{name}"] or 0)) for name in GRADES
            )
        offering_columns = _offering_columns(w, offering)
        rows.append(
            {
                "report_id": g["report_id"],
                "status": g["status"],
                "offering_id": offering["offering_id"],
                "course_code": course["course_code"],
                "course_name": course["course_name"],
                "academic_year": offering["academic_year"],
                "term": offering["term"],
                "serial_no": offering["serial_no"],
                "class_code": offering["class_code"],
                "offering_course_name": offering["offering_course_name"],
                "instructor_ids": offering_columns["instructor_ids"],
                "instructor_names": offering_columns["instructor_names"],
                "class_size": g["class_size"],
                **w.pct_columns(g),
                "submitter_username": submitter["username"],
                "is_system_submitter": submitter["username"] == "system",
                "submitted_at": g["submitted_at"],
                "is_own": g["submitter_id"] == p["viewer_user_id"],
                "current_report_id": current["report_id"] if current else None,
                "current_class_size": current["class_size"] if current else None,
                **w.pct_columns(current, "current_"),
                "max_abs_diff": max_abs_diff,
                "published_count": len(
                    w.published_grades(g["offering_id"], exclude=g["report_id"])
                ),
            }
        )
    rows = order_by(rows, (lambda r: r["submitted_at"], "asc"), (lambda r: r["report_id"], "asc"))
    return page(rows, p["limit"], p["offset"])


def b04(w: World, p: Params) -> list[Row]:
    entries = [("remark", log, log["remark_id"], None) for log in w.logs] + [
        ("comment", log, w.comments[log["comment_id"]]["remark_id"], log["comment_id"])
        for log in w.comment_logs
    ]
    rows = []
    for target_type, log, remark_id, comment_id in entries:
        remark = w.remarks[remark_id]
        course = w.course_of(remark)
        if p["target_type"] is not None and target_type != p["target_type"]:
            continue
        if p["admin_id"] is not None and log["admin_id"] != p["admin_id"]:
            continue
        if p["action"] is not None and log["action"] != p["action"]:
            continue
        if p["remark_id"] is not None and remark_id != p["remark_id"]:
            continue
        if p["comment_id"] is not None and comment_id != p["comment_id"]:
            continue
        if p["course_code"] is not None and course["course_code"] != p["course_code"]:
            continue
        if p["from_time"] is not None and log["action_at"] < p["from_time"]:
            continue
        if p["to_time"] is not None and log["action_at"] >= p["to_time"]:
            continue
        rows.append(
            {
                "target_type": target_type,
                "log_id": log["log_id"],
                "action": log["action"],
                "reason": log["reason"],
                "action_at": log["action_at"],
                "admin_id": log["admin_id"],
                "admin_username": w.users[w.user_of_admin[log["admin_id"]]]["username"],
                "remark_id": remark_id,
                "comment_id": comment_id,
                "kind": w.kind(remark_id),
                "course_code": course["course_code"],
                "course_name": course["course_name"],
            }
        )
    rows = order_by(
        rows,
        (lambda r: r["action_at"], "desc"),
        (lambda r: r["target_type"], "desc"),
        (lambda r: r["log_id"], "desc"),
    )
    return page(rows, p["limit"], p["offset"])


def b05(w: World, p: Params) -> list[Row]:
    if p["into_course_code"] not in w.courses or p["from_course_code"] not in w.courses:
        return []
    rows = []
    for o in w.course_offerings(p["from_course_code"]):
        remarks = w.offering_remarks(o["offering_id"], published=False)
        rows.append(
            {
                **_offering_columns(w, o),
                "internal_count": sum(1 for r in remarks if w.kind(r["remark_id"]) == "internal"),
                "external_count": sum(1 for r in remarks if w.kind(r["remark_id"]) == "external"),
                "published_remark_count": sum(1 for r in remarks if r["status"] == "Published"),
                "grade_report_count": sum(
                    1 for g in w.grades.values() if g["offering_id"] == o["offering_id"]
                ),
                "comment_count": sum(w.visible_comment_count(r["remark_id"]) for r in remarks),
                "like_count": sum(r["like_count"] for r in remarks),
            }
        )
    return order_by(
        rows,
        (lambda r: r["academic_year"], "desc"),
        (lambda r: r["term"], "desc"),
        (lambda r: r["serial_no"], "asc"),
    )


# ---- AI 摘要 ---------------------------------------------------------------

S01_BUFFER = timedelta(minutes=5)


def _s01_has_public_data(w: World, code: str) -> bool:
    return bool(w.course_remarks(code)) or any(
        w.published_grades(o["offering_id"]) for o in w.course_offerings(code)
    )


def _s01_change_times(w: World, code: str) -> list[datetime]:
    """S01 要求 3 第三項列出的時間。"""
    times: list[datetime] = []
    remark_ids = set()
    for r in w.course_remarks(code, published=False):
        remark_ids.add(r["remark_id"])
        if r["published_at"] is not None:
            times += [r["published_at"], r["updated_at"]]
    times += [log["action_at"] for log in w.logs if log["remark_id"] in remark_ids]
    for o in w.course_offerings(code):
        for g in w.grades.values():
            if g["offering_id"] != o["offering_id"]:
                continue
            if g["reviewed_at"] is not None:
                times.append(g["reviewed_at"])
            if g["status"] == "Published" and g["reviewer_id"] is None:
                times.append(g["submitted_at"])
    return times


def _s01_needs_refresh(w: World, code: str) -> bool:
    course = w.courses[code]
    version = course["ai_summary_updated_at"]
    if version is None or course["ai_summary"] is None:
        if _s01_has_public_data(w, code):
            return True
    if version is None:
        return False
    return any(t > version - S01_BUFFER for t in _s01_change_times(w, code))


def _s01_group(course: Row) -> int:
    if course["ai_summary_updated_at"] is None:
        return 0
    return 1 if course["ai_summary"] is None else 2


def _s01_row(w: World, code: str, max_remarks: int) -> Row:
    course = w.courses[code]
    remarks = w.course_remarks(code)
    recent = order_by(
        remarks, (lambda r: r["published_at"], "desc"), (lambda r: r["remark_id"], "desc")
    )[:max_remarks]
    graded = []
    for o in w.course_offerings(code):
        latest = w.latest_grade(o["offering_id"])
        if latest is not None:
            graded.append((o, latest))
    graded = order_by(
        graded,
        (lambda pair: pair[0]["academic_year"], "desc"),
        (lambda pair: pair[0]["term"], "desc"),
        (lambda pair: pair[0]["offering_id"], "desc"),
    )[:8]
    stats = w.stats(remarks)
    return {
        "course_code": code,
        "course_name": course["course_name"],
        "dept_name": w.depts[course["dept_code"]]["dept_name"],
        "credits": course["credits"],
        "data_as_of": w.now,
        "summary_version": course["ai_summary_updated_at"],
        **stats,
        "top_tags": w.top_tags(remarks, 10),
        "recent_remarks": [
            {
                "kind": w.kind(r["remark_id"]),
                "academic_year": w.offering_of(r)["academic_year"],
                "term": w.offering_of(r)["term"],
                "quality": r["quality_score"],
                "coolness": r["coolness_score"],
                "sweetness": r["sweetness_score"],
                "substance": r["substance_score"],
                "tags": list(w.tags[r["remark_id"]]),
                "content": w.internal[r["remark_id"]]["content"]
                if r["remark_id"] in w.internal
                else None,
                "article_title": w.articles[w.external[r["remark_id"]]["article_id"]]["title"]
                if r["remark_id"] in w.external
                else None,
            }
            for r in recent
        ],
        "grade_summary": [
            {
                "academic_year": o["academic_year"],
                "term": o["term"],
                "class_size": g["class_size"],
                "pct": {name: g[f"pct_{name}"] for name in GRADES},
            }
            for o, g in graded
        ],
    }


def s01(w: World, p: Params) -> list[Row]:
    if p["course_code"] is not None:
        code = p["course_code"]
        if code not in w.courses or not w.is_final_active(code):
            return []
        return [_s01_row(w, code, p["max_remarks"])]
    codes = [code for code in w.courses if w.is_final_active(code) and _s01_needs_refresh(w, code)]
    codes = order_by(
        codes,
        (lambda c: _s01_group(w.courses[c]), "asc"),
        (
            lambda c: (
                w.courses[c]["ai_summary_updated_at"] if _s01_group(w.courses[c]) == 2 else None
            ),
            "asc_nulls_first",
        ),
        (lambda c: c, "asc"),
    )
    return [_s01_row(w, code, p["max_remarks"]) for code in page(codes, p["limit"])]


# ---- 分析 ------------------------------------------------------------------


def _percent_ranks(values: dict[str, Any]) -> dict[str, Any]:
    """由小到大的百分位排名：（名次 − 1）÷（個數 − 1），同值同名次，只有一個時為 0。"""
    count = len(values)
    return {
        key: rnd(
            Fraction(sum(1 for other in values.values() if other < value), count - 1)
            if count > 1
            else 0,
            4,
        )
        for key, value in values.items()
    }


def x01(w: World, p: Params) -> list[Row]:
    base = {}
    for course in w.courses.values():
        code = course["course_code"]
        if not w.is_final_active(code):
            continue
        if p["dept_code"] is not None and course["dept_code"] != p["dept_code"]:
            continue
        remarks = w.course_remarks(code)
        high = []
        for o in w.course_offerings(code):
            latest = w.latest_grade(o["offering_id"])
            if latest is not None:
                high.append(sum(latest[f"pct_{name}"] or 0 for name in ("a_plus", "a", "a_minus")))
        if len(remarks) < p["min_remarks"] or not remarks or not high:
            continue
        base[code] = {
            "course_code": code,
            "course_name": course["course_name"],
            "dept_code": course["dept_code"],
            "remark_count": len(remarks),
            "avg_sweetness": rnd(mean(r["sweetness_score"] for r in remarks)),
            "graded_offering_count": len(high),
            "high_grade_pct": rnd(mean(high)),
        }
    sweet_rank = _percent_ranks({c: row["avg_sweetness"] for c, row in base.items()})
    grade_rank = _percent_ranks({c: row["high_grade_pct"] for c, row in base.items()})
    rows = [
        {
            "course_code": code,
            "course_name": row["course_name"],
            "dept_code": row["dept_code"],
            "remark_count": row["remark_count"],
            "avg_sweetness": row["avg_sweetness"],
            "sweetness_rank_pct": sweet_rank[code],
            "graded_offering_count": row["graded_offering_count"],
            "high_grade_pct": row["high_grade_pct"],
            "high_grade_rank_pct": grade_rank[code],
            "gap": sweet_rank[code] - grade_rank[code],
        }
        for code, row in base.items()
    ]
    by_code = (lambda r: r["course_code"], "asc")
    if p["direction"] == "over":
        rows = order_by([r for r in rows if r["gap"] > 0], (lambda r: r["gap"], "desc"), by_code)
    elif p["direction"] == "under":
        rows = order_by([r for r in rows if r["gap"] < 0], (lambda r: r["gap"], "asc"), by_code)
    else:
        rows = order_by(rows, (lambda r: abs(r["gap"]), "desc"), by_code)
    return page(rows, p["limit"])


def x02(w: World, p: Params) -> list[Row]:
    per_instructor: dict[int, list[Row]] = {}
    for instructor in w.instructors.values():
        instructor_id = instructor["instructor_id"]
        if instructor["status"] != "Active":
            continue
        if p["instructor_id"] is not None and instructor_id != p["instructor_id"]:
            continue
        if p["dept_code"] is not None and instructor["dept_code"] != p["dept_code"]:
            continue
        by_term: dict[tuple[int, int], list[int]] = defaultdict(list)
        for r in w.remarks.values():
            offering = w.offering_of(r)
            if r["status"] == "Published" and instructor_id in w.teachers[offering["offering_id"]]:
                by_term[(offering["academic_year"], offering["term"])].append(r["quality_score"])
        kept = sorted(
            (term, scores) for term, scores in by_term.items() if len(scores) >= p["min_remarks"]
        )
        rows: list[Row] = []
        total, count = 0, 0
        for (year, term), scores in kept:
            total += sum(scores)
            count += len(scores)
            avg = rnd(mean(scores))
            prev = rows[-1]["avg_quality"] if rows else None
            window = [row["avg_quality"] for row in rows[-2:]] + [avg]
            rows.append(
                {
                    "instructor_id": instructor_id,
                    "instructor_name": instructor["instructor_name"],
                    "academic_year": year,
                    "term": term,
                    "remark_count": len(scores),
                    "avg_quality": avg,
                    "prev_avg_quality": prev,
                    "delta": avg - prev if prev is not None else None,
                    "moving_avg_3": rnd(mean(window)),
                    "cumulative_avg": rnd(Fraction(total, count)),
                }
            )
        if rows:
            per_instructor[instructor_id] = rows
    ranked = order_by(
        list(per_instructor),
        (lambda i: sum(row["remark_count"] for row in per_instructor[i]), "desc"),
        (lambda i: i, "asc"),
    )
    if p["instructor_id"] is None:
        ranked = page(ranked, p["limit"])
    return [row for instructor_id in ranked for row in per_instructor[instructor_id]]


def x03(w: World, p: Params) -> list[Row]:
    def in_period(offering: Row) -> bool:
        return p["from_year"] <= offering["academic_year"] <= p["to_year"]

    rows = []
    for dept in w.depts.values():
        if dept["status"] != "Active":
            continue
        if p["college_name"] is not None and dept["college_name"] != p["college_name"]:
            continue
        courses = [
            c["course_code"]
            for c in w.courses.values()
            if c["dept_code"] == dept["dept_code"]
            and w.is_final_active(c["course_code"])
            and any(in_period(o) for o in w.course_offerings(c["course_code"], active_only=True))
        ]
        if not courses:
            continue
        remarks_by_course = {
            code: [r for r in w.course_remarks(code) if in_period(w.offering_of(r))]
            for code in courses
        }
        remarks = [r for items in remarks_by_course.values() for r in items]
        ids = {r["remark_id"] for r in remarks}
        covered = sum(1 for items in remarks_by_course.values() if items)
        likes = sum(r["like_count"] for r in remarks)
        comments = sum(w.visible_comment_count(rid) for rid in ids)
        bookmarks = sum(1 for (_, rid) in w.bookmarks if rid in ids)
        rows.append(
            {
                "dept_code": dept["dept_code"],
                "dept_name": dept["dept_name"],
                "college_name": dept["college_name"],
                "course_count": len(courses),
                "covered_course_count": covered,
                "coverage_ratio": rnd(Fraction(covered, len(courses)), 4),
                "remark_count": len(remarks),
                "internal_count": sum(1 for rid in ids if w.kind(rid) == "internal"),
                "external_count": sum(1 for rid in ids if w.kind(rid) == "external"),
                "like_count": likes,
                "comment_count": comments,
                "bookmark_count": bookmarks,
                "interactions_per_remark": rnd(Fraction(likes + comments + bookmarks, len(remarks)))
                if remarks
                else None,
            }
        )
    for row in rows:
        row["coverage_rank"] = 1 + sum(
            1 for other in rows if other["coverage_ratio"] > row["coverage_ratio"]
        )
    return order_by(rows, (lambda r: r["coverage_rank"], "asc"), (lambda r: r["dept_code"], "asc"))


def _bucket_start(moment: datetime, bucket: str) -> datetime:
    local = moment.astimezone(TAIPEI).replace(hour=0, minute=0, second=0, microsecond=0)
    if bucket == "week":
        local -= timedelta(days=local.weekday())
    return local


def _percentile(values: list[Fraction], fraction: Fraction) -> Fraction | None:
    """連續內插的百分位數。"""
    if not values:
        return None
    ordered = sorted(values)
    position = fraction * (len(ordered) - 1)
    lower = int(position)
    if lower + 1 >= len(ordered):
        return ordered[lower]
    return ordered[lower] + (ordered[lower + 1] - ordered[lower]) * (position - lower)


def _hours(delta: timedelta) -> Fraction:
    return Fraction(delta // timedelta(microseconds=1), 3_600_000_000)


def x04(w: World, p: Params) -> list[Row]:
    step = timedelta(days=7 if p["bucket"] == "week" else 1)

    # (送出時間, 審核時間或 None, 是否通過, 沒有審核時是否仍算待審)
    remark_items = []
    for review in w.internal.values():
        remark = w.remarks[review["remark_id"]]
        decisions = [
            log
            for log in w.logs
            if log["remark_id"] == remark["remark_id"] and log["action"] in ("Approve", "Reject")
        ]
        first = min(decisions, key=lambda log: (log["action_at"], log["log_id"]), default=None)
        remark_items.append(
            (
                remark["created_at"],
                first["action_at"] if first else None,
                bool(first) and first["action"] == "Approve",
                remark["status"] != "Deleted",
            )
        )
    grade_items = [
        (g["submitted_at"], g["reviewed_at"], g["status"] == "Published", True)
        for g in w.grades.values()
        if not w.is_direct_published(g)
    ]

    rows = []
    start = _bucket_start(p["from_time"], p["bucket"])
    while start < p["to_time"]:
        end = start + step
        for item_type, items in (("grade", grade_items), ("remark", remark_items)):
            decided = [i for i in items if i[1] is not None and start <= i[1] < end]
            approved = sum(1 for i in decided if i[2])
            latencies = [_hours(i[1] - i[0]) for i in decided]
            backlog = sum(
                1
                for created, decided_at, _, counts_when_open in items
                if created < end
                and (decided_at >= end if decided_at is not None else counts_when_open)
            )
            rows.append(
                {
                    "period_start": start,
                    "item_type": item_type,
                    "decided_count": len(decided),
                    "approved_count": approved,
                    "approve_rate": rnd(Fraction(approved, len(decided)), 4) if decided else None,
                    "median_latency_hours": rnd(_percentile(latencies, Fraction(1, 2))),
                    "p90_latency_hours": rnd(_percentile(latencies, Fraction(9, 10))),
                    "backlog_at_end": backlog,
                }
            )
        start = end
    return rows


def x05(w: World, p: Params) -> list[Row]:
    population = [
        r
        for r in w.remarks.values()
        if r["status"] == "Published"
        and w.tags[r["remark_id"]]
        and (p["kind"] is None or w.kind(r["remark_id"]) == p["kind"])
    ]
    total = len(population)
    tag_count = Counter(tag for r in population for tag in w.tags[r["remark_id"]])
    pairs: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for r in population:
        for a, b in combinations(sorted(w.tags[r["remark_id"]], key=lambda t: t.encode()), 2):
            pairs[(a, b)].append(r)
    overall = rnd(mean(w.avg_score(r) for r in population))
    rows = []
    for (a, b), remarks in pairs.items():
        if len(remarks) < p["min_pair_count"]:
            continue
        with_pair = rnd(mean(w.avg_score(r) for r in remarks))
        rows.append(
            {
                "tag_a": a,
                "tag_b": b,
                "pair_count": len(remarks),
                "tag_a_count": tag_count[a],
                "tag_b_count": tag_count[b],
                "lift": rnd(Fraction(len(remarks) * total, tag_count[a] * tag_count[b]), 4),
                "avg_score_with_pair": with_pair,
                "avg_score_overall": overall,
                "score_diff": with_pair - overall,
            }
        )
    rows = order_by(
        rows,
        (lambda r: r["lift"], "desc"),
        (lambda r: r["pair_count"], "desc"),
        (lambda r: r["tag_a"].encode(), "asc"),
        (lambda r: r["tag_b"].encode(), "asc"),
    )
    return page(rows, p["limit"])


def n02(w: World, p: Params) -> list[Row]:
    """N02 的 SQL 部分。"""
    totals: dict[str, list[int]] = {}
    for code, views, visitors in zip(
        p["course_codes"], p["view_counts"], p["visitor_counts"], strict=True
    ):
        if code not in w.courses:
            continue
        final = w.final_code(code)
        if w.courses[final]["status"] != "Active":
            continue
        entry = totals.setdefault(final, [0, 0])
        entry[0] += views
        entry[1] += visitors
    rows = []
    for code, (views, visitors) in totals.items():
        remarks = w.course_remarks(code)
        if len(remarks) > p["max_remarks"]:
            continue
        course = w.courses[code]
        rows.append(
            {
                "course_code": code,
                "course_name": course["course_name"],
                "dept_name": w.depts[course["dept_code"]]["dept_name"],
                "distinct_visitors": visitors,
                "view_count": views,
                "published_remark_count": len(remarks),
                "recent_remark_count": sum(
                    1 for r in remarks if r["published_at"] >= p["recent_since"]
                ),
                "visitors_per_remark": rnd(Fraction(visitors, len(remarks))) if remarks else None,
            }
        )
    rows = order_by(
        rows,
        (lambda r: r["distinct_visitors"], "desc"),
        (lambda r: r["published_remark_count"], "asc"),
        (lambda r: r["course_code"], "asc"),
    )
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
    return page(rows, p["limit"])


# ---- MongoDB ---------------------------------------------------------------


def n01_mongo(w: World, p: Params) -> list[Row]:
    groups: dict[str, list[Row]] = defaultdict(list)
    for event in w.events["search_events"]:
        if p["since"] <= event["ts"] < p["until"] and event["q_norm"] != "":
            groups[event["q_norm"]].append(event)
    rows = []
    for q_norm, events in groups.items():
        zero = [e for e in events if e["result_count"] == 0]
        last = max(events, key=lambda e: e["ts"])
        if len(zero) < p["min_count"] or last["result_count"] != 0:
            continue
        rows.append(
            {
                "q_norm": q_norm,
                "zero_result_count": len(zero),
                "search_count": len(events),
                "zero_ratio": float(rnd(Fraction(len(zero), len(events)), 4)),
                "distinct_visitors": len({e["visitor_id"] for e in zero}),
                "last_searched_at": last["ts"],
                "last_result_count": last["result_count"],
            }
        )
    rows = order_by(
        rows,
        (lambda r: r["distinct_visitors"], "desc"),
        (lambda r: r["zero_result_count"], "desc"),
        (lambda r: r["q_norm"], "asc"),
    )
    return page(rows, p["limit"])


def n02_mongo(w: World, p: Params) -> list[Row]:
    groups: dict[str, list[Row]] = defaultdict(list)
    for event in w.events["course_view_events"]:
        if p["since"] <= event["ts"] < p["until"]:
            groups[event["course_code"]].append(event)
    rows = [
        {
            "course_code": code,
            "view_count": len(events),
            "distinct_visitors": len({e["visitor_id"] for e in events}),
        }
        for code, events in groups.items()
    ]
    rows = order_by(
        rows, (lambda r: r["distinct_visitors"], "desc"), (lambda r: r["course_code"], "asc")
    )
    return page(rows, p["top_n"])


SQL_ORACLES: dict[str, Callable[[World, Params], list[Row]]] = {
    "A01": a01,
    "A02": a02,
    "M01": m01,
    "M02": m02,
    "M03": m03,
    "U01": u01,
    "U02": u02,
    "U03": u03,
    "U04": u04,
    "U05": u05,
    "U06": u06,
    "U07": u07,
    "U08": u08,
    "B01": b01,
    "B02": b02,
    "B03": b03,
    "B04": b04,
    "B05": b05,
    "S01": s01,
    "X01": x01,
    "X02": x02,
    "X03": x03,
    "X04": x04,
    "X05": x05,
    "N02": n02,
}
MONGO_ORACLES: dict[str, Callable[[World, Params], list[Row]]] = {
    "N01": n01_mongo,
    "N02": n02_mongo,
}
