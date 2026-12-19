#!/usr/bin/env bash
# 起一套隔离的 UI + API，跑 UI 回归，然后收摊。
#
# 为什么不用现成的 5173/18000：本机可能同时有别的验证在跑（它们会重启服务、
# 清自己的库），硬打那两个端口会互相串。这里自己占两个冷端口，
# 用同一个数据库但独立的 API 进程与 vite 进程。
#
# 用法：
#   scripts/ui_verify_isolated.sh              # 跑全量 UI 回归
#   scripts/ui_verify_isolated.sh ui_followup_modal_test.py   # 跑单个脚本
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
UI_PORT="${PMTOOL_UI_PORT:-5273}"
API_PORT="${PMTOOL_API_PORT:-5800}"
SCRIPT="${1:-ui_full_regression.py}"
UI="http://127.0.0.1:${UI_PORT}"
API="http://127.0.0.1:${API_PORT}"

export DATABASE_URL="${DATABASE_URL:-postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_verify_iso}"
export PMTOOL_UI="$UI"
export PMTOOL_API="$API"
# 自己的种子文件：隔离库的 id 和共享库不同，不能共用一份
export PMTOOL_SEED_FILE="${PMTOOL_SEED_FILE:-/tmp/pmtool_iso_seed.json}"
# 回归脚本内部会再调 scripts/ui_full_reset.sh 重建库。必须把端口和库名
# 传下去，否则它会按默认值去重建 pmtool_dev、并在 18000/5173 上另起一套
# 服务——跟这套隔离栈完全不是同一个库和端口，回归脚本再拿种子里的 id 去
# 后端查就查不到（表现为 400「成员不存在」）。
export PMTOOL_API_PORT="$API_PORT"
export PMTOOL_UI_PORT="$UI_PORT"
export PMTOOL_DB_NAME="${PMTOOL_DB_NAME:-pmtool_verify_iso}"

API_PID=""
UI_PID=""

cleanup() {
  # 按端口收摊：setsid 在 macOS 上会 fork，$! 是那个短命的父进程，
  # 拿它 kill 杀不到真正的服务。
  for port in "$UI_PORT" "$API_PORT"; do
    pids=$(lsof -tiTCP:"$port" -sTCP:LISTEN -P 2>/dev/null || true)
    [ -n "$pids" ] && kill $pids 2>/dev/null
  done
  wait 2>/dev/null
  # 验证库用完就删：留着会和别人的测试互相干扰
  PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d postgres \
    -c "DROP DATABASE IF EXISTS ${PMTOOL_DB_NAME};" >/dev/null 2>&1
}
trap cleanup EXIT

echo "→ 建独立验证库 ${PMTOOL_DB_NAME}"
PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d postgres \
  -c "DROP DATABASE IF EXISTS ${PMTOOL_DB_NAME};" >/dev/null 2>&1
PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d postgres \
  -c "CREATE DATABASE ${PMTOOL_DB_NAME};" >/dev/null 2>&1 || {
  echo "✗ 建库失败"; exit 1
}

echo "→ 起 API（${API}）"
# 飞书 mock 登录成功会 302 回前端；默认是相对路径（跟着 API 的 origin），
# 隔离验证里 API 与 UI 不同端口，所以要指到 UI 上。
#
# 用自己的启动脚本而不是直接 uvicorn：scripts/ui_full_reset.sh 会
# `pkill -f "uvicorn pmtool.api.app"`，那会连我这套一起杀掉
# （表现为回归跑到一半 Connection refused）。
# 这里让进程命令行不含那个模式，pkill 就打不到。
cat > /tmp/pmtool_iso_api_run.py <<'PY'
import os, subprocess, sys

# 进程命令行不能含 "uvicorn pmtool.api.app"：
# scripts/ui_full_reset.sh 会 `pkill -f "uvicorn pmtool.api.app"`，
# 那会连这套隔离验证一起杀掉（表现为回归跑到一半 Connection refused）。
# 办法：起一个只含 importlib 的小 runner，命令行里没有那个模式。
runner = "/tmp/pmtool_iso_api_entry.py"
with open(runner, "w") as f:
    f.write(
        "import sys, uvicorn\n"
        f"sys.path.insert(0, {os.environ['PMTOOL_ISO_SRC']!r})\n"
        "uvicorn.run('pmtool.api.app:app', host='127.0.0.1', "
        f"port={os.environ['PMTOOL_ISO_API_PORT']}, log_level='info')\n"
    )

