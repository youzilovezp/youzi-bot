#!/usr/bin/env bash
# 全功能 UI 回归的一键准备：重建库 → 迁移 → 种子 → 起后端与前端。
# 每次跑回归都从干净状态开始（避免上一轮的数据把行数搅乱）。
#
# 用法： bash scripts/ui_full_reset.sh
set -euo pipefail
cd "$(dirname "$0")/.."

# 数据库连接参数（host/port/user/password）与 scripts/db_env.sh 保持一份。
# 不写死 `127.0.0.1:5433`：5433 是本机基建的映射端口，别人 clone 后
# PostgreSQL 可能在 5432。改用 PMTOOL_DB_PORT（或 DATABASE_URL）覆盖。
source "$(dirname "$0")/db_env.sh"

# 库名与种子文件可覆盖：本机可能同时有别的验证在跑，共用同一个库会互相清
# （表现为「刚跑完就找不到数据」「open_id 不在白名单」）。
#
# 库名优先取 PMTOOL_DB_NAME；没给就从 DATABASE_URL 的末段解析。
# 隔离验证（scripts/ui_verify_isolated.sh）两个都导出：PMTOOL_DB_NAME 指向
# pmtool_verify_iso_<API端口>，DATABASE_URL 指向同一个库。以前这里只看
# PMTOOL_DB_NAME，于是隔离验证里的回归脚本重建的是 pmtool_dev —— 库跟
# 后端连的那个不是同一个；而且它还会把隔离的种子文件（PMTOOL_SEED_FILE）
# 用 pmtool_dev 的新 id 覆盖掉，回归脚本再拿这个 id 去查后端就查不到，
# 表现为 POST /api/projects/{id}/assignments 返回 400「成员不存在」。
DB_NAME="${PMTOOL_DB_NAME:-}"
if [ -z "$DB_NAME" ]; then
  _db_url="${DATABASE_URL:-}"
  _db_url="${_db_url%%\?*}"   # 去查询串
  _db_url="${_db_url%/}"        # 去结尾斜杠
  DB_NAME="${_db_url##*/}"      # 取末段（库名）
fi
[ -n "$DB_NAME" ] || DB_NAME=pmtool_dev
SEED_FILE="${PMTOOL_SEED_FILE:-$(pwd)/backups/ui_full_seed.json}"
DSN="$(pmtool_dsn "$DB_NAME")"

# 端口也可覆盖：本机可能有别的验证占着 18000/5173，抢端口会让它把自己的后端
# 顶掉（表现为「种子和库里的 open_id 对不上」「mock 登录说不在白名单」）。
# 隔离验证导出的是自己挑的冷端口（UI 从 5273 起、API 从 5800 起，各在 200 个
# 端口内找空闲），所以这套要么复用隔离栈，要么重建它——
# 两种情况下端口都得跟隔离栈一致，不能各起各的。
API_PORT="${PMTOOL_API_PORT:-18000}"
UI_PORT="${PMTOOL_UI_PORT:-5173}"
# 解析出来的库名/端口要给下面起后端的 heredoc 用（它读不到 shell 变量）。
# PMTOOL_DB_NAME 也要 export：回归脚本里的子进程（ui_stage3/4）靠这个环境变量
# 找到库，不 export 的话它们会退回 pmtool_dev，在隔离验证里读错库。
export DB_NAME API_PORT UI_PORT DSN PMTOOL_DB_NAME="$DB_NAME"

# 标准栈（5173/18000）是平时开发用的那套，它的前端不该被别处的重置顺手杀掉。
#
# 起因：隔离验证里跑的那些回归脚本（ui_stage*.py、ui_requirement_regression.py）
# 调这个脚本时**没把端口传下来**，于是这里退回默认值 18000/5173，
# kill_port 把标准栈的前端杀了、又在这两个端口上另起一套自己的 —— 表现为
# 开发中的前端莫名其妙换成了另一个进程（端口还通，但日志/数据都是另一套）。
#
# 这里不能「把端口挪到别处再起一套」：调用方（回归脚本）手里的 API/UI
# 地址还是 18000/5173，挪了端口就变成两套栈各说各话（脚本连的是旧的那套，
# 数据不在同一个库里）。所以正确做法是**不碰标准栈上的服务**：
# 只重建库，起服务这一步跳过，让调用方继续用它自己的那套栈。
#
# 真的想重建标准栈，显式传 PMTOOL_ALLOW_STANDARD_STACK=1。
STD_UI_PORT=5173
STD_API_PORT=18000
ALLOW_STD="${PMTOOL_ALLOW_STANDARD_STACK:-0}"
_want_std() { [ "$1" = "$STD_UI_PORT" ] || [ "$1" = "$STD_API_PORT" ]; }
SKIP_SERVICES=0
if [ "$ALLOW_STD" != "1" ]; then
  if _want_std "$UI_PORT" || _want_std "$API_PORT"; then
    SKIP_SERVICES=1
    echo ">> 目标是标准栈端口（${STD_UI_PORT}/${STD_API_PORT}）：只重建库，不重启服务" >&2
    echo ">> 标准栈上的服务不会被碰；要重建它请显式传 PMTOOL_ALLOW_STANDARD_STACK=1" >&2
  fi
fi

