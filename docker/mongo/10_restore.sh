#!/bin/bash
# 第一次啟動（資料目錄是空的）時由 mongo 映像檔的 entrypoint 執行一次，此時 mongod 只聽
# 127.0.0.1:27017。從 backups/ntucdb_mongo.archive.gz 還原 ntucdb 資料庫（文件、索引與
# validator，nosql_spec.md）。
set -euo pipefail

echo "ntucdb: 還原 MongoDB 備份…"
mongorestore --quiet --uri="mongodb://127.0.0.1:27017" \
    --archive=/backups/ntucdb_mongo.archive.gz --gzip --nsInclude='ntucdb.*'
touch /data/db/ntucdb_restored
echo "ntucdb: MongoDB 還原完成"
