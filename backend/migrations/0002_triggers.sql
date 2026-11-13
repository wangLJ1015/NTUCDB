-- 0002：G 系列的 trigger（docs/spec/data_dictionary.md 中 COURSE、REMARK、EXTERNAL_REVIEW 的註）。
--   G-01  REMARK 互斥且完全特化（提交時檢查）      SQLSTATE NT001
--   G-10  同文章同班次的站外評價唯一（BR-54）      SQLSTATE 23505（unique_violation）
--   G-12  課程併入不可成環                          SQLSTATE NT012
-- 錯誤碼與 HTTP 的對應見 docs/spec/transactions.md 1.1。
--
-- 函式用 CREATE OR REPLACE，trigger 先 DROP IF EXISTS 再建立，所以本檔可以重複執行。
-- 函式內的表名不加 schema，依連線的 search_path 解析。

-- ---------------------------------------------------------------------------
-- G-01　互斥且完全特化：每一列 REMARK 在 INTERNAL_REVIEW 與 EXTERNAL_REVIEW 中恰好有一列。
-- 以 DEFERRABLE INITIALLY DEFERRED 的 constraint trigger 在提交時檢查。
-- 檢查前先鎖住該 REMARK 列（FOR NO KEY UPDATE）：兩個交易若同時替同一份評價各加一個
-- 子類別列，後提交的一方會等前一方提交，再以新的 snapshot 看到兩列而失敗。
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION remark_assert_one_subclass(p_remark_id bigint)
RETURNS void
LANGUAGE plpgsql
AS $$
DECLARE
    v_internal integer;
    v_external integer;
BEGIN
    PERFORM 1 FROM remark WHERE remark_id = p_remark_id FOR NO KEY UPDATE;
    IF NOT FOUND THEN
        -- 這份評價已不存在（例如子類別列是隨 REMARK 一起被刪除），沒有要檢查的對象。
        RETURN;
    END IF;

    SELECT count(*) INTO v_internal FROM internal_review WHERE remark_id = p_remark_id;
    SELECT count(*) INTO v_external FROM external_review WHERE remark_id = p_remark_id;

    IF v_internal + v_external <> 1 THEN
        RAISE EXCEPTION
            'remark % 必須恰好屬於一個子類別（internal_review % 列、external_review % 列）',
            p_remark_id, v_internal, v_external
            USING ERRCODE = 'NT001', TABLE = 'remark', CONSTRAINT = 'remark_specialization';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION trg_remark_specialization()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP IN ('UPDATE', 'DELETE') THEN
        PERFORM remark_assert_one_subclass(OLD.remark_id);
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        PERFORM remark_assert_one_subclass(NEW.remark_id);
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS remark_specialization ON remark;
CREATE CONSTRAINT TRIGGER remark_specialization
    AFTER INSERT OR UPDATE OF remark_id ON remark
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION trg_remark_specialization();

DROP TRIGGER IF EXISTS internal_review_specialization ON internal_review;
CREATE CONSTRAINT TRIGGER internal_review_specialization
    AFTER INSERT OR UPDATE OF remark_id OR DELETE ON internal_review
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION trg_remark_specialization();

DROP TRIGGER IF EXISTS external_review_specialization ON external_review;
CREATE CONSTRAINT TRIGGER external_review_specialization
    AFTER INSERT OR UPDATE OF remark_id OR DELETE ON external_review
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION trg_remark_specialization();

-- ---------------------------------------------------------------------------
-- G-10　同一篇文章下、狀態不是 Deleted 的站外評價，offering_id 不得重複（BR-54）。
-- 這個唯一性跨 EXTERNAL_REVIEW.article_id 與 REMARK.offering_id 兩張表，所以用 trigger。
-- 檢查前先鎖住該 EXTERNAL_ARTICLE 列（FOR UPDATE），讓同一篇文章的寫入依序進行；
-- READ COMMITTED 下函式中的每個語句各取新的 snapshot，等到鎖之後看得到對方已提交的列。
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION external_review_assert_unique_offering(
    p_remark_id bigint,
    p_article_id bigint
)
RETURNS void
LANGUAGE plpgsql
AS $$
DECLARE
    v_offering_id bigint;
    v_status      varchar(10);
