-- id: M03
-- feature: 學期、課程、教師對應到班次
-- owner: MC-Chiang-777（T1，簡單）
-- api: API-09
-- rules: BR-08、BR-10、BR-12、BR-35
-- params:
--   academic_year smallint
--   term smallint
--   course_code text NULL
--   instructor_id bigint NULL
--   q text NULL
--   limit int
-- returns:
--   offering_id bigint
--   course_code text
--   course_name text
--   offering_course_name text
--   academic_year smallint
--   term smallint
--   serial_no text
--   class_code text NULL
--   instructor_ids bigint[]
--   instructor_names text[]
-- order: `course_code`、`class_code`（空值在前）、`serial_no`；套用 `limit`
-- performance: MVP p95 < 50 ms
-- requirements:
--   1. 只回傳該學年度與學期、`status = Active`、且所屬課程為 Active 的班次（BR-59：已停開的班次不能選）；`course_code`、`instructor_id`、`q` 有值的條件同時成立（API 保證至少有一個）。
--   2. `q` 比對目前課名或當期課名，部分比對。
--   3. `instructor_id` 有值時，回傳該教師參與授課的班次，但 `instructor_ids`、`instructor_names` 仍列出該班次的全部教師。
--   4. 兩個陣列依 `instructor_id` 排序，位置一一對應。
-- edge cases:
--   合授班次；已整併的班次出現在新課程之下。
-- test points:
--   三種條件各自與組合；合授班次只出現一次且列出所有教師；陣列順序一致。
-- general:
--   另須符合 docs/spec/query_catalog.md 第 1 節的通用要求（共 15 條），例如具名參數、排序完全確定、匿名規則。
-- tests: backend/tests/queries/test_m03.py
-- guide: docs/team/sql_guide.md
-- BEGIN SQL
SELECT
    offering.offering_id,
    offering.course_code::text AS course_code,
    course.course_name::text AS course_name,
    course_term.course_name::text AS offering_course_name,
    offering.academic_year,
    offering.term,
    offering.serial_no::text AS serial_no,
    offering.class_code::text AS class_code,
    COALESCE(teachers.instructor_ids, ARRAY[]::bigint[]) AS instructor_ids,
    COALESCE(teachers.instructor_names, ARRAY[]::text[]) AS instructor_names
FROM course_offering AS offering
JOIN course
    ON course.course_code = offering.course_code
JOIN course_term
    ON course_term.course_code = offering.course_code
    AND course_term.academic_year = offering.academic_year
    AND course_term.term = offering.term
CROSS JOIN LATERAL (
    SELECT
        array_agg(instructor.instructor_id ORDER BY instructor.instructor_id)
            AS instructor_ids,
        array_agg(instructor.instructor_name::text ORDER BY instructor.instructor_id)
            AS instructor_names
    FROM offering_instructor AS assignment
    JOIN instructor
        ON instructor.instructor_id = assignment.instructor_id
    WHERE assignment.offering_id = offering.offering_id
) AS teachers
WHERE offering.academic_year = %(academic_year)s::smallint
    AND offering.term = %(term)s::smallint
    AND offering.status = 'Active'
    AND course.status = 'Active'
    AND (
        %(course_code)s::text IS NULL
        OR offering.course_code = %(course_code)s::text
    )
    AND (
        %(instructor_id)s::bigint IS NULL
        OR EXISTS (
            SELECT 1
            FROM offering_instructor AS assignment
            WHERE assignment.offering_id = offering.offering_id
                AND assignment.instructor_id = %(instructor_id)s::bigint
        )
    )
    AND (
        %(q)s::text IS NULL
        OR strpos(lower(course.course_name), lower(%(q)s::text)) > 0
        OR strpos(lower(course_term.course_name), lower(%(q)s::text)) > 0
    )
ORDER BY
    offering.course_code,
    offering.class_code NULLS FIRST,
    offering.serial_no
LIMIT %(limit)s::int;
-- END SQL
