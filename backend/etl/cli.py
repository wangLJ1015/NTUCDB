"""ETL 指令列入口（由 `scripts/etl.py` 呼叫）。

    uv run --project backend python scripts/etl.py all                    # 開發 branch
    uv run --project backend python scripts/etl.py all --env-file .env.prod  # production
    uv run --project backend python scripts/etl.py courses               # 115-1 與 114-2
    uv run --project backend python scripts/etl.py courses --semester 114-2
    uv run --project backend python scripts/etl.py articles --since 2020-08-01
    uv run --project backend python scripts/etl.py synthetic
    uv run --project backend python scripts/etl.py grades
    uv run --project backend python scripts/etl.py grades --no-synthetic --cache-only
    uv run --project backend python scripts/etl.py profile --semester 115-1
    uv run --project backend python scripts/etl.py report
    uv run --project backend python scripts/etl.py annotation-sheet
    uv run --project backend python scripts/etl.py annotation-score <標註結果.csv>...

連線走 direct 端點（DATABASE_URL_DIRECT；`--target test` 改用 TEST_DATABASE_URL_DIRECT）。
每個步驟都可以重跑：已存在的資料不動，只新增（藍圖 3.0.3 P4-2）。
中間產物（課程網快取、Gemini 抽取結果、每篇文章的對應結果）放在 `data/`，不進版控。
寫入資料庫的步驟，輸出檔名都帶設定檔與目標（例：`article_outcomes_env-prod_dev.csv`），
production 與開發 branch 的紀錄不會混在一起（P4-r1 建議 7）。
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from app.config import REPO_ROOT, load_settings, resolve_env_file

DATA_DIR = REPO_ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
OUTPUT_DIR = DATA_DIR / "etl"
ANNOTATION_DIR = REPO_ROOT / "docs" / "report" / "annotation"
GRADES_DIR = DATA_DIR / "grades"

TARGETS = {"dev": "database_url_direct", "test": "test_database_url_direct"}
DEFAULT_SEMESTER = "115-1"
DEFAULT_SINCE = "2020-08-01"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"

logger = logging.getLogger("etl")

# 大量寫入後更新統計資訊，讓 planner 依實際的資料分布選擇計畫（藍圖 3.0.11 P4-32）。
_MASTER_TABLES = (
    "department",
    "instructor",
    "course",
    "course_term",
    "course_offering",
    "offering_instructor",
)
ANALYZE_TABLES = {
    "courses": _MASTER_TABLES,
    # 文章與成績會回填歷史班次，所以也包含主檔
    "articles": _MASTER_TABLES + ("external_article", "remark", "external_review", "remark_tag"),
    "synthetic": (
        "app_user",
        "remark",
        "internal_review",
        "remark_tag",
        "moderation_log",
        "remark_like",
        "bookmark",
        "comment",
        "comment_moderation_log",
    ),
    "grades": _MASTER_TABLES + ("grade_report",),
}


def _connect(args: argparse.Namespace) -> psycopg.Connection:
    env_file = resolve_env_file(args.env_file)
    settings = load_settings(env_file)
    conninfo = getattr(settings, TARGETS[args.target])
    if not conninfo:
        raise SystemExit(f"缺少 {TARGETS[args.target].upper()}（設定檔 {env_file.name}）")
    print(f"設定檔：{env_file.name}；目標：{args.target}")
    conn = psycopg.connect(conninfo, connect_timeout=20)
    if args.schema:
        sys.path.insert(0, str(REPO_ROOT / "scripts"))
        import migrate

        migrate.use_schema(conn, args.schema)
        conn.commit()
    return conn


def run_label(env_file: Path, target: str) -> str:
    """輸出檔名用的標記：設定檔名去掉開頭的點、其餘的點換成 `-`，再接目標。

    `.env` + dev → `env_dev`；`.env.prod` + dev → `env-prod_dev`。
    """
    name = env_file.name.lstrip(".").replace(".", "-") or "env"
    return f"{name}_{target}"


def _label(args: argparse.Namespace) -> str:
    return run_label(resolve_env_file(args.env_file), args.target)


def _settings(args: argparse.Namespace):
    return load_settings(resolve_env_file(args.env_file))


def _nol(*, offline: bool = False):
    """台大課程網的查詢；`offline=True` 時只讀 `data/cache/nol/` 的快取，不連網。"""
    from etl.fetch import Fetcher
    from etl.nol import NolClient

    return NolClient(Fetcher(delay=1.5, offline=offline), CACHE_DIR / "nol")


def analyze(conn: psycopg.Connection, step: str) -> None:
    """匯入階段結束後，對該階段寫入的表執行 ANALYZE（P4-32）。表名都是程式內固定的。"""
    conn.commit()
    for table in ANALYZE_TABLES[step]:
        conn.execute(f"ANALYZE {table}")
    conn.commit()
    print(f"已更新統計資訊（ANALYZE）：{', '.join(ANALYZE_TABLES[step])}")


def _write_json(name: str, data: dict) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / name
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------


def cmd_profile(args: argparse.Namespace) -> None:
    from etl.profile import profile_semester

    nol = _nol()
    report = profile_semester(
        nol.semester_offerings(args.semester), nol.departments(), nol.programs()
    )
    path = _write_json(f"profile_{args.semester}.json", report)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    print(f"已寫入 {path.relative_to(REPO_ROOT)}")


def cmd_courses(args: argparse.Namespace) -> None:
    """完整匯入的學期（D-06：目前學期與前一個學期，藍圖 3.0.7 P4-19），每個學期一個交易。"""
    from etl.courses import FULL_SEMESTERS, load_plan, plan_offerings

    nol = _nol()
    semesters = getattr(args, "semesters", None) or list(FULL_SEMESTERS)
    for semester in semesters:
        offerings = nol.semester_offerings(semester)
        plan = plan_offerings(offerings, nol.departments(), programs=nol.programs())
        with _connect(args) as conn:
            result = load_plan(conn, plan)
            conn.commit()
            analyze(conn, "courses")
        summary = {
            "semester": semester,
            "source_offerings": plan.source_offerings,
            "planned_offerings": len(plan.offerings),
            "excluded": dict(plan.excluded),
            "planned_courses": len(plan.courses),
            "planned_instructors": len(plan.instructors),
            "planned_departments": len(plan.departments),
            "new_departments": result.new_departments,
            "new_courses": result.new_courses,
            "new_course_terms": result.new_terms,
            "new_offerings": result.new_offerings,
            "new_instructors": result.new_instructors,
            "skipped_conflicts": result.skipped_conflicts,
            # 同課同學期課名不同：課程網內部（plan）與資料庫已有的（result），都保留先寫入的課名
            "term_name_conflicts": [
                vars(c) for c in plan.term_name_conflicts + result.term_name_conflicts
            ],
        }
        _write_json(f"courses_{_label(args)}_{semester}.json", summary)
        print(json.dumps(summary, ensure_ascii=False, indent=2))


def cmd_articles(args: argparse.Namespace) -> None:
    from etl.articles import (
        ArticlePipeline,
        append_outcomes,
        known_outcome_urls,
        run,
        summarize_outcomes,
    )
    from etl.fetch import Fetcher
    from etl.gemini import GeminiClient, QuotaExhausted
    from etl.ptt import PttClient

    settings = _settings(args)
    if not settings.gemini_api_key:
        raise SystemExit("缺少 GEMINI_API_KEY")
    nol = _nol()
    gemini = GeminiClient(settings.gemini_api_key, CACHE_DIR / "gemini", model=args.gemini_model)
    since = datetime.fromisoformat(args.since).replace(tzinfo=UTC)
    log = OUTPUT_DIR / f"article_outcomes_{_label(args)}.csv"
    stopped = None
    with _connect(args) as conn:
        pipeline = ArticlePipeline(
            conn,
            nol,
            PttClient(Fetcher(delay=1.5)),
            gemini,
            nol.departments(),
            programs=nol.programs(),
            latest_semester=args.semester,
            known_urls=known_outcome_urls(log),
        )

        def progress(n: int, outcome) -> None:
            append_outcomes(log, [outcome])
            if n % 25 == 0:
                print(f"  {n} 篇：{outcome.outcome}（{outcome.title[:30]}）", flush=True)

        try:
            stats = run(pipeline, since, limit=args.limit, on_progress=progress)
        except QuotaExhausted as exc:
            stats, stopped = None, str(exc)
        analyze(conn, "articles")  # 中途停止時，已提交的文章也要更新統計資訊
    if stats is None:
        raise SystemExit(f"{stopped}；已處理的文章都已提交，明天重跑會從還沒處理的文章繼續。")
    summary = {
        "since": args.since,
        "listed": stats.listed,
        "non_review_posts": stats.non_review,
        "processed_this_run": len(stats.rows),
        "outcomes_this_run": dict(stats.outcomes),
        "gemini_calls": gemini.calls,
        "gemini_model": gemini.model,
        "all_runs": summarize_outcomes(log),
        "outcome_file": str(log.relative_to(REPO_ROOT)),
    }
    _write_json(f"articles_{_label(args)}.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def cmd_synthetic(args: argparse.Namespace) -> None:
    from etl.synthetic import generate

    as_of = datetime.fromisoformat(args.as_of).replace(tzinfo=UTC) if args.as_of else None
    with _connect(args) as conn:
        if as_of is None:
            as_of = conn.execute("SELECT now()").fetchone()[0]
        result = generate(conn, as_of=as_of)
        conn.commit()
        if not result.skipped:
            analyze(conn, "synthetic")
    if result.skipped:
        print("已經有合成資料（syn_ 開頭的使用者），略過。")
        return
    summary = {"as_of": as_of.isoformat(), "rows": dict(result.counts)}
    _write_json(f"synthetic_{_label(args)}.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def cmd_grades(args: argparse.Namespace) -> None:
    """成績表單統計 → GRADE_REPORT（藍圖 3.0.7 P4-17）；要在 synthetic 之後執行。

    `--no-synthetic`（藍圖 3.0.40）：投稿者一律是 system，第一份直接公開、其餘留在 Pending，
    不需要合成使用者。`--cache-only`：課程網的查詢只讀快取。
    """
    from etl.grades import import_grades, read_forms, summary, write_outcomes

    directory = Path(args.grades_dir) if args.grades_dir else GRADES_DIR
    rows = read_forms(directory)
    if not rows:
        raise SystemExit(f"{directory} 沒有成績表單的 CSV")
    nol = _nol(offline=getattr(args, "cache_only", False))
    as_of = datetime.fromisoformat(args.as_of).replace(tzinfo=UTC) if args.as_of else None
    with _connect(args) as conn:
        if as_of is None:
            as_of = conn.execute("SELECT now()").fetchone()[0]
        result = import_grades(
            conn,
            rows,
            by_teacher=nol.teacher_offerings,
            by_course=nol.course_offerings,
            departments=nol.departments(),
            programs=nol.programs(),
            as_of=as_of,
            synthetic=not getattr(args, "no_synthetic", False),
        )
        conn.commit()
        analyze(conn, "grades")
    data = {"as_of": as_of.isoformat(), **summary(result)}
    write_outcomes(OUTPUT_DIR / f"grade_outcomes_{_label(args)}.csv", result)
    _write_json(f"grades_{_label(args)}.json", data)
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_report(args: argparse.Namespace) -> None:
    from etl.report import collect

    with _connect(args) as conn:
        report = collect(conn)
    path = _write_json(f"report_{_label(args)}.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    print(f"已寫入 {path.relative_to(REPO_ROOT)}")


def cmd_annotation_sheet(args: argparse.Namespace) -> None:
    from etl.annotation import write_sheet

    with _connect(args) as conn:
        path = write_sheet(conn, ANNOTATION_DIR)
    print(f"已寫入 {path.relative_to(REPO_ROOT)}")


def cmd_annotation_score(args: argparse.Namespace) -> None:
    from etl.annotation import score

    with _connect(args) as conn:
        report = score(conn, ANNOTATION_DIR / "sheet.csv", [Path(p) for p in args.files])
    path = _write_json(f"annotation_score_{_label(args)}.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"已寫入 {path.relative_to(REPO_ROOT)}")


def cmd_all(args: argparse.Namespace) -> None:
    cmd_courses(args)
    cmd_articles(args)
    cmd_synthetic(args)
    cmd_grades(args)
    cmd_report(args)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="P4 資料建置（ETL）")
    parser.add_argument("--env-file", help="設定檔（預設為專案根目錄的 .env）")
    parser.add_argument("--target", choices=sorted(TARGETS), default="dev")
    parser.add_argument("--schema", help=argparse.SUPPRESS)  # 自動測試用
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, func, **kwargs):
        p = sub.add_parser(name, **kwargs)
        p.set_defaults(func=func)
        return p

    add("profile", cmd_profile).add_argument("--semester", default=DEFAULT_SEMESTER)
    add("courses", cmd_courses).add_argument(
        "--semester",
        dest="semesters",
        action="append",
        help="只匯入這個學期（可重複；預設為完整匯入的 115-1 與 114-2，3.0.7 P4-19）",
    )
    for name, func in (("articles", cmd_articles), ("all", cmd_all)):
        p = add(name, func)
        p.add_argument("--semester", default=DEFAULT_SEMESTER, help="回填時查詢的最新學期")
        p.add_argument("--since", default=DEFAULT_SINCE, help="只處理這天之後的 PTT 文章")
        p.add_argument("--limit", type=int, help="最多處理幾篇（試跑用）")
        p.add_argument("--gemini-model", default=DEFAULT_GEMINI_MODEL)
        p.add_argument("--as-of", help="合成資料的截止時間（預設為資料庫的 now()）")
        if name == "all":
            p.add_argument("--grades-dir", help="成績表單 CSV 的目錄（預設為 data/grades）")
    add("synthetic", cmd_synthetic).add_argument("--as-of")
    p = add("grades", cmd_grades)
    p.add_argument("--as-of", help="截止時間（預設為資料庫的 now()）")
    p.add_argument("--grades-dir", help="成績表單 CSV 的目錄（預設為 data/grades）")
    p.add_argument(
        "--no-synthetic",
        action="store_true",
        help="不產生合成資料：投稿者一律是 system，第一份直接公開、其餘留在 Pending（3.0.40）",
    )
    p.add_argument("--cache-only", action="store_true", help="課程網的查詢只讀快取，不連網")
    add("report", cmd_report)
    add("annotation-sheet", cmd_annotation_sheet)
    add("annotation-score", cmd_annotation_score).add_argument("files", nargs="+")
    args = parser.parse_args(argv)
    args.func(args)
    return 0
