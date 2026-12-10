#!/bin/sh
# 第一次啟動（資料目錄是空的）時由 postgres 映像檔的 entrypoint 執行一次。
# 1. 從 backups/ntucdb_pg.sql.gz 還原 MVP 資料（單一交易，任何語句失敗就整個停止）
# 2. ANALYZE：pg_dump 的備份不含統計資訊（藍圖 3.0.11 P4-32）
# 3. 建立 API 用的 ntucdb_api 角色，只給 DML 權限（與 scripts/api_role.py 相同，藍圖 3.0.12 P5-5）
# 4. 建立自動測試用的空資料庫 ntucdb_test
set -eu

echo "ntucdb: 還原 PostgreSQL 備份…"
gunzip -c /backups/ntucdb_pg.sql.gz \
    | psql --no-psqlrc -v ON_ERROR_STOP=1 --quiet --single-transaction \
        --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"

psql --no-psqlrc -v ON_ERROR_STOP=1 --quiet --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
ANALYZE;
CREATE ROLE ntucdb_api LOGIN;
REVOKE ALL ON SCHEMA public FROM ntucdb_api;
GRANT USAGE ON SCHEMA public TO ntucdb_api;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM ntucdb_api;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ntucdb_api;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO ntucdb_api;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ntucdb_api;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO ntucdb_api;
CREATE DATABASE ntucdb_test;
SQL

touch /var/lib/postgresql/ntucdb_restored
echo "ntucdb: PostgreSQL 還原完成"
