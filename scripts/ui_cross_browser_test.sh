#!/usr/bin/env bash
# 跨浏览器模式验证：chromium / firefox / webkit 各跑一遍深色与亮色。
#
# 为什么单独一个脚本：颜色模式是最容易被 Safari / Firefox 挑出问题的领域
# ——它们对 color-scheme、原生控件绘制、CSS 颜色合成的处理与 Chromium
# 不一样。Chromium 通过不代表别的引擎通过。
#
# 深色与亮色都要跑：亮色是默认状态，深色是覆盖层。半透明底色叠在
# 不同底上时两边的对比度结论不同（实测 P1 药丸：亮色 3.75:1 不达标、
# 深色 6.15:1 达标），只测一边会漏掉另一半的问题。
#
# 三引擎串行跑（不是并发）：每个引擎要起一整套隔离栈
# （API + vite + 独立库），并发会抢 PostgreSQL 连接
# （max_connections=100，见 ui_regression_batch.sh 的说明）。
#
# webkit = **Safari 的开源 WebKit**，不是真 Safari：
# Safari 独有的外壳行为（扩展、App Store、钥匙串）测不到，
# 但 CSS 颜色合成、color-scheme、原生表单控件渲染这些
# **Safari 最容易与其它浏览器分歧的地方**能测到 ——
# 而颜色模式恰好全靠这些。
#
# ⚠️ **必须在 agent 沙箱外跑**（用 eval 的 host 环境，别用 bash 工具）：
# Firefox 与 WebKit 启动时要写自己的安装目录
# （Firefox 的 sandbox extension issue file、WebKit 的 profile 目录），
# agent 沙箱只放行 workspace，于是报
# 「Could not find profile folder」或超时。
# Chromium 在沙箱里能跑（agent-infra 50e0c3f 已放行 mach-lookup）。
#
# 用法：
#   bash scripts/ui_cross_browser_test.sh                 # 三引擎 × 深色+亮色
#   bash scripts/ui_cross_browser_test.sh firefox         # 只跑指定引擎
#   bash scripts/ui_cross_browser_test.sh --dark-only     # 只跑深色
#   bash scripts/ui_cross_browser_test.sh --light-only    # 只跑亮色
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="${PMTOOL_BROWSER_OUT:-/tmp/pmtool_browser_logs}"
mkdir -p "$OUT_DIR"

# 解析参数：--dark-only / --light-only 只影响跑哪些模式；
# 其余位置参数是引擎名。
MODE="both"
ENGINES=()
for arg in "$@"; do
  case "$arg" in
    --dark-only) MODE="dark" ;;
    --light-only) MODE="light" ;;
    *) ENGINES+=("$arg") ;;
  esac
done

if [ ${#ENGINES[@]} -eq 0 ]; then
  ENGINES=(chromium firefox webkit)
fi

# 每个引擎一套独立的端口与库：串行跑也不该撞上别人在跑的验证。
port_base="${PMTOOL_BROWSER_PORT_BASE:-5900}"
idx=0
fail=0

for eng in "${ENGINES[@]}"; do
  api_port=$((port_base + idx * 2))
  ui_port=$((api_port + 1))
  idx=$((idx + 1))

  echo
  # 注意：$eng 后面紧跟中文括号 —— bash 的变量名允许非 ASCII，
  # 中文括号会被当成变量名的一部分，报 "eng: unbound variable"。用 ${} 断开。
  echo "=== ${eng}（api ${api_port} / ui ${ui_port}）==="

  # 端口被占就往后找：别把别人的验证搞挂（CLAUDE.md 的隔离验证约定）。
  p=$api_port
  while [ $p -lt $((port_base + 200)) ] && lsof -nP -iTCP:$p -sTCP:LISTEN >/dev/null 2>&1; do
    p=$((p + 2))
  done
  api_port=$p
  ui_port=$((p + 1))
  while lsof -nP -iTCP:$ui_port -sTCP:LISTEN >/dev/null 2>&1; do
    ui_port=$((ui_port + 1))
  done

  # 模式 → 脚本名
  SCRIPTS=()
  case "$MODE" in
    dark) SCRIPTS=(ui_dark_mode_test.py) ;;
    light) SCRIPTS=(ui_light_mode_test.py) ;;
    both) SCRIPTS=(ui_dark_mode_test.py ui_light_mode_test.py) ;;
  esac

  for script in "${SCRIPTS[@]}"; do
    mode_name="${script#ui_}"
    mode_name="${mode_name%_mode_test.py}"
    log="${OUT_DIR}/${eng}-${mode_name}.log"
    PMTOOL_API_PORT="$api_port" \
    PMTOOL_UI_PORT="$ui_port" \
    PMTOOL_SEED_SCRIPT="ui_full_seed.py" \
    PMTOOL_BROWSER_ENGINE="$eng" \
      bash "$ROOT/scripts/ui_verify_isolated.sh" "$script" > "$log" 2>&1
    code=$?

    if [ $code -eq 0 ]; then
      echo "✅ $eng ${mode_name} 通过（$(grep -o '通过 [0-9]* 项' "$log" | tail -1)）"
    else
      fail=$((fail + 1))
      echo "❌ $eng ${mode_name} 失败，日志在 $log"
      grep -E "❌" "$log" | head -8
      tail -5 "$log"
    fi
  done
done

echo
echo "=== 汇总 ==="
echo "引擎 ${#ENGINES[@]} 个，模式 ${MODE}，失败 $fail 个"
[ "$fail" -eq 0 ]
