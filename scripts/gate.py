#!/usr/bin/env python3
"""階段關卡（docs/plan/roadmap.md 5.4 節）。

用法（在專案根目錄）：

    python scripts/gate.py P1            # 結果寫到 .gate/P1.json，通過時結束碼為 0

每個階段都檢查：

1. tests          該階段的測試全部通過，沒有被跳過的測試；前端可建置。
2. query-boundary backend/app/ 中沒有允許清單以外的 SELECT 或 MongoDB 讀取（H-03）。
3. query-files    未填的查詢檔仍為空；已填的查詢檔沒有被 agent 修改（H-01）。
4. no-orm         沒有 ORM 或 query builder（H-02）。
5. spec-lock      docs/spec/、docs/plan/、docs/roles/、AGENTS.md、CONTRIBUTING.md、
                  scripts/gate.py 沒有被實作者更動（H-04）。
6. secrets        沒有連線字串、API key 等機密被提交（H-05）。
7. isolation      檢查者的隔離設定仍符合藍圖 5.2 節。
8. artifacts      該階段要求的產出存在。

本檔只用標準函式庫，任何 Python 3.12 都能執行；測試透過 `uv run --project backend`
在後端的虛擬環境中執行。本檔建立後受 H-04 保護，修改需經 wangLJ1015 同意。
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

APP_DIR = "backend/app"
QUERIES_DIR = "backend/app/sql/queries"
ALLOWLIST_SPEC = "docs/spec/transactions.md"

# H-04：實作者不得更動的路徑。以 "/" 結尾者為目錄。
LOCKED_PATHS = (
    "docs/spec/",
    "docs/plan/",
    "docs/roles/",
    "AGENTS.md",
    "CONTRIBUTING.md",
    "scripts/gate.py",
)

# 分支前綴（AGENTS.md「Git」）。規格鎖定只對這些以外的分支生效：
# 文件與審查分支的規格修改由 wangLJ1015 在 PR 上核准。
UNLOCKED_BRANCH_PREFIXES = ("docs/", "review/")
UNLOCKED_BRANCHES = ("main",)
# 組員撰寫查詢的分支：可以修改查詢檔中 BEGIN／END 之間的內容。
MEMBER_QUERY_BRANCH_PREFIX = "sql/"

# 各階段要求存在的產出（藍圖第 6 節、docs/plan/tasks.md）。
PHASE_ARTIFACTS: dict[str, tuple[str, ...]] = {
    "P1": (
        ".env.example",
        ".gitignore",
        "backend/pyproject.toml",
        "frontend/package.json",
        "data",
        ".github/workflows/ci.yml",
        "docs/reviews/P1-spike.md",
    ),
    "P2": ("backend/migrations",),
    "P3": ("docs/team/sql_guide.md",),
    "P4": ("docs/report/data_provenance.md",),
}

# 待完成（xfail）的測試只允許出現在這些階段的查詢測試中：P3 建立空白查詢檔，
# P9 整合組員查詢後不得再有待完成的測試。
PENDING_ALLOWED_PHASES = {"P3", "P4", "P5", "P6", "P7", "P8"}
PENDING_ALLOWED_CLASS_PART = "tests.queries."
E2E_FROM_PHASE = 8

ORM_MODULES = {
    "sqlalchemy",
    "sqlmodel",
    "peewee",
    "tortoise",
    "pony",
    "django",
    "piccolo",
    "ormar",
    "pypika",
    "sqlbuilder",
    "databases",
    "mongoengine",
    "beanie",
    "odmantic",
    "umongo",
}
ORM_PACKAGES = ORM_MODULES | {"tortoise-orm", "flask-sqlalchemy", "django-orm"}

MONGO_READ_METHODS = {
    "find",
    "find_one",
    "find_one_and_delete",
    "find_one_and_replace",
    "find_one_and_update",
    "find_raw_batches",
    "aggregate",
    "aggregate_raw_batches",
    "count_documents",
    "estimated_document_count",
    "distinct",
    "watch",
}
# `command()` 可以執行任意讀取，只允許健康檢查的 ping（AL-17）。
MONGO_COMMAND_ALLOWED = {"ping"}
# AL-23：執行 MongoDB 查詢檔的唯一呼叫點（transactions.md 第 4 節、藍圖 3.0.21 P9-1）。
# `.aggregate()` 只有在這個檔案、第一個參數直接是 `render_pipeline(...)` 的呼叫，
# 而且整個 backend/app/ 恰好只有一處時才放行。
MONGO_RUNNER_FILE = "backend/app/queries/mongo.py"
MONGO_RUNNER_AL = "AL-23"

SELECT_RE = re.compile(r"\bselect\b", re.IGNORECASE)
AL_TAG_RE = re.compile(r"\bAL-(\d{2})\b")
AL_ROW_RE = re.compile(r"^\|\s*AL-(\d{2})\s*\|", re.MULTILINE)
MARKER_RE = re.compile(r"^\s*(?:--|//|#)\s*(BEGIN|END)\s+(SQL|MONGO)\s*$")
COMMENT_PREFIXES = ("--", "//", "#")
QUERY_DIR_IGNORED = {"README.md", "__init__.py", ".gitkeep"}

SKIP_DIR_NAMES = {".git", ".venv", "node_modules", "__pycache__", "dist", ".gate"}
MAX_SCAN_BYTES = 2_000_000


@dataclass
class Check:
    id: str
    name: str
    status: str = "pass"  # pass | fail | n/a
    problems: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)

    def fail(self, message: str) -> None:
        self.status = "fail"
        self.problems.append(message)

    def note(self, message: str) -> None:
        self.info.append(message)

    def not_applicable(self, reason: str) -> None:
        self.status = "n/a"
        self.info.append(reason)

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status,
            "problems": self.problems,
            "info": self.info,
        }


# --------------------------------------------------------------------------
# 共用工具
# --------------------------------------------------------------------------


def read_text(path: Path) -> str | None:
    """讀取文字檔；二進位檔、過大或無法以 UTF-8 解碼的檔案回傳 None。"""
    try:
        if path.stat().st_size > MAX_SCAN_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in data:
        return None
    try:
        # Windows 的 checkout 可能是 CRLF，統一成 LF 再檢查。
        return data.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None


def walk_files(base: Path) -> Iterable[Path]:
    if not base.exists():
        return
    for path in sorted(base.rglob("*")):
        if path.is_file() and not (set(path.relative_to(base).parts) & SKIP_DIR_NAMES):
            yield path


def rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def phase_number(phase: str) -> int:
    return int(phase[1:])


# --------------------------------------------------------------------------
# 2. 查詢邊界（H-03）
# --------------------------------------------------------------------------


def load_allowlist(root: Path) -> set[str]:
    """允許清單的編號以規格為準：docs/spec/transactions.md 第 4 節表格中的 AL-xx。"""
    text = read_text(root / ALLOWLIST_SPEC)
    if text is None:
        return set()
    return {f"AL-{num}" for num in AL_ROW_RE.findall(text)}


def _string_literals(tree: ast.AST) -> Iterable[tuple[int, str]]:
    """列出程式中的每個字串常值；f-string 取其常值部分相接。"""
    inside_fstring: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            parts = []
            for value in node.values:
                inside_fstring.add(id(value))
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    parts.append(value.value)
                else:
                    parts.append(" ")
            yield node.lineno, "".join(parts)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in inside_fstring
        ):
            yield node.lineno, node.value


def _judge_select(text: str, allowlist: set[str]) -> tuple[bool, str]:
    """含 SELECT 的字串必須標註規格允許清單中的編號（例如 `-- AL-02`）。"""
    tags = {f"AL-{num}" for num in AL_TAG_RE.findall(text)}
    if not tags:
        return False, "含 SELECT 但沒有標註允許清單編號（AL-xx）"
    unknown = sorted(tags - allowlist)
    if unknown:
        return False, f"標註的 {'、'.join(unknown)} 不在 {ALLOWLIST_SPEC} 第 4 節的允許清單中"
    return True, "、".join(sorted(tags))


def _is_render_pipeline_call(node: ast.expr | None) -> bool:
    """`render_pipeline(...)` 的呼叫本身（不經由變數）。"""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "render_pipeline"
    )


def check_query_boundary(root: Path) -> Check:
    check = Check("query-boundary", "查詢邊界：允許清單以外沒有 SELECT 或 MongoDB 讀取（H-03）")
    app_dir = root / APP_DIR
    if not app_dir.exists():
        check.not_applicable(f"{APP_DIR}/ 不存在")
        return check
    allowlist = load_allowlist(root)
    if not allowlist:
        check.fail(f"讀不到允許清單：{ALLOWLIST_SPEC} 中找不到任何 AL-xx")
    queries_dir = root / QUERIES_DIR
    # AL-23 的候選呼叫：（位置, 是否符合放行條件）。全部看完後才知道是不是恰好一處。
    aggregate_calls: list[tuple[str, bool]] = []

    for path in walk_files(app_dir):
        if queries_dir in path.parents:
            continue  # 查詢檔由 query-files 檢查
        text = read_text(path)
        if text is None:
            continue
        name = rel(path, root)
        if path.suffix == ".py":
            try:
                tree = ast.parse(text, filename=name)
            except SyntaxError as exc:
                check.fail(f"{name}:{exc.lineno}: 無法解析 Python 語法，無法檢查")
                continue
            for lineno, literal in _string_literals(tree):
                if not SELECT_RE.search(literal):
                    continue
                ok, detail = _judge_select(literal, allowlist)
                if ok:
                    check.note(f"{name}:{lineno}: 允許清單 {detail}")
                else:
                    check.fail(f"{name}:{lineno}: {detail}")
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                    continue
                attr = node.func.attr
                if attr == "aggregate":
                    first = node.args[0] if node.args else None
                    eligible = name == MONGO_RUNNER_FILE and _is_render_pipeline_call(first)
                    aggregate_calls.append((f"{name}:{node.lineno}", eligible))
                elif attr in MONGO_READ_METHODS:
                    check.fail(
                        f"{name}:{node.lineno}: 呼叫 .{attr}()，視為 MongoDB 讀取；"
                        f"讀取只能寫在 {QUERIES_DIR}/（字串搜尋請改用 in 或 index）"
                    )
                elif attr == "command":
                    first = node.args[0] if node.args else None
                    if not (
                        isinstance(first, ast.Constant) and first.value in MONGO_COMMAND_ALLOWED
                    ):
                        check.fail(
                            f"{name}:{node.lineno}: .command() 只允許健康檢查的 ping（AL-17）"
                        )
                    else:
                        check.note(f"{name}:{node.lineno}: 允許清單 AL-17（MongoDB ping）")
        else:
            offset = 0
            for statement in text.split(";"):
                lineno = text.count("\n", 0, offset) + 1
                offset += len(statement) + 1
                if not SELECT_RE.search(statement):
                    continue
                ok, detail = _judge_select(statement, allowlist)
                if ok:
                    check.note(f"{name}:{lineno}: 允許清單 {detail}")
                else:
                    check.fail(f"{name}:{lineno}: {detail}")

    _judge_aggregate_calls(check, aggregate_calls, allowlist)
    return check


def _judge_aggregate_calls(
    check: Check, calls: list[tuple[str, bool]], allowlist: set[str]
) -> None:
    """AL-23：`.aggregate()` 只在三個條件同時成立時放行，其他一律視為 MongoDB 讀取。"""
    only_one = len(calls) == 1
    for where, eligible in calls:
        if eligible and only_one and MONGO_RUNNER_AL in allowlist:
            check.note(f"{where}: 允許清單 {MONGO_RUNNER_AL}（執行 MongoDB 查詢檔）")
            continue
        if not eligible:
            reason = (
                f"只有 {MONGO_RUNNER_FILE} 中第一個參數直接是 render_pipeline(...) 的呼叫"
                f"可以放行（{MONGO_RUNNER_AL}）"
            )
        elif not only_one:
            reason = f"backend/app/ 中有 {len(calls)} 處 .aggregate()，{MONGO_RUNNER_AL} 只允許一處"
        else:
            reason = f"{MONGO_RUNNER_AL} 不在 {ALLOWLIST_SPEC} 第 4 節的允許清單中"
        check.fail(f"{where}: 呼叫 .aggregate()，視為 MongoDB 讀取；{reason}")


# --------------------------------------------------------------------------
# 3. 查詢檔（H-01）
# --------------------------------------------------------------------------


@dataclass
class QueryFile:
    bodies: list[str]  # 每一組 BEGIN／END 之間的內容
    outside: list[tuple[int, str]]  # 標記以外的行
    error: str | None = None

    @property
    def is_blank(self) -> bool:
        return all(not body.strip() for body in self.bodies)


def parse_query_file(text: str) -> QueryFile:
    bodies: list[str] = []
    outside: list[tuple[int, str]] = []
    current: list[str] | None = None
    for lineno, line in enumerate(text.splitlines(), start=1):
        marker = MARKER_RE.match(line)
        if marker:
            if marker.group(1) == "BEGIN":
                if current is not None:
                    return QueryFile(
                        bodies, outside, f"第 {lineno} 行：BEGIN 出現在另一個 BEGIN 之內"
                    )
                current = []
            else:
                if current is None:
                    return QueryFile(bodies, outside, f"第 {lineno} 行：END 之前沒有 BEGIN")
                bodies.append("\n".join(current))
                current = None
        elif current is not None:
            current.append(line.rstrip())
        else:
            outside.append((lineno, line))
    if current is not None:
        return QueryFile(bodies, outside, "BEGIN 之後沒有 END")
    if not bodies:
        return QueryFile(bodies, outside, "找不到 BEGIN／END 標記")
    return QueryFile(bodies, outside)


def check_query_files(
    root: Path,
    *,
    member_branch: bool,
    base_files: dict[str, str] | None,
) -> Check:
    """`base_files`：基準 commit 中查詢目錄的檔案內容；None 表示沒有基準可比。"""
    check = Check("query-files", "查詢檔：未填的仍為空，已填的未被 agent 修改（H-01）")
    queries_dir = root / QUERIES_DIR
    current: dict[str, QueryFile] = {}
    for path in walk_files(queries_dir) if queries_dir.exists() else []:
        if path.name in QUERY_DIR_IGNORED:
            continue
        name = rel(path, root)
        text = read_text(path)
        if text is None:
            check.fail(f"{name}: 不是 UTF-8 文字檔")
            continue
        parsed = parse_query_file(text)
        current[name] = parsed
        if parsed.error:
            check.fail(f"{name}: {parsed.error}")
            continue
        if path.suffix == ".sql":
            for lineno, line in parsed.outside:
                stripped = line.strip()
                if stripped and not stripped.startswith("--"):
                    check.fail(f"{name}:{lineno}: BEGIN／END 以外只能是註解")
    check.note(f"查詢檔 {len(current)} 個，其中空白 {sum(q.is_blank for q in current.values())} 個")

    if member_branch:
        check.note("組員的查詢分支（sql/…）：不比對 BEGIN／END 之間的內容")
        return check
    if base_files is None:
        if current:
            check.fail("沒有可比對的基準 commit，無法確認查詢檔未被修改")
        return check

    base: dict[str, QueryFile] = {
        name: parse_query_file(text)
        for name, text in base_files.items()
        if Path(name).name not in QUERY_DIR_IGNORED
    }
    for name, parsed in current.items():
        if parsed.error:
            continue
        before = base.get(name)
        if before is None or before.error:
            if not parsed.is_blank:
                check.fail(f"{name}: 新建立的查詢檔在 BEGIN／END 之間已有內容（H-01）")
        elif before.bodies != parsed.bodies:
            check.fail(f"{name}: BEGIN／END 之間的內容與基準不同（H-01）")
    for name, before in base.items():
        if name not in current and not before.error and not before.is_blank:
            check.fail(f"{name}: 已填的查詢檔被刪除或改名")
    return check


# --------------------------------------------------------------------------
# 4. ORM（H-02）
# --------------------------------------------------------------------------


def check_no_orm(root: Path) -> Check:
    check = Check("no-orm", "沒有 ORM 或 query builder（H-02）")
    for directory in ("backend", "scripts"):
        for path in walk_files(root / directory):
            if path.suffix != ".py":
                continue
            text = read_text(path)
            if text is None:
                continue
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                modules: list[str] = []
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module]
                for module in modules:
                    if module.split(".")[0] in ORM_MODULES:
                        check.fail(f"{rel(path, root)}:{node.lineno}: 匯入 {module}")
    pyproject = read_text(root / "backend" / "pyproject.toml")
    if pyproject:
        for lineno, line in enumerate(pyproject.splitlines(), start=1):
            match = re.match(r"""\s*["']([A-Za-z0-9_.\-]+)""", line)
            if match and match.group(1).lower() in ORM_PACKAGES:
                check.fail(f"backend/pyproject.toml:{lineno}: 相依套件 {match.group(1)}")
    return check


