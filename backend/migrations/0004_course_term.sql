-- 0004：P4 資料剖析後的 schema 變更（docs/plan/roadmap.md 3.0.4；docs/spec/data_dictionary.md
-- 11/16 的修訂）。可以重複執行：已經套用過的步驟會被略過或得到相同的結果。
--
--   * P4-3：新增 COURSE_TERM（課程在某學期的當期課名），COURSE_OFFERING 拿掉
--     offering_course_name，改以 (course_code, academic_year, term) 參照 COURSE_TERM。
--     已有的班次先依 (course_code, academic_year, term) 把課名搬到 COURSE_TERM；
--     同課同學期出現不同課名時中止，交由人工處理，不自行挑一個。
--   * P4-4：(course_code, academic_year, term, class_code) 組合唯一（NULLS NOT DISTINCT）。
--   * P4-7：COURSE.credits 的值域改為 ≥ 0。
--   * P4-8：COURSE_OFFERING.schedule_text 放寬為 varchar(100)。

-- ---------------------------------------------------------------------------
-- COURSE_TERM
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS course_term (
    course_code   varchar(10)  NOT NULL,
    academic_year smallint     NOT NULL,
    term          smallint     NOT NULL,
    course_name   varchar(100) NOT NULL,
    CONSTRAINT pk_course_term PRIMARY KEY (course_code, academic_year, term),
    CONSTRAINT fk_course_term_course_code FOREIGN KEY (course_code)
        REFERENCES course (course_code) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT ck_course_term_term CHECK (term IN (1, 2, 3))
);

-- ---------------------------------------------------------------------------
-- 搬移當期課名，拿掉 COURSE_OFFERING.offering_course_name
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'course_offering'
          AND column_name = 'offering_course_name'
    ) THEN
        IF EXISTS (
            SELECT 1
            FROM course_offering
            GROUP BY course_code, academic_year, term
            HAVING count(DISTINCT offering_course_name) > 1
        ) THEN
            RAISE EXCEPTION '同課同學期的班次有不同的當期課名，無法搬到 course_term（R-06）';
        END IF;

        INSERT INTO course_term (course_code, academic_year, term, course_name)
        SELECT DISTINCT course_code, academic_year, term, offering_course_name
        FROM course_offering
        ON CONFLICT (course_code, academic_year, term) DO NOTHING;

        ALTER TABLE course_offering DROP COLUMN offering_course_name;
    END IF;
END
$$;

-- ---------------------------------------------------------------------------
-- COURSE_OFFERING：外鍵改參照 COURSE_TERM、第二組候選鍵、上課時間長度
-- ---------------------------------------------------------------------------
ALTER TABLE course_offering DROP CONSTRAINT IF EXISTS fk_course_offering_course_code;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_course_offering_course_term'
          AND conrelid = 'course_offering'::regclass
    ) THEN
        ALTER TABLE course_offering
            ADD CONSTRAINT fk_course_offering_course_term
            FOREIGN KEY (course_code, academic_year, term)
            REFERENCES course_term (course_code, academic_year, term)
            ON DELETE RESTRICT ON UPDATE CASCADE;
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'uq_course_offering_course_year_term_class'
          AND conrelid = 'course_offering'::regclass
    ) THEN
        ALTER TABLE course_offering
            ADD CONSTRAINT uq_course_offering_course_year_term_class
            UNIQUE NULLS NOT DISTINCT (course_code, academic_year, term, class_code);
    END IF;
END
$$;

ALTER TABLE course_offering ALTER COLUMN schedule_text TYPE varchar(100);

-- 外鍵基本索引：新的外鍵以 course_code 開頭，0001 的 ix_course_offering_course_code 與
-- 上面的 Unique 都涵蓋它；COURSE_TERM.course_code 由主鍵涵蓋。

-- ---------------------------------------------------------------------------
-- COURSE.credits ≥ 0
-- ---------------------------------------------------------------------------
ALTER TABLE course DROP CONSTRAINT IF EXISTS ck_course_credits;
ALTER TABLE course ADD CONSTRAINT ck_course_credits CHECK (credits >= 0);
