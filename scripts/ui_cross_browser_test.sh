#!/usr/bin/env bash
# 跨浏览器验证：chromium / firefox / webkit 各跑一遍。
#
# 默认跑**深色与亮色**两个脚本 —— 颜色模式是最容易被 Safari / Firefox
# 挑出问题的领域：它们对 color-scheme、原生控件绘制、CSS 颜色合成的处理
# 与 Chromium 不一样。Chromium 通过不代表别的引擎通过。
#
# 深色与亮色都要跑：亮色是默认状态，深色是覆盖层。半透明底色叠在
# 不同底上时两边的对比度结论不同（实测 P1 药丸：亮色 3.75:1 不达标、
# 深色 6.15:1 达标），只测一边会漏掉另一半的问题。
#
# 加 --all 可跑**完整回归清单**（每个脚本 × 每个引擎）。
# 为什么要全清单：跨浏览器真正会分歧的是**原生控件、拖拽、日期选择、
# 模块加载时序**这些地方，不止颜色模式 —— 上一轮全清单跑下来就抓到
# WebKit 下「连续两次导航打断动态 import」的 CORS 与模块脚本加载失败。
#
# 三引擎串行跑（不是并发）：每个引擎要起一整套隔离栈
# （API + vite + 独立库），并发会抢 PostgreSQL 连接
#（max_connections=100，见 ui_regression_batch.sh 的说明）。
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
#   bash scripts/ui_cross_browser_test.sh --all           # 三引擎 × 完整清单
#   bash scripts/ui_cross_browser_test.sh --all firefox   # 单引擎 × 完整清单
#   bash scripts/ui_cross_browser_test.sh --all ui_board_kanban_test.py  # 指定脚本
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="${PMTOOL_BROWSER_OUT:-/tmp/pmtool_browser_logs}"
mkdir -p "$OUT_DIR"

# 解析参数：
#   --dark-only / --light-only  只跑深色 / 亮色（默认两种都跑）
#   --all                       跑完整回归清单
#   其余位置参数：引擎名或脚本名（脚本名以 ui_ 开头）
MODE="both"
ALL=0
ENGINES=()
SCRIPTS=()
for arg in "$@"; do
  case "$arg" in
    --dark-only) MODE="dark" ;;
    --light-only) MODE="light" ;;
    --all) ALL=1 ;;
    chromium|firefox|webkit) ENGINES+=("$arg") ;;
    ui_*.py) SCRIPTS+=("$arg") ;;
    *) echo "看不懂的参数：$arg" >&2; exit 2 ;;
  esac
done

if [ ${#ENGINES[@]} -eq 0 ]; then
  ENGINES=(chromium firefox webkit)
fi

# 从脚本头部注释里读出它要的种子（形如 PMTOOL_SEED_SCRIPT=ui_zero_seed.py）。
# 漏传的表现是「初始库内没有任何项目」这类与代码无关的失败（403）。
seed_for() {
  local f="$1"
  local s
  s=$(grep -o 'PMTOOL_SEED_SCRIPT=[a-z_]*\.py' "$f" 2>/dev/null | head -1)
  echo "${s#PMTOOL_SEED_SCRIPT=}"
}

# 完整清单：只跑断言型回归脚本。排除
#   ui_browser / ui_testkit / ui_full_sections  —— 壳与 helper，不是测试
#   *_seed.py                                     —— 播种
#   ui_copy_audit / ui_design_audit              —— 取证脚本，无 pass/fail 语义
#
# 用 while read 而不是 mapfile：macOS 自带的 /bin/bash 是 3.2，没有 mapfile
# （bash 4 才有）。用 /bin/bash 直接跑这个脚本时，mapfile 会「command not found」
# 然后清单为空 —— 表现为「--all 跑了 0 个脚本」还不报错，最难查的那种。
if [ "$ALL" -eq 1 ]; then
  ALL_SCRIPTS=()
  if [ ${#SCRIPTS[@]} -gt 0 ]; then
    ALL_SCRIPTS=("${SCRIPTS[@]}")
  else
    while IFS= read -r _s; do
      [ -n "$_s" ] && ALL_SCRIPTS+=("$_s")
    done < <(
      cd "$ROOT" && ls scripts/ui_*.py \
        | grep -vE "ui_browser|ui_testkit|ui_full_sections|helper|_seed\.py$|ui_copy_audit|ui_design_audit" \
        | xargs -n1 basename | sort
    )
  fi
fi

# 端口与库：每个**脚本**一套独立端口，引擎之间也不重叠。
#
# 为什么每个脚本都要独立端口：隔离库名由 API 端口派生（pmtool_verify_iso_<port>），
# 复用同一个端口对 = 同一个库，后一个脚本会把前一个的库 DROP 掉重建。
# 串行下虽然不至于出错，但上一个脚本的 vite 预构建缓存与端口锁的收摊时序
# 会和下一个脚本的建库/起服务叠在一起，flaky 率明显更高
# （实测 ui_fresh_lifecycle_test 的模态框离场等待偶发超时）。
# 每个脚本一套端口，库、端口锁、预构建缓存全都互不干扰。
#
# 引擎段也不重叠 —— 三个引擎同时跑（或与别人的验证并行）时，
# 撞端口会 DROP 掉对方正在用的库。
#   chromium 5900-6099 / firefox 6100-6299 / webkit 6300-6499
port_base="${PMTOOL_BROWSER_PORT_BASE:-5900}"
fail=0

# 引擎 → 端口段起点
port_base_for() {
  case "$1" in
    chromium) echo $((port_base)) ;;
    firefox)  echo $((port_base + 200)) ;;
    webkit)   echo $((port_base + 400)) ;;
    *)        echo $((port_base + 600)) ;;
  esac
}