# --------------------------------------------------------------------------
# 5. 規格鎖定（H-04）
# --------------------------------------------------------------------------


def is_locked(path: str) -> bool:
    return any(
        path.startswith(locked) if locked.endswith("/") else path == locked
        for locked in LOCKED_PATHS
    )


def check_spec_lock(
    *,
    phase: str,
    branch: str | None,
    changed: list[str] | None,
    gate_in_base: bool,
) -> Check:
    """`changed`：基準到目前工作目錄之間更動的檔案（含未提交）；None 表示無法取得。"""
    check = Check("spec-lock", "規格鎖定：規格、計畫、角色檔與關卡腳本未被更動（H-04）")
    if branch and (branch in UNLOCKED_BRANCHES or branch.startswith(UNLOCKED_BRANCH_PREFIXES)):
        check.not_applicable(f"分支 {branch} 不是實作或查詢分支；規格修改由 wangLJ1015 在 PR 核准")
        return check
    if changed is None:
        check.fail("無法取得與基準 commit 的差異（找不到 origin/main 或 main）")
        return check
    for path in sorted(set(changed)):
        if not is_locked(path):
            continue
        if path == "scripts/gate.py" and phase == "P1" and not gate_in_base:
            check.note("scripts/gate.py 在 P1 建立（docs/roles/implementer.md 的例外）")
            continue
        check.fail(f"{path}: 受 H-04 保護，不得更動")
    return check


