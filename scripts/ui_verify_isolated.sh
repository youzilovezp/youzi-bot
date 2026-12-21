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
# 库名跟端口绑，不跟进程绑：本机常有多个验证并行，各用各的端口，
# 库名也必须跟着端口分开，否则一套会把另一套的库删掉
# （表现为建库后突然「database does not exist」——是别人把库删了）。
# 用端口而不是进程号（$$）：进程号每次都变，脚本被强杀时 cleanup 不跑，
# 库里就留一堆孤儿库；按端口取名则重跑还是同一个名字，cleanup 一定收得掉。
# 端口本身保持稳定：ui_full_reset.sh 要按端口重启同一套服务。
# 要跑别的端口用 PMTOOL_UI_PORT / PMTOOL_API_PORT 指定。
#
# 默认端口不能是固定值（原来 UI=5273 / API=5800）：本机常有多个验证并行，
# 两套若撞在同一端口，第二套启动时会 kill -9 掉第一套的进程并 DROP 掉它的库
# —— 表现为跑到一半突然「database does not exist」，或者后端被踢掉后连接拒绝。
# 这里默认从一段空闲区间里各挑一个没被占用的端口，端口跟库名仍然一一对应，
# cleanup 照样收得掉；确实要固定端口时用 PMTOOL_UI_PORT / PMTOOL_API_PORT 指定。
# 端口空闲**不等于**这个端口能用：还要看同名库是不是已经被另一套占了。
# 两套并行启动时可能都看到 5800 端口空闲，于是都挑了 5800（库名由端口派生，
# 两套的库名也就撞成同一个），后启动的那套 DROP 掉先启动那套的库 ——
# 表现为「建库失败」或「database does not exist」。
#
# 只靠「检查再选」不够：两套同时启动时，可能都在对方占端口之前检查完，
# 于是都选到同一个端口（实测并行跑两套，两套都挑了 5800 与 5282）。
# 所以选端口要**原子地占住**：
#   - 用 mkdir 抢锁目录（mkdir 是原子的，只有一个能建成功）；
#   - 锁目录名带端口号，跨进程可见；
#   - cleanup 时删掉自己那两个锁目录。
# 锁的存活期靠 pid 文件判：进程没了锁就是残留的，可以抢（先删再试 mkdir）。
LOCK_DIR="${PMTOOL_ISO_LOCK_DIR:-/tmp/pmtool_iso_locks}"
mkdir -p "$LOCK_DIR"
# 锁里要记**主脚本**的 pid，不能用 $$：选端口是在命令替换（子 shell）里做的，
# bash 的 $$ 在子 shell 里是子 shell 自己的 pid，而它选完端口就退出了 ——
# 别的实例看锁里的 pid 已死，会当成残留锁抢走端口（实测会撞）。
# BASHPID 在子 shell 里是子 shell 的 pid，父 shell 里才是父的，也不对。
# 正确做法：把主脚本 pid 显式传进去，且必须 export ——
# 命令替换是子 shell，不继承未导出的普通变量（不 export 时子 shell 读到空值）。
export MAIN_PID=$$
port_is_free() {
  local p="$1" lock="$LOCK_DIR/port_$p"
  # 1) 端口没人监听
  lsof -tiTCP:"$p" -sTCP:LISTEN -P >/dev/null 2>&1 && return 1
  # 2) 同名库不存在（残留库会让 DROP/CREATE 序列出现奇异的连锁错误）
  if PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d postgres \
      -tAc "SELECT 1 FROM pg_database WHERE datname='pmtool_verify_iso_${p}'" \
      2>/dev/null | grep -q 1; then
    return 1
  fi
  # 3) 原子抢锁：锁目录里写着占用者的 pid；pid 不在了就是残留锁，删掉重抢
  if ! mkdir "$lock" 2>/dev/null; then
    local owner
    owner=$(cat "$lock/pid" 2>/dev/null || echo "")
    if [ -n "$owner" ] && kill -0 "$owner" 2>/dev/null; then
      return 1   # 活着的占用者，让给别人
    fi
    rm -rf "$lock" 2>/dev/null
    mkdir "$lock" 2>/dev/null || return 1
  fi
  echo "$MAIN_PID" > "$lock/pid"
  return 0
}
pick_free_port() {
  local base="$1" span="$2" p
  for ((p = base; p < base + span; p++)); do
    if port_is_free "$p"; then
      echo "$p"
      return 0
    fi
  done
  return 1
}
UI_PORT="${PMTOOL_UI_PORT:-$(pick_free_port 5273 200)}"
API_PORT="${PMTOOL_API_PORT:-$(pick_free_port 5800 200)}"
if [ -z "$UI_PORT" ] || [ -z "$API_PORT" ]; then
  echo "✗ 找不到空闲端口（5273-5472 / 5800-5999 都被占了）"; exit 1