BEGIN
    PERFORM 1 FROM external_article WHERE article_id = p_article_id FOR UPDATE;

    SELECT offering_id, status INTO v_offering_id, v_status
    FROM remark
    WHERE remark_id = p_remark_id;

    IF NOT FOUND OR v_status = 'Deleted' THEN
        RETURN;
    END IF;

    IF EXISTS (
        SELECT 1
        FROM external_review AS er
        JOIN remark AS r ON r.remark_id = er.remark_id
        WHERE er.article_id = p_article_id
          AND er.remark_id <> p_remark_id
          AND r.offering_id = v_offering_id
          AND r.status <> 'Deleted'
    ) THEN
        RAISE EXCEPTION
            '文章 % 在班次 % 已經有一份未刪除的站外評價', p_article_id, v_offering_id
            USING ERRCODE = 'unique_violation',
                  TABLE = 'external_review',
                  CONSTRAINT = 'external_review_article_offering_unique';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION trg_external_review_unique_offering()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    PERFORM external_review_assert_unique_offering(NEW.remark_id, NEW.article_id);
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION trg_remark_offering_unique_external()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_article_id bigint;
BEGIN
    SELECT article_id INTO v_article_id FROM external_review WHERE remark_id = NEW.remark_id;
    IF FOUND THEN
        PERFORM external_review_assert_unique_offering(NEW.remark_id, v_article_id);
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS external_review_unique_offering ON external_review;
CREATE TRIGGER external_review_unique_offering
    AFTER INSERT OR UPDATE ON external_review
    FOR EACH ROW EXECUTE FUNCTION trg_external_review_unique_offering();

-- 移動評價（BR-42）：只在 offering_id 真的改變時檢查；只改 status 不檢查。
DROP TRIGGER IF EXISTS remark_offering_unique_external ON remark;
CREATE TRIGGER remark_offering_unique_external
    AFTER UPDATE OF offering_id ON remark
    FOR EACH ROW
    WHEN (OLD.offering_id IS DISTINCT FROM NEW.offering_id)
    EXECUTE FUNCTION trg_remark_offering_unique_external();

-- ---------------------------------------------------------------------------
-- G-12　併入不可成環：沿 merged_into 鏈往下走，回到這一列的 course_code 就拒絕。
-- 用 AFTER trigger：指向自己的情況先由 CHECK ck_course_merged_into 擋下；同一個語句
-- 改多列時，row trigger 在整個語句完成後才執行，看得到所有列的新值。
-- 併行的整併由 W-23 的交易層級 advisory lock 依序執行（transactions.md T-05）。
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_course_merge_no_cycle()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    v_current varchar(10) := NEW.merged_into;
    v_steps   integer := 0;
BEGIN
    WHILE v_current IS NOT NULL LOOP
        IF v_current = NEW.course_code THEN
            RAISE EXCEPTION
                '課程 % 併入 % 會形成循環', NEW.course_code, NEW.merged_into
                USING ERRCODE = 'NT012', TABLE = 'course', CONSTRAINT = 'course_merge_no_cycle';
        END IF;
        v_steps := v_steps + 1;
        IF v_steps > 10000 THEN
            -- 走不到盡頭表示鏈上已經有環，同樣拒絕。
            RAISE EXCEPTION
                '課程 % 的併入鏈走不到盡頭', NEW.course_code
                USING ERRCODE = 'NT012', TABLE = 'course', CONSTRAINT = 'course_merge_no_cycle';
        END IF;
        -- 找不到下一列時 v_current 會被設為 NULL，迴圈結束。
        SELECT merged_into INTO v_current FROM course WHERE course_code = v_current;
    END LOOP;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS course_merge_no_cycle ON course;
CREATE TRIGGER course_merge_no_cycle
    AFTER INSERT OR UPDATE OF merged_into ON course
    FOR EACH ROW
    WHEN (NEW.merged_into IS NOT NULL)
    EXECUTE FUNCTION trg_course_merge_no_cycle();