# --------------------------------------------------------------------------
# 6. 機密（H-05）
# --------------------------------------------------------------------------

URL_CREDENTIAL_RE = re.compile(
    r"\b(postgres(?:ql)?|mongodb(?:\+srv)?|mysql|redis|amqps?)://([^\s:/@\"'<>]+):([^\s@\"']+)@"
)
TOKEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Neon 密碼", re.compile(r"\bnpg_[A-Za-z0-9]{12,}\b")),
    ("私鑰", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghs|ghu)_[A-Za-z0-9]{36}\b|\bgithub_pat_\w{40,}")),
    ("API secret key", re.compile(r"\bsk-[A-Za-z0-9_\-]{24,}\b")),
)
ENV_ASSIGN_RE = re.compile(
    r"^\s*(?:export\s+)?(\w*(?:PASSWORD|SECRET|API_KEY|TOKEN)\w*)\s*=\s*(\S.*)$", re.IGNORECASE
)
PLACEHOLDER_WORDS = {
    "password",
    "passwd",
    "pass",
    "pwd",
    "secret",
    "changeme",
    "example",
    "postgres",
    "user",
    "test",
}


def is_placeholder(value: str) -> bool:
    value = value.strip().strip("\"'")
    if not value or any(ch in value for ch in "<>${}*"):
        return True
    lowered = value.lower()
    return lowered in PLACEHOLDER_WORDS or set(lowered) <= {"x"} or set(lowered) <= {"."}