fi
# UI 与 API 不能落在同一端口：两个服务抢同一个端口，vite 的 --strictPort
# 会直接退出，表现为 UI 起不来 / 回归跑到一半连接拒绝。
if [ "$UI_PORT" = "$API_PORT" ]; then
  echo "✗ UI 与 API 端口撞了（都是 ${UI_PORT}），请用 PMTOOL_UI_PORT / PMTOOL_API_PORT 指定"; exit 1
fi
SCRIPT="${1:-ui_full_regression.py}"
UI="http://127.0.0.1:${UI_PORT}"
API="http://127.0.0.1:${API_PORT}"

export PMTOOL_UI="$UI"
export PMTOOL_API="$API"
# 自己的种子文件：隔离库的 id 和共享库不同，不能共用一份。
#
# 路径要跟端口绑（不能是全局固定名）：本机常有多个验证并行，
# 共用一个种子文件时，后来者会覆盖前者的 id，后者的回归脚本拿着
# 别人的 id 去后端查就查不到（表现为 401/400、点不到「建项目」按钮）。
#
# 同样**无条件**自己定，不继承宿主环境里的同名变量：
# 残留的 PMTOOL_SEED_FILE 会让所有子实例共用一份种子，后来者覆盖前者的 id，
# 于是先跑的那套拿着别人的 id 去查后端 → 401/400、查无实据的失败。
if [ -n "${PMTOOL_SEED_FILE:-}" ] && [ "$PMTOOL_SEED_FILE" != "/tmp/pmtool_iso_seed_${API_PORT}.json" ]; then
  echo "⚠ 忽略外部的 PMTOOL_SEED_FILE=${PMTOOL_SEED_FILE}，本实例用 /tmp/pmtool_iso_seed_${API_PORT}.json"
fi
export PMTOOL_SEED_FILE="/tmp/pmtool_iso_seed_${API_PORT}.json"
# 同理，日志也按端口分开：共用一份会被对方的输出覆盖，排查时看到的是别人的栈。
if [ -n "${ISO_LOG_PREFIX:-}" ] && [ "$ISO_LOG_PREFIX" != "/tmp/pmtool_iso_${API_PORT}" ]; then
  echo "⚠ 忽略外部的 ISO_LOG_PREFIX=${ISO_LOG_PREFIX}，本实例用 /tmp/pmtool_iso_${API_PORT}"