for eng in "${ENGINES[@]}"; do
  eng_base=$(port_base_for "$eng")
  idx=0

  echo
  # 注意：$eng 后面紧跟中文括号 —— bash 的变量名允许非 ASCII，
  # 中文括号会被当成变量名的一部分，报 "eng: unbound variable"。用 ${} 断开。
  echo "=== ${eng}（端口段 ${eng_base}-$((${eng_base} + 199))）==="

  # 跑哪些脚本
  if [ "$ALL" -eq 1 ]; then
    MODE_SCRIPTS=("${ALL_SCRIPTS[@]}")
  else
    MODE_SCRIPTS=()
    case "$MODE" in
      dark) MODE_SCRIPTS=(ui_dark_mode_test.py) ;;
      light) MODE_SCRIPTS=(ui_light_mode_test.py) ;;
      both) MODE_SCRIPTS=(ui_dark_mode_test.py ui_light_mode_test.py) ;;
    esac
  fi

  for script in "${MODE_SCRIPTS[@]}"; do
    mode_name="${script#ui_}"
    mode_name="${mode_name%.py}"
    log="${OUT_DIR}/${eng}-${mode_name}.log"
    seed="$(seed_for "$ROOT/scripts/$script")"
    if [ -z "$seed" ]; then
      seed="ui_full_seed.py"
    fi

    # 这个脚本专属的端口对。端口被占就往后找：别把别人的验证搞挂
    #（CLAUDE.md 的隔离验证约定）。
    api_port=$((eng_base + idx))
    while [ $api_port -lt $((eng_base + 198)) ] && lsof -nP -iTCP:$api_port -sTCP:LISTEN >/dev/null 2>&1; do
      api_port=$((api_port + 2))
    done
    ui_port=$((api_port + 1))
    while lsof -nP -iTCP:$ui_port -sTCP:LISTEN >/dev/null 2>&1; do
      ui_port=$((ui_port + 1))
    done
    idx=$((idx + 2))

    PMTOOL_API_PORT="$api_port" \
    PMTOOL_UI_PORT="$ui_port" \
    PMTOOL_SEED_SCRIPT="$seed" \
    PMTOOL_BROWSER_ENGINE="$eng" \
      bash "$ROOT/scripts/ui_verify_isolated.sh" "$script" > "$log" 2>&1
    code=$?

    if [ $code -eq 0 ]; then
      # 两种输出格式：「通过 N 项」与「通过 N / 失败 M」（斜杠版）。
      # 「，」是中文逗号，用宽松的前半截更稳。
      echo "✅ $eng ${mode_name} 通过（$(grep -oE '通过 [0-9]+ (项|/)' "$log" | tail -1)）"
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
if [ "$ALL" -eq 1 ]; then
  echo "引擎 ${#ENGINES[@]} 个，脚本 ${#ALL_SCRIPTS[@]} 个，失败 $fail 个"
else
  echo "引擎 ${#ENGINES[@]} 个，模式 ${MODE}，失败 $fail 个"
fi
[ "$fail" -eq 0 ]
