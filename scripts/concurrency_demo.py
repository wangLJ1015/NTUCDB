#!/usr/bin/env python3
"""併行控制的展示腳本（藍圖 P10：把 T-01～T-05 做成可在畫面上重現的腳本）。

兩個前端開著同一頁時，人手很難讓兩個請求真的同時送出，所以由本腳本以多條執行緒在同一瞬間
送出請求（`threading.Barrier`），兩個瀏覽器的畫面則經由 SSE（API-61）顯示結果。步驟與畫面上
會看到的變化見 `docs/report/concurrency_demo.md`。

用法（在專案根目錄；後端與兩個前端先依 README 啟動）：

    uv run --project backend python scripts/concurrency_demo.py all
    uv run --project backend python scripts/concurrency_demo.py t02

- 只透過後端的 API 操作，和瀏覽器送出的請求相同；不直接連資料庫，所以不受 H-03 影響，
  交易與鎖定都由後端執行（`transactions.md` 第 2 節）。
- 展示資料由腳本經 API 建立：系所 `DEMO`、教師「併行展示教師」、課程 `DEMO101`，每次執行
  另建新的班次；T-05 每次建立一對新的課程（課號 `DMS…`、`DMT…`）。主檔只能軟刪除，所以
  只對自己的開發 branch（或為展示另開的 Neon branch）執行，不對 production 執行。
- 帳號：種子的 Admin（預設 `admin1`、`admin2`，先以 `scripts/set_password.py` 設定密碼），
  與兩個一般使用者（預設 `demo_a`、`demo_b`，不存在時由腳本以 API-01 註冊）。密碼以 getpass
  從終端機讀入，不接受命令列參數或環境變數；兩個一般使用者共用同一個密碼，方便在瀏覽器登入。
- 每個情境先建立資料、印出兩個瀏覽器要開的網址並暫停，按 Enter 後才同時送出請求；
  `--yes` 不暫停。結果與預期不符時結束碼為 1。
"""

from __future__ import annotations

import argparse
import getpass
import secrets
import sys
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import httpx

DEFAULT_API = "http://localhost:8000"
DEFAULT_FRONTEND = "http://localhost:5173"
DEMO_DEPT = "DEMO"
DEMO_COURSE = "DEMO101"
DEMO_COURSE_NAME = "併行控制展示課程"
DEMO_INSTRUCTOR = "併行展示教師"
SCENARIOS = ("t01", "t02", "t03", "t04", "t05")


class DemoError(RuntimeError):
    """展示無法繼續（帳號、權限或資料準備失敗）。"""


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------


@dataclass
class Account:
    """一位使用者的連線；cookie 存在各自的 client 中，彼此獨立，如同兩個瀏覽器。"""

    username: str
    client: httpx.Client

    def call(self, method: str, path: str, body: Any = None, **params: Any) -> httpx.Response:
        query = {k: v for k, v in params.items() if v is not None}
        return self.client.request(method, f"/api{path}", json=body, params=query or None)

    def ok(self, method: str, path: str, body: Any = None, **params: Any) -> Any:
        res = self.call(method, path, body, **params)
        if res.status_code >= 400:
            raise DemoError(
                f"{self.username} {method} {path} 失敗：{res.status_code} {error_code(res)}"
            )
        return res.json() if res.content else None


