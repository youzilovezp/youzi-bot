#!/usr/bin/env bash
# 恢复：把备份文件灌进目标库，并校验关键表行数。
#
# 用法：
#   scripts/restore.sh backups/pmtool-20260101-030000.sql.gz
#   RESTORE_DB=pmtool_restore scripts/restore.sh <file>   # 恢复演练用临时库
#
# 安全：默认不覆盖现有库。要覆盖必须显式 CONFIRM_OVERWRITE=1。
# 恢复演练（不碰正式库）：
#   1. 建临时库 pmtool_restore
#   2. RESTORE_DB=pmtool_restore scripts/restore.sh <备份>
#   3. 校验行数（脚本自动打印）
#   4. drop 临时库
#
# PG_CONTAINER 不给就直连本机 PostgreSQL（与 scripts/db_env.sh 的参数一致）；
# 给了就从容器里跑 psql。

set -euo pipefail

FILE="${1:-}"
if [[ -z "$FILE" || ! -f "$FILE" ]]; then
  echo "用法: $0 <backup.sql.gz>" >&2
  exit 1
fi

source "$(dirname "$0")/db_env.sh"
# 容器名不写死：之前钉的是本机基建的名字，别人 clone 下来没有这个容器。
PG_CONTAINER="${PG_CONTAINER:-}"
RESTORE_DB="${RESTORE_DB:-${POSTGRES_DB:-pmtool}}"
CONFIRM="${CONFIRM_OVERWRITE:-0}"

# 统一 psql 入口：直连或走容器。
psql_run() {
  if [[ -n "$PG_CONTAINER" ]]; then
    docker exec -i "$PG_CONTAINER" psql -U "$PMTOOL_DB_USER" "$@"
  else
    psql -h "$PMTOOL_DB_HOST" -p "$PMTOOL_DB_PORT" -U "$PMTOOL_DB_USER" "$@"
  fi
}

echo "[restore] 源文件: $FILE"
echo "[restore] 目标库: $RESTORE_DB"

if [[ "$CONFIRM" != "1" ]]; then
  echo "[restore] 拒绝执行：这会覆盖库 ${RESTORE_DB}。" >&2
  echo "[restore] 确认覆盖请加 CONFIRM_OVERWRITE=1；演练用 RESTORE_DB=pmtool_restore。" >&2
  exit 2
fi

gzip -t "$FILE" || { echo "[restore] 失败：备份文件损坏" >&2; exit 1; }

# 1. 重建目标库（先断开连接，再 drop/create）
psql_run -d postgres -v ON_ERROR_STOP=1 \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='$RESTORE_DB' AND pid<>pg_backend_pid();" \
  >/dev/null
psql_run -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS \"$RESTORE_DB\";"
psql_run -d postgres -v ON_ERROR_STOP=1 \
  -c "CREATE DATABASE \"$RESTORE_DB\";"

# 2. 灌数据
gzip -dc "$FILE" | psql_run -d "$RESTORE_DB" -v ON_ERROR_STOP=1 -q

# 3. 校验：关键表都要有行数输出
echo "[restore] 校验关键表行数:"
psql_run -d "$RESTORE_DB" -t -A -F$'\t' -c "
SELECT 'users', count(*) FROM users
UNION ALL SELECT 'projects', count(*) FROM projects
UNION ALL SELECT 'dev_assignments', count(*) FROM dev_assignments
UNION ALL SELECT 'test_rounds', count(*) FROM test_rounds
UNION ALL SELECT 'rejections', count(*) FROM rejections
UNION ALL SELECT 'follow_ups', count(*) FROM follow_ups
UNION ALL SELECT 'follow_up_events', count(*) FROM follow_up_events
UNION ALL SELECT 'audit_logs', count(*) FROM audit_logs
UNION ALL SELECT 'notification_outbox', count(*) FROM notification_outbox
UNION ALL SELECT 'saved_views', count(*) FROM saved_views
ORDER BY 1;"

echo "[restore] 完成。库 ${RESTORE_DB} 已恢复。"
