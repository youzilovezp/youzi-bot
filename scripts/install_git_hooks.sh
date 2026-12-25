#!/usr/bin/env bash
# 把 .githooks/ 里的闸门装进本仓库的 .git/hooks/。
#
# 为什么是 .git/hooks 而不是 core.hooksPath：
# 本机全局 core.hooksPath 指向 ~/.agents/git-hooks/secret-guard，它的 pre-commit
# 跑完 gitleaks 会 exec 仓库自己的 $git_dir/hooks/pre-commit。装在那里是**追加**
# 一道闸门；设本地 core.hooksPath 会把密钥守卫整个顶掉。
#
# 用法：
#   bash scripts/install_git_hooks.sh          # 安装 / 覆盖
#   bash scripts/install_git_hooks.sh --check  # 只看装没装，不改
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$ROOT/.githooks"
GIT_DIR="$(cd "$ROOT" && git rev-parse --path-format=absolute --git-common-dir)"
DEST="$GIT_DIR/hooks"

if [ "${1:-}" = "--check" ]; then
  rc=0
  for h in "$SRC"/*; do
    name="$(basename "$h")"
    if [ -x "$DEST/$name" ] && cmp -s "$h" "$DEST/$name"; then
      echo "✓ $name 已装且与 .githooks/$name 一致"
    elif [ -e "$DEST/$name" ]; then
      echo "✗ $name 存在但与 .githooks/$name 不一致（重跑本脚本覆盖）"; rc=1
    else
      echo "✗ $name 未安装"; rc=1
    fi
  done
  exit $rc
fi

mkdir -p "$DEST"
for h in "$SRC"/*; do
  name="$(basename "$h")"
  if [ -e "$DEST/$name" ] && ! cmp -s "$h" "$DEST/$name"; then
    cp "$DEST/$name" "$DEST/$name.bak.$(date +%Y%m%d%H%M%S)"
    echo "⚠ 已备份原有的 $name"
  fi
  cp "$h" "$DEST/$name"
  chmod +x "$DEST/$name"
  echo "✓ 装好 $name"
done

# 明确警告：不要用 core.hooksPath 装这个闸门
if [ -n "$(cd "$ROOT" && git config --local --get core.hooksPath || true)" ]; then
  echo "⚠ 本仓库设了本地 core.hooksPath=$(cd "$ROOT" && git config --local --get core.hooksPath)"
  echo "  它会顶掉全局的 secret-guard（密钥守卫）。建议 unset。"
fi

echo ""
echo "闸门已装：暂存的 .py 过 ruff，动了 frontend/src|tests 跑 vitest。"
echo "逃生口：git commit --no-verify"
