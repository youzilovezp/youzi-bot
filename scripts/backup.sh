#!/usr/bin/env bash
# 备份：pg_dump 全量导出 → gzip → backups/pmtool-<时间戳>.sql.gz
#
# 用法：
#   scripts/backup.sh                    # 直连本机 PostgreSQL
#   DATABASE_URL=... scripts/backup.sh   # 或直连（本地/远端 Postgres）
#   BACKUP_DIR=/path scripts/backup.sh   # 改输出目录
#   PG_CONTAINER=pmtool-db scripts/backup.sh   # 改成从容器里导出
#
# 退出码非 0 表示备份失败（可接告警）。保留最近 KEEP_DAYS 天（默认 30）。

set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-$(cd "$(dirname "$0")/.." && pwd)/backups}"
KEEP_DAYS="${KEEP_DAYS:-30}"
# 连接参数与 scripts/db_env.sh 保持一份（host/port/user/password）。
source "$(dirname "$0")/db_env.sh"
# 备份的默认库是业务库（pmtool），不是开发库（pmtool_dev）。
PG_DB="${PG_DB:-${POSTGRES_DB:-pmtool}}"
# 容器名不写死：之前钉的是本机基建的名字，别人 clone 下来没有这个容器。
# 不给 PG_CONTAINER 就走本地 pg_dump 直连。
PG_CONTAINER="${PG_CONTAINER:-}"

mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$BACKUP_DIR/pmtool-$STAMP.sql.gz"

if [[ -n "${DATABASE_URL:-}" ]]; then
  # 直连模式：把 sqlalchemy URL 转成 libpq 可用的 URL
  LIBCONN="${DATABASE_URL/postgresql+psycopg/postgresql}"
  echo "[backup] 直连数据库 → $OUT"
  pg_dump --no-owner --no-privileges "$LIBCONN" | gzip > "$OUT"
elif [[ -n "$PG_CONTAINER" ]]; then
  echo "[backup] 从容器 ${PG_CONTAINER} 导出（库 ${PG_DB}）→ ${OUT}"
  docker exec "$PG_CONTAINER" pg_dump -U "$PMTOOL_DB_USER" --no-owner --no-privileges "$PG_DB" \
    | gzip > "$OUT"
else
  # 本机直连：与 scripts/db_env.sh 的参数一致，不写死端口。
  echo "[backup] 直连 ${PMTOOL_DB_HOST}:${PMTOOL_DB_PORT}（库 ${PG_DB}）→ ${OUT}"
  pg_dump --no-owner --no-privileges \
    -h "$PMTOOL_DB_HOST" -p "$PMTOOL_DB_PORT" -U "$PMTOOL_DB_USER" "$PG_DB" \
    | gzip > "$OUT"
fi

# 校验：备份文件必须非空，且 gzip 能解出 SQL
if [[ ! -s "$OUT" ]]; then
  echo "[backup] 失败：备份文件为空" >&2
  rm -f "$OUT"
  exit 1
fi
gzip -t "$OUT" || { echo "[backup] 失败：gzip 校验不过" >&2; rm -f "$OUT"; exit 1; }
LINES="$(gzip -dc "$OUT" | wc -l | tr -d ' ')"
if [[ "$LINES" -lt 10 ]]; then
  echo "[backup] 失败：备份内容过短（$LINES 行）" >&2
  rm -f "$OUT"
  exit 1
fi

echo "[backup] 成功：$(du -h "$OUT" | cut -f1)，${LINES} 行"

# 清理过期备份
find "$BACKUP_DIR" -name 'pmtool-*.sql.gz' -mtime "+$KEEP_DAYS" -delete 2>/dev/null || true
ls -1t "$BACKUP_DIR"/pmtool-*.sql.gz | tail -n +1 | head -5