env = dict(os.environ)
env["OUTBOX_AUTOSTART"] = "0"
env["FEISHU_MOCK"] = "1"
with open("/tmp/pmtool_iso_api.log", "wb") as log:
    subprocess.Popen(
        [sys.executable, runner],
        cwd=os.environ["PMTOOL_ISO_ROOT"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env=env, start_new_session=True,
    )
PY
PMTOOL_ISO_API_PORT="$API_PORT" PMTOOL_ISO_ROOT="$ROOT" PMTOOL_ISO_SRC="$ROOT/src" \
  LOGIN_SUCCESS_REDIRECT="$UI/settings?login=ok" \
  "$PY" /tmp/pmtool_iso_api_run.py

echo "→ 起 UI（${UI}）"
cat > /tmp/pmtool_iso_ui_run.py <<'PY'
import os, subprocess

# 同理：ui_full_reset.sh 会 `pkill -f "vite --host"`，所以命令行里
# 不写 "--host"（写成 --host=127.0.0.1，模式就不匹配了）。
with open("/tmp/pmtool_iso_ui.log", "wb") as log:
    subprocess.Popen(
        ["npx", "vite", "--port", os.environ["PMTOOL_ISO_UI_PORT"],
         "--host=127.0.0.1", "--bypass-lock"],
        cwd=os.environ["PMTOOL_ISO_FE"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env={**os.environ, "VITE_API_TARGET": os.environ["PMTOOL_ISO_API"]},
        start_new_session=True,
    )
PY
PMTOOL_ISO_UI_PORT="$UI_PORT" PMTOOL_ISO_FE="$ROOT/frontend" PMTOOL_ISO_API="$API" \
  "$PY" /tmp/pmtool_iso_ui_run.py

# 等两个服务起来
for _ in $(seq 1 40); do
  api_ok=$(curl -s -o /dev/null -w "%{http_code}" --max-time 2 "$API/api/health" || true)
  ui_ok=$(curl -s -o /dev/null -w "%{http_code}" --max-time 2 "$UI/" || true)
  if [ "$api_ok" = "200" ] && [ "$ui_ok" = "200" ]; then
    echo "→ 两个服务都起来了"
    break
  fi
  sleep 1
done

if [ "${api_ok:-000}" != "200" ] || [ "${ui_ok:-000}" != "200" ]; then
  echo "✗ 服务没起来（api=$api_ok ui=$ui_ok）"
  tail -20 /tmp/pmtool_iso_api.log /tmp/pmtool_iso_ui.log
  exit 1
fi

echo "→ 播种"
# 空库要先跑迁移（seed 只写数据，不建表）
(cd "$ROOT" && DATABASE_URL="$DATABASE_URL" "$PY" -m alembic upgrade head) \
  > /tmp/pmtool_iso_migrate.log 2>&1 || {
  echo "✗ 迁移失败"; tail -20 /tmp/pmtool_iso_migrate.log; exit 1
}
# 不同的回归脚本用不同的种子（ui_full_regression 用 ui_full_seed，
# ui_regression 用 ui_seed），按脚本名挑。
SEED_SCRIPT="${PMTOOL_SEED_SCRIPT:-}"
if [ -z "$SEED_SCRIPT" ]; then
  case "$SCRIPT" in
    ui_regression*) SEED_SCRIPT="ui_seed.py" ;;
    *) SEED_SCRIPT="ui_full_seed.py" ;;
  esac
fi
"$PY" "$ROOT/scripts/$SEED_SCRIPT" > /tmp/pmtool_iso_seed.log 2>&1 || {
  echo "✗ 播种失败（${SEED_SCRIPT}）"; tail -20 /tmp/pmtool_iso_seed.log; exit 1
}

echo "→ 跑 $SCRIPT"
python3 "$ROOT/scripts/$SCRIPT"
code=$?

if [ $code -ne 0 ]; then
  echo "✗ 回归失败（exit ${code}）"
else
  echo "✓ 回归通过"
fi
exit $code