fi
ISO_LOG_PREFIX="/tmp/pmtool_iso_${API_PORT}"
# 回归脚本内部会再调 scripts/ui_full_reset.sh 重建库。必须把端口和库名
# 传下去，否则它会按默认值去重建 pmtool_dev、并在 18000/5173 上另起一套
# 服务——跟这套隔离栈完全不是同一个库和端口，回归脚本再拿种子里的 id 去
# 后端查就查不到（表现为 400「成员不存在」）。
export PMTOOL_API_PORT="$API_PORT"
export PMTOOL_UI_PORT="$UI_PORT"
# ui_full_reset.sh 会杀掉本端口的旧服务再起新的（重建库时要重启）。
# 起的那两个新进程是它的子进程，外层脚本收摊时按 pid 杀杀不到它们 ——
# 表现为隔离验证跑完端口还占着，下次撞端口，攒一堆孤儿进程。
# 让它把 pid 写到这两个文件，外层 cleanup 一并收掉。
export PMTOOL_RESET_API_PIDFILE="${ISO_LOG_PREFIX}_reset_api.pid"
export PMTOOL_RESET_UI_PIDFILE="${ISO_LOG_PREFIX}_reset_ui.pid"
# 本机常有多个验证并行：库名跟端口绑，避免互相 DROP/CREATE 对方的库。
# （表现为建库后突然「database does not exist」——是别人把库删了。）
#
# 库名**无条件**自己定，不继承宿主环境里的同名变量。
# 以前是 ${PMTOOL_DB_NAME:-…}，于是宿主 shell 里残留的 PMTOOL_DB_NAME
# 会被所有子实例继承：它们的库名全都一样，互相 DROP（表现为跑到一半
# 「database does not exist」或 HTTP 500）。
# 端口是本脚本挑的、外部无从预知，库名跟着端口走就是天然的隔离；
# 要指定端口用 PMTOOL_UI_PORT / PMTOOL_API_PORT，库名会跟着变。
# 想手动用自己的库，走 ui_full_reset.sh（它自己读 PMTOOL_DB_NAME），
# 不经过这个脚本。
if [ -n "${PMTOOL_DB_NAME:-}" ] && [ "$PMTOOL_DB_NAME" != "pmtool_verify_iso_${API_PORT}" ]; then
  echo "⚠ 忽略外部的 PMTOOL_DB_NAME=${PMTOOL_DB_NAME}，本实例用 pmtool_verify_iso_${API_PORT}"
fi
export PMTOOL_DB_NAME="pmtool_verify_iso_${API_PORT}"
# 库名定了再拼连接串，顺序不能反
export DATABASE_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5433/${PMTOOL_DB_NAME}"
# 把宿主环境里的 PMTOOL_TEST_DSN 清掉：它是「后端单测用的库」，
# 和隔离验证的库是两回事。带着它跑，播种脚本会优先用它
# （ui_scroll_seed.py: DSN = PMTOOL_TEST_DSN or DATABASE_URL），
# 于是去连一个已经被删掉的测试库 —— 表现为
# 「database "pmtool_test_xxx" does not exist」，整个验证起不来。
# 单元测试要它，自己设回去即可。
unset PMTOOL_TEST_DSN

API_PID=""
UI_PID=""

cleanup() {
  # KEEP_STACK=1 时保留服务与库，供调试时手工连上去（用完自己收）。
  if [ "${KEEP_STACK:-0}" = "1" ]; then
    echo "→ KEEP_STACK=1：服务与库保留在 ${PMTOOL_DB_NAME}（UI=${UI} API=${API}）"
    return
  fi
  # 按 pid 收摊，不按端口收摊。
  #
  # 为什么不能按端口：端口是本机共享资源，并发的另一套验证可能刚好占着同一个
  # 端口（默认端口曾经是固定的 5273/5800），按端口 kill 会把**别人**的服务
  # 杀掉 —— 表现为对方跑到一半 Connection refused，或者库被 DROP 掉后
  # 突然「database does not exist」。现在端口默认自动选空闲的，且只杀
  # 自己拉起来的 pid，两套并行互不干扰。
  #
  # 用 kill -9 而不是 kill：SIGTERM 会让 uvicorn 走优雅关闭，
  # 脚本退出那一刻它可能还活着，下一次运行就撞上 “address already in use”。
  #
  # 杀整个进程组（负号 pid）：vite 是 `npx vite` fork 出来的，npx 父进程
  # 早就退出了，只杀它等于什么都没杀——真正的 vite 会变成 ppid=1 的孤儿
  # 继续占着端口，跑几次就攒下一堆孤儿 vite。进程组是 start_new_session
  # 建的，pgid == 记录下来的 pid。
  for pf in "${ISO_LOG_PREFIX}_api.pid" "${ISO_LOG_PREFIX}_ui.pid" \
            "${ISO_LOG_PREFIX}_reset_api.pid" "${ISO_LOG_PREFIX}_reset_ui.pid"; do
    if [ -f "$pf" ]; then
      pid=$(cat "$pf" 2>/dev/null)
      if [ -n "$pid" ]; then
        kill -9 -"$pid" 2>/dev/null || kill -9 "$pid" 2>/dev/null
      fi
      rm -f "$pf"
    fi
  done
  sleep 1
  wait 2>/dev/null
  # 验证库用完就删：留着会和别人的测试互相干扰
  PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d postgres \
    -c "DROP DATABASE IF EXISTS ${PMTOOL_DB_NAME};" >/dev/null 2>&1
  # 释放端口锁：留着会让后面重跑以为端口被占（锁里记的 pid 已经不在了，
  # 下一套会先删残留锁再抢，但少一道清理更干净）。
  rm -rf "$LOCK_DIR/port_${UI_PORT}" "$LOCK_DIR/port_${API_PORT}" 2>/dev/null
  # 本实例专属的 vite 预构建缓存（见 frontend/vite.config.js 的注释）：
  # 每次验证都会重新预构建，留着既占地方也没用（下次跑会重新生成）。
  rm -rf "${ISO_LOG_PREFIX}_vite_cache" 2>/dev/null
}
trap cleanup EXIT

