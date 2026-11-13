-- 0003：種子資料（資料字典「實作約定」）：system 使用者（BR-47）與兩位 Admin。
-- 以 ON CONFLICT DO NOTHING 寫入，可以重複執行，也不會覆寫已經改過的帳號。
--
-- password_hash 一律存 '!'：bcrypt 的雜湊值以 '$2' 開頭，所以任何密碼都比對不上，
-- 這裡也就沒有任何密碼進版控（H-05）。
--   * system：帳號狀態 Suspended，永遠不能登入，只作為成績匯入的 submitter_id。
--   * admin1、admin2：需要兩位，因為 Admin 不能審自己的評價與成績。密碼雜湊要另外寫入
--     之後才能登入（見 backend/migrations/README.md）。
-- 電子郵件用保留的 .invalid 網域，不會寄到任何真實信箱。

INSERT INTO app_user (username, email, password_hash, account_status, created_at)
VALUES
    ('system', 'system@ntucdb.invalid', '!', 'Suspended', now()),
    ('admin1', 'admin1@ntucdb.invalid', '!', 'Active', now()),
    ('admin2', 'admin2@ntucdb.invalid', '!', 'Active', now())
ON CONFLICT (username) DO NOTHING;

INSERT INTO admin (user_id)
SELECT user_id
FROM app_user
WHERE username IN ('admin1', 'admin2')
ORDER BY username
ON CONFLICT (user_id) DO NOTHING;