echo "== 1/5 重建 ${DB_NAME} =="
# 先停**本端口**的后端，否则旧连接会让 DROP DATABASE 报「being accessed by other users」。
# 按监听端口杀，不按命令行匹配：隔离验证（scripts/ui_verify_isolated.sh）起的
# 后端命令行里刻意不含 "uvicorn pmtool.api.app"，pkill -f 匹配不到，
# 旧进程活下来就会和新起的那个抢端口。
kill_port() {
  local pids
  pids=$(lsof -tiTCP:"$1" -sTCP:LISTEN -P 2>/dev/null || true)
  [ -n "$pids" ] && kill $pids 2>/dev/null || true
}
# SKIP_SERVICES=1 时不杀也不重启：标准栈上的服务不属于本次重建，
# 杀了调用方就连不上了（它手里的 API/UI 地址还是这两个端口）。
#
# DROP DATABASE 会掐断正在跑的后端连接池里的连接；后端靠 db.py 的
# pool_pre_ping 在下次取连接时探活、丢掉死连接重建，所以这里不用管连接。
if [ "$SKIP_SERVICES" = "1" ]; then
  echo "   跳过：不动 ${API_PORT}/${UI_PORT} 上的服务"
else
  kill_port "$API_PORT"
  kill_port "$UI_PORT"
  sleep 1
fi
# 用本机 psql 而不是 `docker exec <容器>`：容器名是本机基建的名字，
# 别人 clone 下来没有这个容器；本地 psql 连的是同一个端口
# （compose 把 PG 映射到 55433，原生 PG 直接就是那个端口）。
pmtool_psql_admin -q -c "DROP DATABASE IF EXISTS \"${DB_NAME}\" WITH (FORCE)" >/dev/null
pmtool_psql_admin -q -c "CREATE DATABASE \"${DB_NAME}\"" >/dev/null

echo "== 2/5 迁移 =="
DATABASE_URL="$DSN" .venv/bin/python -m alembic upgrade head >/dev/null

echo "== 3/5 种子 =="
DATABASE_URL="$DSN" PMTOOL_SEED_FILE="$SEED_FILE" .venv/bin/python scripts/ui_full_seed.py >/dev/null

if [ "$SKIP_SERVICES" = "1" ]; then
  echo "== 4-5/5 跳过起服务（标准栈端口由调用方自己管） =="
  # 库已经重建好了，但服务没重启：正在跑的后端还连着**旧的**库连接池，
  # 下次查询会报「database does not exist」。所以这里必须让调用方自己重启，
  # 或者由它去连一套新起的服务。
  echo "   库已重建（${DB_NAME}）；服务未重启，调用方需自己重启或指向新栈"
  exit 0
fi

echo "== 4/5 起后端 ${API_PORT} =="
sleep 1
# macOS 没有 setsid：用 python 的 start_new_session 把子进程放进独立会话，
# 再把 stdio 全部重定向到日志/空洞，否则后台进程继承调用方管道，
# 脚本跑完了命令也不返回（之前卡住两次就是这个原因）
.venv/bin/python - <<'PY'
import os, subprocess, sys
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
    proc = subprocess.Popen(
        [".venv/bin/python", "-m", "uvicorn", "pmtool.api.app:app",
         "--host", "127.0.0.1", "--port", api_port, "--app-dir", "src"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env=env, start_new_session=True,
    )
# 把 pid 记下来：隔离验证（ui_verify_isolated.sh）起完栈后会调这个脚本重建库，
# 而这个脚本会杀掉本端口的旧服务再起新的 —— 新的这两个进程没人管，
# 外层脚本收摊时按 pid 杀就漏掉了它们，表现为跑完端口还占着、下次撞端口。
# start_new_session=True 时 pgid == pid，外层用 `kill -9 -<pid>` 能连组一起收。
pid_file = os.environ.get("PMTOOL_RESET_API_PIDFILE")
if pid_file:
    with open(pid_file, "w") as f:
        f.write(str(proc.pid))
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
    # 直接调本地 vite 二进制，不走 npx。
    # npx 会做一次包解析（可能访问 registry / npm 缓存），在离线或受限环境里
    # 会以 exit 255 静默失败，表现为「服务没起来（ui=000）」且没有任何日志
    # （ui_verify_isolated.sh 里也是这么做的，两处保持一致）。
    # vite 二进制的**绝对路径**：子进程的 cwd 是 frontend/，
    # 而这里的 exists 判断跑在仓库根下，用相对路径会永远判不存在
    # → 静默退回 npx → exit 255 → 前端起不来（表现为「启动超时」）。
    vite_bin = os.path.abspath(
        os.path.join("frontend", "node_modules", "vite", "bin", "vite.js")
    )
    cmd = (
        ["node", vite_bin, "--host", "127.0.0.1", "--port", ui_port, "--strictPort"] + bypass
        if os.path.exists(vite_bin)
        else ["npx", "vite", "--host", "127.0.0.1", "--port", ui_port, "--strictPort"] + bypass
    )
    proc = subprocess.Popen(
        cmd,
        cwd="frontend", stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env={**os.environ, "VITE_API_TARGET": f"http://127.0.0.1:{api_port}"},
        start_new_session=True,
    )
# 同上：vite 是 npx fork 出来的，pgid == proc.pid，外层按进程组收能连 npx 和 vite 一起收。
pid_file = os.environ.get("PMTOOL_RESET_UI_PIDFILE")
if pid_file:
    with open(pid_file, "w") as f:
        f.write(str(proc.pid))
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
