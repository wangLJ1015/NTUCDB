"""課程資料剖析（藍圖 P4：R-06、`design_rationale.md` 第 11 節、G-17）。

只用課程網抓下來的資料在 Python 中計算，不讀資料庫。結果寫進 `data/etl/profile_<學期>.json`，
摘要抄進 `docs/report/data_provenance.md`。
"""

from __future__ import annotations

from collections import Counter, defaultdict

from etl.courses import CROSS_SCHOOL_PREFIXES, normalize_identifier, plan_offerings
from etl.nol import NolOffering

FIELD_LIMITS = {
    "course_code": 10,
    "course_identifier": 12,
    "serial_no": 10,
    "class_code": 10,
    "course_name": 100,
    "schedule_text": 100,
    "location_text": 50,
}


def _examples(groups: dict, limit: int = 5) -> list:
    return [[str(k), sorted(map(str, v))] for k, v in list(groups.items())[:limit]]


def profile_semester(
    offerings: list[NolOffering],
    departments: dict[str, str],
    programs: dict[str, str] | None = None,
) -> dict:
    total = len(offerings)
    names = defaultdict(set)
    for o in offerings:
        names[(o.course_code, o.semester)].add(o.course_name)
    r06 = {k: v for k, v in names.items() if len(v) > 1}

    classes = defaultdict(list)
    for o in offerings:
        classes[(o.course_code, o.semester, o.class_code)].append(o.serial_no)
    key_violations = {k: v for k, v in classes.items() if len(v) > 1}

    local = [o for o in offerings if not o.course_identifier.startswith(CROSS_SCHOOL_PREFIXES)]
    raw_c2i, c2i, i2c = defaultdict(set), defaultdict(set), defaultdict(set)
    for o in local:
        raw_c2i[o.course_code].add(o.course_identifier)
        ident = normalize_identifier(o.course_identifier)
        c2i[o.course_code].add(ident)
        i2c[ident].add(o.course_code)

    lengths = {}
    for name, limit in FIELD_LIMITS.items():
        values = [getattr(o, name) or "" for o in offerings]
        lengths[name] = {
            "limit": limit,
            "max": max(map(len, values)) if values else 0,
            "over": sum(len(v) > limit for v in values),
        }
    teacher_names = [t.name for o in offerings for t in o.teachers]
    lengths["instructor_name"] = {
        "limit": 50,
        "max": max(map(len, teacher_names)) if teacher_names else 0,
        "over": sum(len(n) > 50 for n in teacher_names),
    }

    plan = plan_offerings(offerings, departments, programs=programs)
    summary = {
        "source_offerings": total,
        "course_codes": len({o.course_code for o in offerings}),
        "r06_counterexamples": len(r06),
        "candidate_key_counterexamples": len(key_violations),
        "code_to_identifier_multi_raw": sum(len(v) > 1 for v in raw_c2i.values()),
        "code_to_identifier_multi_after_normalize": sum(len(v) > 1 for v in c2i.values()),
        "identifier_to_code_multi_after_normalize": sum(len(v) > 1 for v in i2c.values()),
        "credits": dict(Counter(o.credits_text for o in offerings).most_common()),
        "no_teacher": sum(1 for o in offerings if not o.teachers),
        "shared_teacher_id_offerings": sum(
            1 for o in offerings if any(t.source_id == "000001" for t in o.teachers)
        ),
        "planned_offerings": len(plan.offerings),
        "planned_courses": len(plan.courses),
        "planned_instructors": len(plan.instructors),
        "excluded": dict(plan.excluded),
    }
    return {
        "summary": summary,
        "lengths": lengths,
        "r06_examples": _examples(r06),
        "candidate_key_examples": _examples(key_violations),
    }