def is_env_file(path: str) -> bool:
    name = Path(path).name
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


def scan_secrets(path: str, text: str) -> list[str]:
    """回傳問題描述；不包含機密本身。"""
    problems: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for match in URL_CREDENTIAL_RE.finditer(line):
            if not is_placeholder(match.group(3)):
                problems.append(f"{path}:{lineno}: {match.group(1)} 連線字串含密碼")
        for label, pattern in TOKEN_PATTERNS:
            if pattern.search(line):
                problems.append(f"{path}:{lineno}: 疑似{label}")
        if is_env_file(path):
            assign = ENV_ASSIGN_RE.match(line)
            if assign and not is_placeholder(assign.group(2)):
                problems.append(f"{path}:{lineno}: {assign.group(1)} 已填入值")
    return problems


def check_secrets(root: Path, files: Iterable[str]) -> Check:
    """`files`：進版控或即將進版控的檔案（tracked 與未被忽略的 untracked）。"""
    check = Check("secrets", "沒有機密被提交（H-05）")
    count = 0
    for name in sorted(set(files)):
        base_name = Path(name).name
        if (base_name == ".env" or base_name.startswith(".env.")) and base_name != ".env.example":
            check.fail(f"{name}: 環境設定檔不得進版控，只能提交 .env.example")
            continue
        text = read_text(root / name)
        if text is None:
            continue
        count += 1
        for problem in scan_secrets(name, text):
            check.fail(problem)
    check.note(f"掃描 {count} 個文字檔")
    return check