echo "→ 建独立验证库 ${PMTOOL_DB_NAME}"
# 不再按端口赶人：端口可能是别人正在用的（默认端口曾固定），杀了对方的服务
# 就会让对方跑到一半连接拒绝。现在端口默认自动挑空闲的，真撞上了就换个端口，
# 而不是把对方踢掉。
# DROP DATABASE 有别的连接时会失败；有连接就得先踢掉（FORCE），
# 否则 DROP 静默失败、后面的 CREATE 撞上旧库，表现为怪异的连锁错误。
PGPASSWORD=postgres psql -h 127.0.0.1 -p 5433 -U postgres -d postgres \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
      WHERE datname = '${PMTOOL_DB_NAME}' AND pid <> pg_backend_pid();" >/dev/null 2>&1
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
cat > "${ISO_LOG_PREFIX}_api_run.py" <<'PY'
import os, subprocess, sys

# 进程命令行不能含 "uvicorn pmtool.api.app"：
# scripts/ui_full_reset.sh 会 `pkill -f "uvicorn pmtool.api.app"`，
# 那会连这套隔离验证一起杀掉（表现为回归跑到一半 Connection refused）。
# 办法：起一个只含 importlib 的小 runner，命令行里没有那个模式。
# runner 路径按端口分开：共用一个路径时，并发的两套会互相覆盖对方的
# runner 内容，表现为 API 起不来或起错端口。
runner = os.environ["PMTOOL_ISO_API_RUNNER"]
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
# SLA 类脚本要验证「刚提交的待验收轮次已超时」，默认 24 小时的 SLA 下
# 刚提交的轮次当然不超时 —— 之前靠调用者手工加 ACCEPTANCE_SLA_HOURS=0，
# 忘了加就 9 项全红。这里按脚本名自动注入，调用方不用记。
if os.environ.get("PMTOOL_ISO_SCRIPT", "").endswith("ui_test_sla.py"):
    env["ACCEPTANCE_SLA_HOURS"] = "0"
