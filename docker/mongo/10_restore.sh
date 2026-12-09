#!/bin/bash
# 第一次啟動（資料目錄是空的）時由 mongo 映像檔的 entrypoint 執行一次，此時 mongod 只聽
# 127.0.0.1:27017。從 backups/ntucdb_mongo.archive.gz 還原到 ntucdb 資料庫（文件、索引與
# validator，nosql_spec.md）。封存檔中的資料庫名稱記在 backups/manifest.json
# （scripts/submission_backup.py），不是 ntucdb 時一併改名。
set -euo pipefail

source_db=$(mongosh --quiet --nodb --eval '
  try {
    const m = JSON.parse(require("fs").readFileSync("/backups/manifest.json", "utf8"));
    print(m.mongodb.database || "ntucdb");
  } catch (e) { print("ntucdb"); }')

echo "ntucdb: 還原 MongoDB 備份（來源資料庫 ${source_db}）…"
mongorestore --quiet --uri="mongodb://127.0.0.1:27017" \
    --archive=/backups/ntucdb_mongo.archive.gz --gzip \
    --nsInclude="${source_db}.*" --nsFrom="${source_db}.*" --nsTo='ntucdb.*'
touch /data/db/ntucdb_restored
echo "ntucdb: MongoDB 還原完成"