def error_code(res: httpx.Response) -> str:
    try:
        return str(res.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return ""


def describe(res: httpx.Response) -> str:
    code = error_code(res)
    return f"{res.status_code} {code}".strip()


def race(*calls: Callable[[], httpx.Response]) -> list[httpx.Response]:
    """讓所有請求在同一瞬間送出（Barrier），回傳各自的回應（依參數順序）。"""
    barrier = threading.Barrier(len(calls))

    def run(call: Callable[[], httpx.Response]) -> httpx.Response:
        barrier.wait()
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return [f.result() for f in [pool.submit(run, call) for call in calls]]


def login(client: httpx.Client, username: str, password: str) -> Account:
    account = Account(username, client)
    res = account.call("POST", "/auth/login", {"login": username, "password": password})
    if res.status_code != 200:
        raise DemoError(f"{username} 登入失敗：{describe(res)}")
    return account


def register_or_login(client: httpx.Client, username: str, password: str) -> Account:
    account = Account(username, client)
    body = {"username": username, "email": f"{username}@demo.ntucdb.example", "password": password}
    res = account.call("POST", "/auth/register", body)
    if res.status_code == 201:
        return account
    if res.status_code == 409:
        return login(client, username, password)
    raise DemoError(f"註冊 {username} 失敗：{describe(res)}")


# --------------------------------------------------------------------------
# 情境
# --------------------------------------------------------------------------


@dataclass
class Outcome:
    scenario: str
    ok: bool
    facts: dict[str, Any] = field(default_factory=dict)


SCORES = {"quality": 4, "coolness": 3, "sweetness": 4, "substance": 4}
PCT_A = {"a_plus": 30, "a": 30, "a_minus": 20, "b_plus": 10, "b": 10}
PCT_B = {"a_plus": 10, "a": 20, "a_minus": 30, "b_plus": 20, "b": 20}


class Demo:
    def __init__(
        self,
        admins: tuple[Account, Account],
        users: tuple[Account, Account],
        *,
        year: int,
        term: int,
        frontend: str = DEFAULT_FRONTEND,
        out: Callable[[str], None] = print,
        pause: Callable[[str], None] | None = None,
    ) -> None:
        self.admins = admins
        self.users = users
        self.year = year
        self.term = term
        self.frontend = frontend.rstrip("/")
        self.out = out
        self.pause = pause or (lambda _message: None)
        self._instructor_id: int | None = None
        self._offering_id: int | None = None

    # --- 準備資料（全部經由後臺 API） ----------------------------------

    def url(self, path: str) -> str:
        return f"{self.frontend}{path}"

    def tag(self) -> str:
        return secrets.token_hex(3).upper()

    def ensure_master(self) -> None:
        admin = self.admins[0]
        res = admin.call(
            "POST",
            "/admin/departments",
            {"dept_code": DEMO_DEPT, "dept_name": "併行展示系", "college_name": "展示學院"},
        )
        if res.status_code not in (201, 409):
            raise DemoError(f"建立系所 {DEMO_DEPT} 失敗：{describe(res)}")
        self.ensure_course(DEMO_COURSE, DEMO_COURSE_NAME)

    def instructor_id(self) -> int:
        if self._instructor_id is None:
            admin = self.admins[0]
            found = admin.ok("GET", "/instructors", q=DEMO_INSTRUCTOR, dept_code=DEMO_DEPT)
            matches = [i for i in found["items"] if i["instructor_name"] == DEMO_INSTRUCTOR]
            if matches:
                self._instructor_id = int(matches[0]["instructor_id"])
            else:
                body = {"instructor_name": DEMO_INSTRUCTOR, "dept_code": DEMO_DEPT}
                self._instructor_id = int(
                    admin.ok("POST", "/admin/instructors", body)["instructor_id"]
                )
        return self._instructor_id

    def ensure_course(self, code: str, name: str) -> None:
        body = {
            "course_code": code,
            "course_identifier": code,
            "course_name": name,
            "credits": 2,
            "dept_code": DEMO_DEPT,
        }
        res = self.admins[0].call("POST", "/admin/courses", body)
        if res.status_code not in (201, 409):
            raise DemoError(f"建立課程 {code} 失敗：{describe(res)}")

    def new_offering(self, course_code: str, name: str, year: int, term: int) -> int:
        serial = f"D{self.tag()}"
        body = {
            "course_code": course_code,
            "academic_year": year,
            "term": term,
            "serial_no": serial,
            "class_code": serial,
            "offering_course_name": name,
            "schedule_text": "展示用",
            "instructor_ids": [self.instructor_id()],
        }
        return int(self.admins[0].ok("POST", "/admin/offerings", body)["offering_id"])

    def demo_offering(self) -> int:
        """T-01、T-02、T-04 共用的班次（DEMO101 本學期），每次執行建立一個。"""
        if self._offering_id is None:
            self.ensure_master()
            self._offering_id = self.new_offering(
                DEMO_COURSE, DEMO_COURSE_NAME, self.year, self.term
            )
        return self._offering_id

    def post_review(self, author: Account, offering_id: int, content: str) -> dict[str, Any]:
        body = {"offering_id": offering_id, **SCORES, "content": content, "is_anonymous": False}
        return author.ok("POST", "/remarks", body)

    def published_review(
        self, author: Account, approver: Account, offering_id: int, content: str
    ) -> int:
        posted = self.post_review(author, offering_id, content)
        approver.ok(
            "POST",
            f"/admin/remarks/{posted['remark_id']}/approve",
            {"expected_updated_at": posted["updated_at"]},
        )
        return int(posted["remark_id"])

    def queue_item(self, admin: Account, remark_id: int, course_code: str) -> dict[str, Any] | None:
        page = admin.ok(
            "GET", "/admin/remarks", status="Pending", course_code=course_code, limit=100
        )
        return next((r for r in page["items"] if r["remark_id"] == remark_id), None)

    def logs(self, admin: Account, **params: Any) -> list[dict[str, Any]]:
        return admin.ok("GET", "/admin/logs", target_type="remark", limit=100, **params)["items"]

    def report(self, label: str, responses: Iterable[tuple[str, httpx.Response]]) -> None:
        self.out(f"  {label}")
        for who, res in responses:
            self.out(f"    {who:<12} → {describe(res)}")

    def verdict(self, scenario: str, ok: bool, facts: dict[str, Any], explain: str) -> Outcome:
        self.out(f"  結果：{'符合預期' if ok else '與預期不符'}。{explain}")
        return Outcome(scenario, ok, facts)

    # --- T-01 同一人連按兩次讚；多人同時按讚 ---------------------------

    def t01(self) -> Outcome:
        self.out("T-01 同一人連按兩次讚；多人同時按讚（W-07，lost update 與重複新增）")
        offering = self.demo_offering()
        author, other = self.users
        remark_id = self.published_review(
            author, self.admins[1], offering, "T-01 展示：大家同時按讚這篇評價。"
        )
        everyone = [*self.users, *self.admins]
        self.pause(
            f"兩個瀏覽器開啟 {self.url(f'/remarks/{remark_id}')}"
            f"（或課程頁 {self.url(f'/courses/{DEMO_COURSE}')}），"
            f"看到讚數為 0 後按 Enter：{len(everyone)} 位使用者各連按兩次讚，"
            f"共 {2 * len(everyone)} 個請求同時送出"
        )
        path = f"/remarks/{remark_id}/like"
        likes = race(*(lambda a=a: a.call("PUT", path) for a in everyone for _ in range(2)))
        self.report(
            "同時按讚",
            [
                (a.username, r)
                for a, r in zip([a for a in everyone for _ in range(2)], likes, strict=True)
            ],
        )
        after_like = int(author.ok("GET", f"/remarks/{remark_id}")["like_count"])
        self.out(f"  讚數：{after_like}（預期 {len(everyone)}：每人只算一次）")

        self.pause(f"按 Enter：{author.username} 與 {other.username} 各連按兩次「取消讚」")
        unlikes = race(
            *(lambda a=a: a.call("DELETE", path) for a in (author, other) for _ in range(2))
        )
        self.report(
            "同時取消",
            [(a.username, r) for a, r in zip([author, author, other, other], unlikes, strict=True)],
        )
        after_unlike = int(author.ok("GET", f"/remarks/{remark_id}")["like_count"])
        self.out(f"  讚數：{after_unlike}（預期 {len(everyone) - 2}）")

        ok = (
            all(r.status_code == 200 for r in [*likes, *unlikes])
            and after_like == len(everyone)
            and after_unlike == len(everyone) - 2
        )
        facts = {"remark_id": remark_id, "after_like": after_like, "after_unlike": after_unlike}
        return self.verdict(
            "t01",
            ok,
            facts,
            "重複的讚由主鍵擋下（ON CONFLICT DO NOTHING），"
            "讚數以「目前值加減 1」更新，沒有遺失也沒有重複。",
        )

    # --- T-02 兩位 Admin 同時審同一份評價 -------------------------------

    def t02(self) -> Outcome:
        self.out("T-02 兩位 Admin 同時審同一份評價（W-14，lost update）")
        offering = self.demo_offering()
        first, second = self.admins
        queue = self.url(f"/admin/remarks?status=Pending&course={DEMO_COURSE}")
        self.pause(
            f"兩個瀏覽器分別以 {first.username}、{second.username} 開啟 {queue}，"
            "按 Enter 後送出一篇新評價"
        )
        posted = self.post_review(
            self.users[1], offering, "T-02 展示：兩位業務經營者會同時審這篇評價。"
        )
        remark_id = int(posted["remark_id"])
        self.out(
            f"  {self.users[1].username} 送出評價 #{remark_id}，"
            "兩個後臺佇列應在數秒內同時出現這一篇"
        )
        self.pause(f"按 Enter：{first.username} 核准、{second.username} 退回，同時送出")
        version = {"expected_updated_at": posted["updated_at"]}
        approve, reject = race(
            lambda: first.call("POST", f"/admin/remarks/{remark_id}/approve", version),
            lambda: second.call(
                "POST",
                f"/admin/remarks/{remark_id}/reject",
                {**version, "reason": "T-02 展示：同時審核"},
            ),
        )
        self.report(
            "同時審核", [(f"{first.username} 核准", approve), (f"{second.username} 退回", reject)]
        )
        status = first.ok("GET", f"/remarks/{remark_id}")["status"]
        logs = self.logs(first, remark_id=remark_id)
        winners = [r for r in (approve, reject) if r.status_code == 200]
        losers = [
            r
            for r in (approve, reject)
            if r.status_code == 409 and error_code(r) == "state_conflict"
        ]
        expected = "Published" if approve.status_code == 200 else "Rejected"
        self.out(
            f"  評價狀態：{status}；管理紀錄：{len(logs)} 筆"
            f"（{', '.join(log['action'] for log in logs)}）"
        )
        ok = len(winners) == 1 and len(losers) == 1 and status == expected and len(logs) == 1
        facts = {"remark_id": remark_id, "status": status, "logs": len(logs)}
        return self.verdict(
            "t02",
            ok,
            facts,
            "先拿到列鎖（FOR UPDATE）的一方成功；後到的一方等鎖釋放後讀到新狀態，"
            "回 409 state_conflict，不寫管理紀錄。",
        )

    # --- T-03 兩人同時送出同班次第一份成績 -------------------------------

    def t03(self) -> Outcome:
        self.out("T-03 兩人同時送出同一班次的第一份成績（W-12，phantom）")
        self.ensure_master()
        offering = self.new_offering(DEMO_COURSE, DEMO_COURSE_NAME, self.year, self.term)
        a, b = self.users
        grades_queue = self.url(f"/admin/grades?status=Pending&course={DEMO_COURSE}")
        self.pause(
            f"一個瀏覽器以 Admin 開啟 {grades_queue}，"
            f"另一個開啟課程頁 {self.url(f'/courses/{DEMO_COURSE}')} 的成績分布；"
            f"按 Enter：{a.username} 與 {b.username} 同時投稿新班次 #{offering} 的成績"
        )
        ra, rb = race(
            lambda: a.call(
                "POST", "/grade-reports", {"offering_id": offering, "class_size": 60, "pct": PCT_A}
            ),
            lambda: b.call(
                "POST", "/grade-reports", {"offering_id": offering, "class_size": 60, "pct": PCT_B}
            ),
        )
        self.report("同時投稿", [(a.username, ra), (b.username, rb)])
        statuses = sorted(r.json()["status"] for r in (ra, rb) if r.status_code == 201)
        self.out(f"  兩份投稿的狀態：{', '.join(statuses)}")
        ok = statuses == ["Pending", "Published"]
        return self.verdict(
            "t03",
            ok,
            {"offering_id": offering, "statuses": statuses},
            "先鎖住班次列的一方成為第一份並直接公開；後到的一方在鎖釋放後看到已有公開的成績，存為待審。",
        )

    # --- T-04 作者修改時 Admin 正在審核 --------------------------------

    def t04(self) -> Outcome:
        self.out("T-04 作者修改時 Admin 正在審核（W-05、W-14，跨請求的 lost update）")
        offering = self.demo_offering()
        author = self.users[0]
        admin = self.admins[0]
        posted = self.post_review(author, offering, "T-04 展示：修改前的內容。")
        remark_id = int(posted["remark_id"])
        queue = self.url(f"/admin/remarks?status=Pending&course={DEMO_COURSE}")
        self.pause(
            f"一個瀏覽器以 {admin.username} 開啟 {queue}，"
            f"另一個以 {author.username} 開啟 {self.url(f'/remarks/{remark_id}/edit')}；"
            "按 Enter：Admin 讀到評價（版本 v1）後，作者送出修改"
        )
        seen = self.queue_item(admin, remark_id, DEMO_COURSE)
        if seen is None:
            raise DemoError(f"後臺佇列中找不到評價 #{remark_id}")
        stale = seen["updated_at"]
        self.out(f"  {admin.username} 畫面上的版本：{stale}")
        edit = author.call(
            "PATCH",
            f"/remarks/{remark_id}",
            {"expected_updated_at": stale, "content": "T-04 展示：作者修改後的內容。"},
        )
        self.report("作者修改", [(author.username, edit)])
        self.pause(f"按 Enter：{admin.username} 以畫面上的舊版本核准")
        approve_stale = admin.call(
            "POST", f"/admin/remarks/{remark_id}/approve", {"expected_updated_at": stale}
        )
        self.report("以舊版本核准", [(admin.username, approve_stale)])
        fresh = self.queue_item(admin, remark_id, DEMO_COURSE)
        approve_fresh = admin.call(
            "POST",
            f"/admin/remarks/{remark_id}/approve",
            {"expected_updated_at": fresh["updated_at"] if fresh else stale},
        )
        self.report("重新讀取後核准", [(admin.username, approve_fresh)])
        detail = author.ok("GET", f"/remarks/{remark_id}")
        self.out(f"  評價狀態：{detail['status']}；公開的內容：{detail['content']}")
        ok = (
            edit.status_code == 200
            and approve_stale.status_code == 409
            and error_code(approve_stale) == "stale_version"
            and approve_fresh.status_code == 200
            and detail["status"] == "Published"
            and detail["content"] == "T-04 展示：作者修改後的內容。"
        )
        return self.verdict(
            "t04",
            ok,
            {"remark_id": remark_id, "stale": approve_stale.status_code},
            "核准帶著畫面上的版本（updated_at）；版本已被作者的修改更新，所以回 409 stale_version，"
            "Admin 重新讀取、看過新內容後才核准，修改不會未經審核就公開。",
        )

    # --- T-05 課程整併時有新評價寫入 -----------------------------------

    def t05(self) -> Outcome:
        self.out("T-05 課程整併時有新評價寫入（W-23，phantom／incorrect summary）")
        self.ensure_master()
        tag = self.tag()
        source, target = f"DMS{tag}", f"DMT{tag}"
        self.ensure_course(source, f"整併展示舊課 {tag}")
        self.ensure_course(target, f"整併展示新課 {tag}")
        prev_year, prev_term = (self.year - 1, 2) if self.term == 1 else (self.year, 1)
        source_offering = self.new_offering(source, f"整併展示舊課 {tag}", prev_year, prev_term)
        self.new_offering(target, f"整併展示新課 {tag}", self.year, self.term)
        author, writer = self.users
        old = self.published_review(
            author, self.admins[1], source_offering, "T-05 展示：整併前就有的評價。"
        )
        admin = self.admins[0]
        self.pause(
            f"兩個瀏覽器分別開啟 {self.url(f'/courses/{source}')} 與 "
            f"{self.url(f'/courses/{target}')}；"
            f"按 Enter：{admin.username} 把 {source} 併入 {target}，"
            f"同時 {writer.username} 在 {source} 發表評價"
        )
        merge, review = race(
            lambda: admin.call(
                "POST", f"/admin/courses/{source}/merge", {"into": target, "reason": "T-05 展示"}
            ),
            lambda: writer.call(
                "POST",
                "/remarks",
                {
                    "offering_id": source_offering,
                    **SCORES,
                    "content": "T-05 展示：整併時送出的評價。",
                    "is_anonymous": False,
                },
            ),
        )
        self.report(
            "同時送出", [(f"{admin.username} 整併", merge), (f"{writer.username} 發表評價", review)]
        )
        if merge.status_code != 200 or review.status_code != 201:
            return self.verdict("t05", False, {}, "整併與發表評價都應該成功。")
        new = int(review.json()["remark_id"])
        logged = int(merge.json()["logged_remark_count"])
        moves = [
            log
            for log in self.logs(admin, action="Move", course_code=target)
            if log["remark"]["remark_id"] in (old, new)
        ]
        homes = {
            "old": author.ok("GET", f"/remarks/{old}")["course_code"],
            "new": writer.ok("GET", f"/remarks/{new}")["course_code"],
        }
        order = (
            "評價先寫入，整併時一併移動"
            if logged == 2
            else "評價等整併提交後才寫入，直接掛在新課程"
        )
        self.out(
            f"  整併記錄的移動：{logged} 份；Move 紀錄：{len(moves)} 筆；"
            f"兩份評價目前所屬課程：{homes['old']}、{homes['new']}"
        )
        self.out(f"  這一次的順序：{order}")
        ok = logged in (1, 2) and len(moves) == logged and homes == {"old": target, "new": target}
        return self.verdict(
            "t05",
            ok,
            {"source": source, "target": target, "logged": logged, "moves": len(moves)},
            "整併鎖住來源課程的所有班次；新評價的外鍵檢查要等整併提交，"
            "所以每份整併時已存在的評價都有 Move 紀錄，"
            "之後寫入的評價也落在新課程，沒有遺漏。",
        )

    def run(self, scenarios: Iterable[str]) -> list[Outcome]:
        results = []
        for name in scenarios:
            self.out("")
            results.append(getattr(self, name)())
        return results


# --------------------------------------------------------------------------
# 命令列
# --------------------------------------------------------------------------


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="T-01～T-05 併行控制展示（docs/report/concurrency_demo.md）"
    )
    parser.add_argument(
        "scenario", choices=[*SCENARIOS, "all"], help="要展示的情境；all 依序執行五個"
    )
    parser.add_argument("--api", default=DEFAULT_API, help=f"後端網址（預設 {DEFAULT_API}）")
    parser.add_argument(
        "--frontend",
        default=DEFAULT_FRONTEND,
        help="前端網址，也是寫入請求的 Origin，必須列在後端的 FRONTEND_ORIGINS"
        f"（預設 {DEFAULT_FRONTEND}）",
    )
    parser.add_argument("--admins", default="admin1,admin2", help="兩位 Admin 的帳號，以逗號分隔")
    parser.add_argument(
        "--users", default="demo_a,demo_b", help="兩位一般使用者的帳號，不存在時註冊"
    )
    parser.add_argument(
        "--year", type=int, default=115, help="目前學年（同後端的 CURRENT_ACADEMIC_YEAR）"
    )
    parser.add_argument(
        "--term", type=int, choices=(1, 2), default=1, help="目前學期（同 CURRENT_TERM）"
    )
    parser.add_argument("--yes", action="store_true", help="不暫停，直接執行")
    return parser.parse_args(argv)