with open(os.environ["PMTOOL_ISO_API_LOG"], "wb") as log:
    proc = subprocess.Popen(
        [sys.executable, runner],
        cwd=os.environ["PMTOOL_ISO_ROOT"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env=env, start_new_session=True,
    )
# 把真实服务 pid 告诉父脚本：cleanup 按进程组收摊才不会误杀别人占用同端口的进程。
# start_new_session=True 时 pgid == pid，父脚本用 kill -9 -pgid 连组一起收。
with open(os.environ["PMTOOL_ISO_API_PIDFILE"], "w") as f:
    f.write(str(proc.pid))
PY
PMTOOL_ISO_API_PORT="$API_PORT" PMTOOL_ISO_ROOT="$ROOT" PMTOOL_ISO_SRC="$ROOT/src" \
  PMTOOL_ISO_API_LOG="${ISO_LOG_PREFIX}_api.log" \
  PMTOOL_ISO_API_RUNNER="${ISO_LOG_PREFIX}_api_entry.py" \
  PMTOOL_ISO_API_PIDFILE="${ISO_LOG_PREFIX}_api.pid" \
  PMTOOL_ISO_SCRIPT="$SCRIPT" \
  LOGIN_SUCCESS_REDIRECT="$UI/settings?login=ok" \
  "$PY" "${ISO_LOG_PREFIX}_api_run.py"

echo "→ 起 UI（${UI}）"
cat > "${ISO_LOG_PREFIX}_ui_run.py" <<'PY'
import os, subprocess

# 同理：ui_full_reset.sh 会 `pkill -f "vite --host"`，所以命令行里
# 不写 "--host"（写成 --host=127.0.0.1，模式就不匹配了）。
with open(os.environ["PMTOOL_ISO_UI_LOG"], "wb") as log:
    # VITE_CACHE_DIR：把依赖预构建缓存按实例隔离（见 frontend/vite.config.js
    # 的注释）。不隔离的话，本机多个 vite 实例会共用 node_modules/.vite，
    # 互相覆盖预构建产物 —— 表现为同一个依赖在不同实例里行为不一致
    # （实测 vue-draggable-plus 在一个实例里报 "Root element not found"）。
    env = {
        **os.environ,
        "VITE_API_TARGET": os.environ["PMTOOL_ISO_API"],
        "VITE_CACHE_DIR": os.environ["PMTOOL_ISO_VITE_CACHE"],
    }
    # 直接调本地 vite 二进制，不走 npx：npx 会做一次包解析（可能访问
    # registry / npm 缓存），在离线或受限环境里会以 exit 255 静默失败，
    # 表现为「服务没起来（ui=000）」且没有任何日志。仓库里已装好
    # node_modules/vite，直接 node 启动更确定也更快；确实没装才回退 npx。
    vite_bin = os.path.join(
        os.environ["PMTOOL_ISO_FE"], "node_modules", "vite", "bin", "vite.js"
    )
    cmd = (
        ["node", vite_bin, "--port", os.environ["PMTOOL_ISO_UI_PORT"],
         "--strictPort", "--host=127.0.0.1", "--bypass-lock"]
        if os.path.exists(vite_bin)
        else ["npx", "vite", "--port", os.environ["PMTOOL_ISO_UI_PORT"],
              "--strictPort", "--host=127.0.0.1", "--bypass-lock"]
    )
    proc = subprocess.Popen(
        cmd,
        cwd=os.environ["PMTOOL_ISO_FE"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log,
        env=env,
        start_new_session=True,
    )
# 记进程组 id：vite 本身可能再 fork 子进程（--bypass-lock 时会），
# 父进程退出后真正的 vite 会被 launchd 收养（ppid=1）留下来继续占端口
# （表现为隔离验证跑完端口不释放，跑多了攒下一堆孤儿 vite）。
#
# start_new_session=True 让子进程自成会话，进程组 id == proc.pid，
# 父脚本用 `kill -9 -<pid>` 就能连 npx 和 vite 一起收掉。
# 不要在这里试 os.killpg(proc.pid, 0)：那是往**子进程**的组里发信号，
# 它还没 exec 完、组可能还不存在，会抛 ProcessLookupError 把 pidfile 写漏。
with open(os.environ["PMTOOL_ISO_UI_PIDFILE"], "w") as f:
    f.write(str(proc.pid))
PY
PMTOOL_ISO_UI_PORT="$UI_PORT" PMTOOL_ISO_FE="$ROOT/frontend" PMTOOL_ISO_API="$API" \
  PMTOOL_ISO_UI_LOG="${ISO_LOG_PREFIX}_ui.log" \
  PMTOOL_ISO_UI_PIDFILE="${ISO_LOG_PREFIX}_ui.pid" \
  PMTOOL_ISO_VITE_CACHE="${ISO_LOG_PREFIX}_vite_cache" \
  "$PY" "${ISO_LOG_PREFIX}_ui_run.py"

echo "→ 播种"
# 空库要先跑迁移（seed 只写数据，不建表）。
#
# 迁移必须在 API 起来之前跑：API 启动时要连库，连不上会直接退出，
# 表现为「database does not exist」。
(cd "$ROOT" && DATABASE_URL="$DATABASE_URL" "$PY" -m alembic upgrade head) \
  > "${ISO_LOG_PREFIX}_migrate.log" 2>&1 || {
  echo "✗ 迁移失败"; tail -20 "${ISO_LOG_PREFIX}_migrate.log"; exit 1
}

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

# 等 vite 的**依赖预构建**跑完。
#
# 为什么要单独等：/ 返回 200 只说明 HTML 外壳出来了，依赖还在预构建。
# 这时候页面首屏会去等预构建产物，慢的那几秒就表现为
# 「登录态识别失败」「遮罩闪一下」这类假失败。
#
# 本实例的缓存目录是独立的（见 frontend/vite.config.js），每次验证
# 都要重新预构建一遍 —— 这段等待每次都会用到。
#
# 判据不用日志（vite v8 把预构建日志打在不同级别，不稳定），
# 直接看缓存产物：预构建完成才会写出 deps/_metadata.json
# 和各个依赖的产物文件。
curl -s -o /dev/null --max-time 30 "$UI/" >/dev/null 2>&1 || true
VITE_CACHE_DIR="${ISO_LOG_PREFIX}_vite_cache"
for _ in $(seq 1 60); do
  if [ -f "${VITE_CACHE_DIR}/deps/_metadata.json" ]; then
    break
  fi
  sleep 1
done

if [ "${api_ok:-000}" != "200" ] || [ "${ui_ok:-000}" != "200" ]; then
  echo "✗ 服务没起来（api=${api_ok} ui=${ui_ok}）"
  tail -20 "${ISO_LOG_PREFIX}_api.log" "${ISO_LOG_PREFIX}_ui.log"
  exit 1
fi

# 不同的回归脚本用不同的种子（ui_full_regression 用 ui_full_seed，
# ui_regression 用 ui_seed），按脚本名挑。
SEED_SCRIPT="${PMTOOL_SEED_SCRIPT:-}"
if [ -z "$SEED_SCRIPT" ]; then
  case "$SCRIPT" in
    ui_regression*) SEED_SCRIPT="ui_seed.py" ;;
    # 滚动回归要「多行工单」才滚得动，默认种子不够 → 用专用种子。
    ui_test_p2_scroll*) SEED_SCRIPT="ui_scroll_seed.py" ;;
    *) SEED_SCRIPT="ui_full_seed.py" ;;
  esac
fi
"$PY" "$ROOT/scripts/$SEED_SCRIPT" > "${ISO_LOG_PREFIX}_seed.log" 2>&1 || {
  echo "✗ 播种失败（${SEED_SCRIPT}）"; tail -20 "${ISO_LOG_PREFIX}_seed.log"; exit 1
}

echo "→ 跑 $SCRIPT"
# 用 $PY（项目 venv 的 python），不要硬编码 python3：playwright 只装在
# .venv 里，用系统 python3 会报 "No module named 'playwright'"。
#
# 认证契约类脚本（ui_login_flow_test.py）默认打 18000，那可能是本机另一套
# dev 栈（模式不同、库不同），断言会对着错误的部署失败。必须指到本实例。
PMTOOL_LOGIN_API="$API" "$PY" "$ROOT/scripts/$SCRIPT"
code=$?

if [ $code -ne 0 ]; then
  echo "✗ 回归失败（exit ${code}）"
else
  echo "✓ 回归通过"
fi
exit $code
