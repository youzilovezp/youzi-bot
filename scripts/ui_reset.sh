#!/usr/bin/env bash
# scripts/ui_regression.py 的一键准备：重建库 → 迁移 → ui_seed → 起后端与前端。
# ui_regression.py 会消耗种子（判打回把待验收轮次用掉），所以每跑一次都要先 reset，
# 否则第二轮会报「待处理列没有本项目的卡片」之类的假失败。
#
# 用法： bash scripts/ui_reset.sh && python3 scripts/ui_regression.py
set -euo pipefail
cd "$(dirname "$0")/.."

# 数据库连接参数与 scripts/db_env.sh 保持一份，不写死 127.0.0.1:5433。
source "$(dirname "$0")/db_env.sh"

# 库名与种子文件可覆盖：本机可能同时有别的验证在跑，共用同一个库会互相清
# （表现为「刚跑完就找不到数据」）。
#
# 库名优先取 PMTOOL_DB_NAME；没给就从 DATABASE_URL 的末段解析。
DB_NAME="${PMTOOL_DB_NAME:-}"
if [ -z "$DB_NAME" ]; then
  _db_url="${DATABASE_URL:-}"
  _db_url="${_db_url%%\?*}"   # 去查询串
  _db_url="${_db_url%/}"        # 去结尾斜杠
  DB_NAME="${_db_url##*/}"      # 取末段（库名）
fi
[ -n "$DB_NAME" ] || DB_NAME=pmtool_dev
SEED_FILE="${PMTOOL_SEED_FILE:-$(pwd)/backups/ui_seed.json}"
DSN="$(pmtool_dsn "$DB_NAME")"
# 端口也可覆盖：本机可能有别的验证占着 18000/5173，抢端口会让它把自己的后端
# 顶掉（表现为 401、「种子和库里的 open_id 对不上」「mock 登录说不在白名单」）。
API_PORT="${PMTOOL_API_PORT:-18000}"
UI_PORT="${PMTOOL_UI_PORT:-5173}"
# 解析出来的库名/端口要给下面起后端的 heredoc 用（它读不到 shell 变量）。
# PMTOOL_DB_NAME 也要 export：回归脚本里的子进程靠这个环境变量找到库。
export DB_NAME API_PORT UI_PORT DSN PMTOOL_DB_NAME="$DB_NAME"

echo "== 1/5 重建 ${DB_NAME} =="
# 先停**本端口**的后端，否则旧连接会让 DROP DATABASE 报「being accessed by other users」。
# 按监听端口杀，不按命令行匹配：隔离验证起的后端命令行里刻意不含
# "uvicorn pmtool.api.app"，pkill -f 匹配不到，旧进程活下来就会和新起的抢端口。
kill_port() {
  local pids
  pids=$(lsof -tiTCP:"$1" -sTCP:LISTEN -P 2>/dev/null || true)
  [ -n "$pids" ] && kill $pids 2>/dev/null || true
}
kill_port "$API_PORT"
kill_port "$UI_PORT"
sleep 1
# 用本机 psql 而不是 `docker exec <容器>`：容器名是本机基建的名字，
# 别人 clone 下来没有这个容器；本地 psql 连的是同一个端口。
pmtool_psql_admin -q -c "DROP DATABASE IF EXISTS \"${DB_NAME}\" WITH (FORCE)" >/dev/null
pmtool_psql_admin -q -c "CREATE DATABASE \"${DB_NAME}\"" >/dev/null

echo "== 2/5 迁移 =="
DATABASE_URL="$DSN" .venv/bin/python -m alembic upgrade head >/dev/null

echo "== 3/5 种子 =="
DATABASE_URL="$DSN" PMTOOL_SEED_FILE="$SEED_FILE" .venv/bin/python scripts/ui_seed.py >/dev/null

echo "== 4/5 起后端 ${API_PORT} =="
sleep 1
# macOS 没有 setsid：用 start_new_session 让子进程脱离调用方会话，
# 并把 stdio 全部重定向，否则后台进程继承管道会让脚本迟迟不返回。
.venv/bin/python - <<'PY'
import os, subprocess
# 库名/端口由 shell 解析好传进来（这个 heredoc 读不到上面的 shell 变量）。
db_name = os.environ["DB_NAME"]
api_port = os.environ["API_PORT"]
ui_port = os.environ["UI_PORT"]
env = dict(os.environ)
env.update({
    # 连接串由 shell 拼好传进来（DSN 已含 host/port/user/password/库名）。
    "DATABASE_URL": os.environ["DSN"],
    "OUTBOX_AUTOSTART": "0",
    "FEISHU_MOCK": "1",
    "LOGIN_SUCCESS_REDIRECT": f"http://127.0.0.1:{ui_port}/settings?login=ok",
})
with open("/tmp/pmtool-backend.log", "wb") as log:
    subprocess.Popen(
        [".venv/bin/python", "-m", "uvicorn", "pmtool.api.app:app",
         "--host", "127.0.0.1", "--port", api_port, "--app-dir", "src"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env=env, start_new_session=True,
    )
PY

echo "== 5/5 起前端 ${UI_PORT} =="
# 端口上的旧进程上面已经杀过了，这里不用再按命令行 pkill。
sleep 1
.venv/bin/python - <<'PY'
import os, subprocess
api_port = os.environ["API_PORT"]
ui_port = os.environ["UI_PORT"]
# vite 的 command-lock 插件把锁写在 node_modules/.vite 里：
# 隔离验证常与主项目共用同一个 node_modules，会撞锁起不来。
# 用自定义端口时允许绕过（两个实例本来就该各跑各的）。
bypass = ["--bypass-lock"] if ui_port != "5173" else []
with open("/tmp/pmtool-vite.log", "wb") as log:
    subprocess.Popen(
        ["npx", "vite", "--host", "127.0.0.1", "--port", ui_port, "--strictPort"] + bypass,
        cwd="frontend", stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env={**os.environ, "VITE_API_TARGET": f"http://127.0.0.1:{api_port}"},
        start_new_session=True,
    )
PY

for i in $(seq 1 25); do
  if curl -s -m 1 "http://127.0.0.1:${API_PORT}/api/health" >/dev/null 2>&1 \
     && curl -s -o /dev/null -m 1 "http://127.0.0.1:${UI_PORT}/"; then
    echo "就绪：后端 ${API_PORT} / 前端 ${UI_PORT}"
    exit 0
  fi
  sleep 1
done
echo "启动超时，看日志：/tmp/pmtool-backend.log /tmp/pmtool-vite.log" >&2
exit 1
