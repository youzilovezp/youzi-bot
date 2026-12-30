#!/usr/bin/env bash
# 回归编排：按每个脚本自己声明的种子跑，并发压到 2。
#
# 为什么并发只有 2：本机 PostgreSQL 的 max_connections 是 100，
# 每套隔离栈要占若干连接（API 连接池 + 播种 + 迁移 + 测试客户端）。
# 之前 39 个脚本同时跑，直接把库打爆，报
# "FATAL: sorry, too many clients already"，
# 表现为一堆脚本莫名其妙挂在「无控制台错误」这类与样式无关的断言上。
# 并发 2 稳，且总耗时仍然比串行快一倍。
#
# 种子：每个脚本头部注释里写了自己要哪种种子
# （PMTOOL_SEED_SCRIPT=...）。这里自动读出来带上，
# 免得手工调用时漏传 —— 漏了的表现是「初始库内没有任何项目」这类
# 与代码无关的失败。
#
# 用法：bash scripts/ui_regression_batch.sh [脚本名 ...]
# 不给参数就跑「本轮需要复跑」的清单。
#
# 只支持谷歌浏览器（2026-12-30 用户定），所以这里默认就是 chromium。
# 颜色模式的两条回归可以放进这个清单；要串行 + `--all` 全清单发现就单独调
# scripts/ui_regression_serial.sh（旧名 ui_cross_browser_test.sh）。
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="${PMTOOL_BATCH_OUT:-/tmp/pmtool_batch_logs}"
CONCURRENCY="${PMTOOL_BATCH_CONCURRENCY:-2}"
mkdir -p "$OUT_DIR"

# 本轮要跑的脚本。没给参数时用这个清单。
DEFAULT_SCRIPTS=(
  ui_acceptance_flow_test.py
  ui_board_add_card_space_test.py
  ui_board_kanban_test.py
  ui_board_table_1to1_test.py
  ui_card_defect_entry_test.py
  ui_create_follow_up_test.py
  ui_dark_mode_test.py
  ui_defects_test.py
  ui_due_date_test.py
  ui_e2e_click_master.py
  ui_followup_modal_sync_test.py
  ui_followup_modal_test.py
  ui_fresh_lifecycle_test.py
  ui_full_regression.py
  ui_login_flow_test.py
  ui_light_mode_test.py
  ui_onboarding_test.py
  ui_regression.py
  ui_removed_fields_test.py
  ui_requirement_regression.py
  ui_requirement_stats_test.py
  ui_role_matrix_test.py
  ui_roles_test.py
  ui_sample_data_test.py
  ui_saved_views_test.py
  ui_stage1_users.py
  ui_stage3_notify.py
  ui_stage4_correct.py
  ui_stage5_metrics.py
  ui_stage8b_undo.py
  ui_submit_acceptance_test.py
  ui_test_d3.py
  ui_test_d4.py
  ui_test_d5.py
  ui_test_d6.py
  ui_test_p2_c7.py
  ui_test_p2_scroll.py
  ui_test_personal_page.py
  ui_test_sla.py
  ui_workflow_e2e_test.py
  ui_zero_seed.py
)

if [ $# -gt 0 ]; then
  SCRIPTS=("$@")
else
  SCRIPTS=("${DEFAULT_SCRIPTS[@]}")
fi

# 从脚本头部注释里读出它要的种子（形如 PMTOOL_SEED_SCRIPT=ui_zero_seed.py）。
seed_for() {
  local f="$1"
  local s
  s=$(grep -o 'PMTOOL_SEED_SCRIPT=[a-z_]*\.py' "$f" 2>/dev/null | head -1)
  echo "${s#PMTOOL_SEED_SCRIPT=}"
}

run_one() {
  local script="$1" idx="$2"
  local name="${script%.py}"
  local seed
  seed=$(seed_for "$ROOT/scripts/$script")
  local ui=$((5240 + idx * 8))
  local api=$((5740 + idx * 8))
  local log="$OUT_DIR/${script}.log"
  if [ -n "$seed" ]; then
    (cd "$ROOT" && PMTOOL_SEED_SCRIPT="$seed" PMTOOL_UI_PORT="$ui" PMTOOL_API_PORT="$api" \
      bash scripts/ui_verify_isolated.sh "$script") > "$log" 2>&1
  else
    (cd "$ROOT" && PMTOOL_UI_PORT="$ui" PMTOOL_API_PORT="$api" \
      bash scripts/ui_verify_isolated.sh "$script") > "$log" 2>&1
  fi
  local rc=$?
  if [ $rc -eq 0 ]; then
    echo "PASS $script"
  else
    echo "FAIL $script (exit $rc)"
  fi
  return $rc
}

# 注意：$CONCURRENCY 后面必须紧跟非标识符字符。
# bash 的变量名允许非 ASCII，中文逗号会被当成变量名的一部分，
# 于是报 "CONCURRENCY: unbound variable"。用 ${} 明确断开。
echo "→ 并发 ${CONCURRENCY}，跑 ${#SCRIPTS[@]} 个脚本，结果在 ${OUT_DIR}"
idx=0
pids=()
for s in "${SCRIPTS[@]}"; do
  run_one "$s" "$idx" &
  pids+=($!)
  idx=$((idx + 1))
  # 并发数用数组长度判断，不维护单独的计数器。
  # 之前用普通变量计数，它在并发子进程里也可能被看到并写坏
  # （实测报过算术展开的语法错误，变量名被截断成半个词）。
  # 数组是每次 fork 时拷贝的快照，子进程改不到父进程的。
  while [ "${#pids[@]}" -ge "$CONCURRENCY" ]; do
    wait "${pids[0]}"
    pids=("${pids[@]:1}")
  done
done
for p in "${pids[@]}"; do wait "$p"; done

echo
echo "=== 汇总 ==="
pass=0
fail=0
for s in "${SCRIPTS[@]}"; do
  log="$OUT_DIR/${s}.log"
  if [ ! -f "$log" ]; then
    echo "SKIP ${s}（没跑起来）"
    fail=$((fail + 1))
  elif grep -q "✗ 回归失败" "$log"; then
    echo "FAIL $s"
    fail=$((fail + 1))
  elif grep -q "回归通过" "$log"; then
    pass=$((pass + 1))
  else
    echo "SKIP ${s}（没跑到结论）"
    fail=$((fail + 1))
  fi
done
echo "通过 $pass / 失败 $fail / 共 ${#SCRIPTS[@]}"
[ "$fail" -eq 0 ]