# --------------------------------------------------------------------------
# 7. 隔離設定（藍圖 5.2 節）
# --------------------------------------------------------------------------

CHECKER_DEFINITION = ".claude/agents/phase-checker.md"
CHECKER_TOOLS = {"Read", "Grep", "Glob"}
SESSION_LOG_DENY = "Read(~/.claude/projects/**/*.jsonl)"


def check_isolation(root: Path) -> Check:
    check = Check("isolation", "檢查者的隔離設定（藍圖 5.2 節）")
    definition = read_text(root / CHECKER_DEFINITION)
    if definition is None:
        check.fail(f"{CHECKER_DEFINITION} 不存在")
    else:
        front = re.match(r"^---\n(.*?)\n---", definition, re.DOTALL)
        tools_line = re.search(r"^tools:\s*(.+)$", front.group(1), re.MULTILINE) if front else None
        if not tools_line:
            check.fail(f"{CHECKER_DEFINITION}: 沒有以 tools 白名單限制工具")
        else:
            tools = {tool.strip() for tool in tools_line.group(1).split(",") if tool.strip()}
            if tools != CHECKER_TOOLS:
                check.fail(
                    f"{CHECKER_DEFINITION}: 工具應只有 Read、Grep、Glob，實際為 "
                    + "、".join(sorted(tools))
                )
    settings_text = read_text(root / ".claude" / "settings.json")
    try:
        settings = json.loads(settings_text) if settings_text else {}
    except json.JSONDecodeError:
        settings = {}
        check.fail(".claude/settings.json: 不是合法的 JSON")
    deny = settings.get("permissions", {}).get("deny", [])
    if SESSION_LOG_DENY not in deny:
        check.fail(f".claude/settings.json: permissions.deny 缺少 {SESSION_LOG_DENY}")
    return check