def pair(text: str, what: str) -> tuple[str, str]:
    names = [n.strip() for n in text.split(",") if n.strip()]
    if len(names) != 2 or names[0] == names[1]:
        raise SystemExit(f"{what}要給兩個不同的帳號，以逗號分隔")
    return names[0], names[1]


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args(argv)
    admin_names = pair(args.admins, "--admins ")
    user_names = pair(args.users, "--users ")

    def new_client() -> httpx.Client:
        return httpx.Client(
            base_url=args.api.rstrip("/"), headers={"Origin": args.frontend.rstrip("/")}, timeout=60
        )

    try:
        admins = tuple(
            login(new_client(), name, getpass.getpass(f"{name} 的密碼：")) for name in admin_names
        )
        shared = getpass.getpass(
            f"{user_names[0]}、{user_names[1]} 的密碼（不存在時以此密碼註冊）："
        )
        users = tuple(register_or_login(new_client(), name, shared) for name in user_names)
    except httpx.HTTPError as exc:
        print(f"連不上後端 {args.api}：{exc}", file=sys.stderr)
        return 2
    except DemoError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    def pause(message: str) -> None:
        if not args.yes:
            input(f"  ▶ {message}\n")

    demo = Demo(admins, users, year=args.year, term=args.term, frontend=args.frontend, pause=pause)  # type: ignore[arg-type]
    scenarios = SCENARIOS if args.scenario == "all" else (args.scenario,)
    try:
        results = demo.run(scenarios)
    except (DemoError, httpx.HTTPError) as exc:
        print(f"展示中止：{exc}", file=sys.stderr)
        return 2
    print("")
    for r in results:
        print(f"{r.scenario.upper()}：{'符合預期' if r.ok else '與預期不符'}")
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
