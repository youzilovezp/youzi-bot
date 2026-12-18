#!/usr/bin/env bash
# scripts/ui_regression.py 的一键准备：重建库 → 迁移 → ui_seed → 起后端与前端。
# ui_regression.py 会消耗种子（判打回把待验收轮次用掉），所以每跑一次都要先 reset，
# 否则第二轮会报「待处理列没有本项目的卡片」之类的假失败。
#
# 用法： bash scripts/ui_reset.sh && python3 scripts/ui_regression.py
set -euo pipefail
cd "$(dirname "$0")/.."

PG=lumen-rag-postgres
# 库名与种子文件可覆盖：本机可能同时有别的验证在跑，共用同一个库会互相清
# （表现为「刚跑完就找不到数据」）。
DB_NAME="${PMTOOL_DB_NAME:-pmtool_dev}"
SEED_FILE="${PMTOOL_SEED_FILE:-$(pwd)/backups/ui_seed.json}"
DSN="postgresql+psycopg://postgres:postgres@127.0.0.1:5433/${DB_NAME}"

echo "== 1/5 重建 ${DB_NAME} =="
pkill -f "uvicorn pmtool.api.app" 2>/dev/null || true
sleep 1
docker exec "$PG" psql -U postgres -q -c "DROP DATABASE IF EXISTS ${DB_NAME} WITH (FORCE)" >/dev/null
docker exec "$PG" psql -U postgres -q -c "CREATE DATABASE ${DB_NAME}" >/dev/null

echo "== 2/5 迁移 =="
DATABASE_URL="$DSN" .venv/bin/python -m alembic upgrade head >/dev/null

echo "== 3/5 种子 =="
DATABASE_URL="$DSN" PMTOOL_SEED_FILE="$SEED_FILE" .venv/bin/python scripts/ui_seed.py >/dev/null

echo "== 4/5 起后端 18000 =="
sleep 1
# macOS 没有 setsid：用 start_new_session 让子进程脱离调用方会话，
# 并把 stdio 全部重定向，否则后台进程继承管道会让脚本迟迟不返回。
.venv/bin/python - <<'PY'
import os, subprocess
db_name = os.environ.get("PMTOOL_DB_NAME", "pmtool_dev")
env = dict(os.environ)
env.update({
    "DATABASE_URL": f"postgresql+psycopg://postgres:postgres@127.0.0.1:5433/{db_name}",
    "OUTBOX_AUTOSTART": "0",
    "FEISHU_MOCK": "1",
    "LOGIN_SUCCESS_REDIRECT": "http://127.0.0.1:5173/settings?login=ok",
})
with open("/tmp/pmtool-backend.log", "wb") as log:
    subprocess.Popen(
        [".venv/bin/python", "-m", "uvicorn", "pmtool.api.app:app",
         "--host", "127.0.0.1", "--port", "18000", "--app-dir", "src"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env=env, start_new_session=True,
    )
PY

echo "== 5/5 起前端 5173 =="
pkill -f "vite --host" 2>/dev/null || true
sleep 1
.venv/bin/python - <<'PY'
import subprocess
with open("/tmp/pmtool-vite.log", "wb") as log:
    subprocess.Popen(
        ["npx", "vite", "--host", "127.0.0.1", "--port", "5173"],
        cwd="frontend", stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        start_new_session=True,
    )
PY

for i in $(seq 1 25); do
  if curl -s -m 1 http://127.0.0.1:18000/api/health >/dev/null 2>&1 \
     && curl -s -o /dev/null -m 1 http://127.0.0.1:5173/; then
    echo "就绪：后端 18000 / 前端 5173"
    exit 0
  fi
  sleep 1
done
echo "启动超时，看日志：/tmp/pmtool-backend.log /tmp/pmtool-vite.log" >&2
exit 1