# --------------------------------------------------------------------------
# 8. 階段產出
# --------------------------------------------------------------------------


def check_artifacts(root: Path, phase: str) -> Check:
    check = Check("artifacts", f"{phase} 要求的產出存在")
    required = PHASE_ARTIFACTS.get(phase, ())
    if not required:
        check.not_applicable("本階段沒有登記固定的產出路徑")
        return check
    for name in required:
        if not (root / name).exists():
            check.fail(f"{name}: 不存在")
    return check


# --------------------------------------------------------------------------
# 1. 測試與建置
# --------------------------------------------------------------------------


def evaluate_junit(xml_text: str, phase: str) -> tuple[list[str], list[str]]:
    """讀 pytest 的 JUnit XML，回傳（問題, 說明）。"""
    problems: list[str] = []
    info: list[str] = []
    try:
        tree = ET.fromstring(xml_text)
    except ET.ParseError:
        return ["無法解析測試結果（JUnit XML）"], info
    total = passed = 0
    pending: list[str] = []
    for case in tree.iter("testcase"):
        total += 1
        label = f"{case.get('classname', '')}::{case.get('name', '')}"
        if case.find("failure") is not None:
            problems.append(f"測試失敗：{label}")
        elif case.find("error") is not None:
            problems.append(f"測試錯誤：{label}")
        elif (skipped := case.find("skipped")) is not None:
            if skipped.get("type") == "pytest.xfail":
                pending.append(label)
            else:
                problems.append(f"測試被跳過：{label}")
        else:
            passed += 1
    if total == 0:
        problems.append("沒有執行任何測試")
    for label in pending:
        if phase not in PENDING_ALLOWED_PHASES:
            problems.append(f"{phase} 不允許待完成（xfail）的測試：{label}")
        elif PENDING_ALLOWED_CLASS_PART not in label:
            problems.append(f"只有查詢測試（backend/tests/queries/）可以標為待完成：{label}")
    info.append(f"測試 {total} 個：通過 {passed}、待完成 {len(pending)}")
    return problems, info


# 整套測試含 P5 的併行測試，連 Neon、Atlas 的延遲較高時會超過 30 分鐘；P8、P9 還會再增加。
TEST_TIMEOUT_SECONDS = 3600


def _run(cmd: list[str], cwd: Path, timeout: int = TEST_TIMEOUT_SECONDS) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError:
        return 127, f"找不到指令：{cmd[0]}"
    except subprocess.TimeoutExpired:
        return 124, f"逾時（{timeout} 秒）：{' '.join(cmd)}"
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _tail(output: str, lines: int = 30) -> str:
    return "\n".join(output.strip().splitlines()[-lines:])


def check_tests(root: Path, phase: str) -> Check:
    check = Check("tests", "測試全部通過、沒有被跳過；前端可建置")
    test_dirs = [d for d in ("backend/tests", "scripts/tests") if (root / d).is_dir()]
    if not test_dirs:
        check.fail("找不到 backend/tests 或 scripts/tests")
    else:
        uv = shutil.which("uv")
        if uv is None:
            check.fail("找不到 uv，無法執行後端測試（安裝方式見 README.md）")
        else:
            with tempfile.TemporaryDirectory() as tmp:
                report = Path(tmp) / "junit.xml"
                cmd = [uv, "run", "--project", "backend", "python", "-m", "pytest", *test_dirs]
                cmd += ["-q", "-p", "no:cacheprovider", f"--junitxml={report}"]
                code, output = _run(cmd, root)
                if report.exists():
                    problems, info = evaluate_junit(report.read_text(encoding="utf-8"), phase)
                    check.info.extend(info)
                    for problem in problems:
                        check.fail(problem)
                    if code != 0 and not problems:
                        check.fail(f"pytest 結束碼 {code}")
                else:
                    check.fail(f"pytest 沒有產生結果（結束碼 {code}）")
                if check.status == "fail":
                    check.note("pytest 輸出（結尾）：\n" + _tail(output))

    frontend = root / "frontend"
    package_text = read_text(frontend / "package.json")
    if package_text is None:
        check.fail("frontend/package.json 不存在")
        return check
    scripts = json.loads(package_text).get("scripts", {})
    npm = shutil.which("npm")
    if npm is None:
        check.fail("找不到 npm，無法建置前端")
        return check
    steps: list[tuple[str, list[str]]] = []
    if not (frontend / "node_modules").is_dir():
        steps.append(("npm ci", [npm, "ci"]))
    steps.append(("前端建置", [npm, "run", "build"]))
    if "test" in scripts:
        steps.append(("前端測試", [npm, "test"]))
    if "test:e2e" in scripts and phase_number(phase) >= E2E_FROM_PHASE:
        steps.append(("端對端測試", [npm, "run", "test:e2e"]))
    for label, cmd in steps:
        code, output = _run(cmd, frontend)
        if code != 0:
            check.fail(f"{label}失敗（結束碼 {code}）")
            check.note(f"{label}輸出（結尾）：\n" + _tail(output))
            break
        check.note(f"{label}：通過")
    return check


# --------------------------------------------------------------------------
# git
# --------------------------------------------------------------------------


def git(root: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=false", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        return None
    return proc.stdout if proc.returncode == 0 else None


def current_branch(root: Path) -> str | None:
    """PR 的 CI 以 GITHUB_HEAD_REF 為準；detached HEAD 時回傳 None（視為需要鎖定）。"""
    head_ref = os.environ.get("GITHUB_HEAD_REF")
    if head_ref:
        return head_ref
    name = (git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    return name if name and name != "HEAD" else None


def base_commit(root: Path) -> str | None:
    for ref in ("origin/main", "main"):
        out = git(root, "merge-base", "HEAD", ref)
        if out and out.strip():
            return out.strip()
    return None


def changed_files(root: Path, base: str) -> list[str] | None:
    committed = git(root, "diff", "--name-only", "--no-renames", base, "HEAD")
    status = git(root, "status", "--porcelain", "--no-renames", "--untracked-files=all")
    if committed is None or status is None:
        return None
    files = [line for line in committed.splitlines() if line]
    files += [line[3:].strip().strip('"') for line in status.splitlines() if len(line) > 3]
    return files


def versioned_files(root: Path) -> list[str]:
    out = git(root, "ls-files", "--cached", "--others", "--exclude-standard") or ""
    return [line for line in out.splitlines() if line]


def base_query_files(root: Path, base: str) -> dict[str, str]:
    listing = git(root, "ls-tree", "-r", "--name-only", base, "--", QUERIES_DIR) or ""
    files: dict[str, str] = {}
    for name in listing.splitlines():
        content = git(root, "show", f"{base}:{name}")
        if content is not None:
            files[name] = content
    return files


# --------------------------------------------------------------------------
# 主程式
# --------------------------------------------------------------------------


def run_gate(
    root: Path, phase: str, *, run_tests: Callable[[Path, str], Check] = check_tests
) -> dict:
    branch = current_branch(root)
    base = base_commit(root)
    head = (git(root, "rev-parse", "HEAD") or "").strip() or None
    dirty = bool((git(root, "status", "--porcelain") or "").strip())
    member_branch = bool(branch and branch.startswith(MEMBER_QUERY_BRANCH_PREFIX))
    gate_in_base = bool(base and git(root, "cat-file", "-e", f"{base}:scripts/gate.py") is not None)

    checks = [
        run_tests(root, phase),
        check_query_boundary(root),
        check_query_files(
            root,
            member_branch=member_branch,
            base_files=base_query_files(root, base) if base else None,
        ),
        check_no_orm(root),
        check_spec_lock(
            phase=phase,
            branch=branch,
            changed=changed_files(root, base) if base else None,
            gate_in_base=gate_in_base,
        ),
        check_secrets(root, versioned_files(root)),
        check_isolation(root),
        check_artifacts(root, phase),
    ]
    return {
        "phase": phase,
        "passed": all(check.status != "fail" for check in checks),
        "commit": head,
        "branch": branch,
        "base": base,
        "uncommitted_changes": dirty,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "checks": [check.as_dict() for check in checks],
    }


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="階段關卡（docs/plan/roadmap.md 5.4 節）")
    parser.add_argument("phase", help="階段代號，例如 P1")
    parser.add_argument("--output", help="結果 JSON 的路徑，預設 .gate/<階段>.json")
    args = parser.parse_args(argv)
    phase = args.phase.upper()
    if not re.fullmatch(r"P(?:[0-9]|1[0-2])", phase):
        parser.error("階段代號必須是 P0～P12")

    result = run_gate(REPO_ROOT, phase)
    output = Path(args.output) if args.output else REPO_ROOT / ".gate" / f"{phase}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    marks = {"pass": "PASS", "fail": "FAIL", "n/a": "N/A "}
    print(f"關卡 {phase}　commit {result['commit']}　分支 {result['branch'] or '(detached)'}")
    if result["uncommitted_changes"]:
        print("注意：工作目錄有未提交的更動，結果不只反映該 commit。")
    for check in result["checks"]:
        print(f"[{marks[check['status']]}] {check['id']}: {check['name']}")
        for problem in check["problems"]:
            print(f"       - {problem}")
        if check["status"] != "pass":
            for line in check["info"]:
                print("       " + line.replace("\n", "\n       "))
    print(f"結果：{'通過' if result['passed'] else '不通過'}（{output}）")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
