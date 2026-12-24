#!/usr/bin/env bash
# 数据库连接参数的共享解析。source 进脚本用，不要直接执行。
#
#   source "$(dirname "$0")/db_env.sh"
#   psql -h "$PMTOOL_DB_HOST" -p "$PMTOOL_DB_PORT" -U "$PMTOOL_DB_USER" ...
#
# 为什么要有这个文件：脚本里到处散着 `127.0.0.1:5433` 和 `postgres:postgres`，
# 改一次要动十几个地方，漏一处就出现「后端连 A 库、种子写 B 库」。
#
# 5433 不是通用约定 —— 它是本机基建（agent-infra）的 PostgreSQL 映射端口。
# 别人 clone 下来，他的 PostgreSQL 可能在 5432（Homebrew / 容器默认），
# 所以这里让它能被环境变量改掉。
#
# 变量与优先级（与 src/pmtool/dsn.py 保持一致）：
#   PMTOOL_DB_HOST     默认 127.0.0.1
#   PMTOOL_DB_PORT     默认 5433
#   PMTOOL_DB_USER     默认 postgres（也认 POSTGRES_USER）
#   PMTOOL_DB_PASSWORD 默认 postgres（也认 POSTGRES_PASSWORD）
#   PMTOOL_DB_NAME     默认 pmtool_dev（也认 POSTGRES_DB）
#
# shell 里没法直接读 Python 模块，所以这里手写一份。
# **两处要同步改**：改了 src/pmtool/dsn.py 的默认值就同步改这里的。

_pmtool_env_first() {
  # 取第一个非空的环境变量值
  #
  # 全部为空时 return 0（输出空串）而不是 return 1：
  # 调用方在 `set -e` 下用 `X="$(_pmtool_env_first ...)"` 赋值，
  # 函数 return 1 会让**整个脚本静默退出**（exit 1，一行输出都没有）——
  # 表现为「跑个脚本什么都没发生」，很难查。这里让它返回空串，
  # 由调用方自己的 `${VAR:-默认值}` 兜底。
  local v
  for v in "$@"; do
    if [ -n "${v:-}" ]; then
      printf '%s' "$v"
      return 0
    fi
  done
  printf ''
  return 0
}

PMTOOL_DB_HOST="${PMTOOL_DB_HOST:-127.0.0.1}"
PMTOOL_DB_PORT="${PMTOOL_DB_PORT:-5433}"
PMTOOL_DB_USER="$(_pmtool_env_first "${PMTOOL_DB_USER:-}" "${POSTGRES_USER:-}")"
PMTOOL_DB_PASSWORD="$(_pmtool_env_first "${PMTOOL_DB_PASSWORD:-}" "${POSTGRES_PASSWORD:-}")"
PMTOOL_DB_USER="${PMTOOL_DB_USER:-postgres}"
PMTOOL_DB_PASSWORD="${PMTOOL_DB_PASSWORD:-postgres}"

# PMTOOL_DB_NAME **不给默认值**。
# 给了就有坑：scripts/ui_full_reset.sh 的库名解析是
# 「优先 PMTOOL_DB_NAME，没给就从 DATABASE_URL 末段解析」——
# 这里一旦把默认值 pmtool_dev 填进去并 export，那条「从 DATABASE_URL 解析」
# 的分支就永远走不到，隔离验证（DATABASE_URL 指向 pmtool_verify_iso_<port>）
# 会去重建 pmtool_dev，库跟后端连的那个对不上。
# 需要默认库名时，调用方自己用 pmtool_dsn 的默认参数。
PMTOOL_DB_NAME="$(_pmtool_env_first "${PMTOOL_DB_NAME:-}" "${POSTGRES_DB:-}")"

export PGPASSWORD="$PMTOOL_DB_PASSWORD"
export PMTOOL_DB_HOST PMTOOL_DB_PORT PMTOOL_DB_USER PMTOOL_DB_PASSWORD PMTOOL_DB_NAME

# 拼一条 SQLAlchemy 连接串（密码里的特殊字符要转义，
# 否则密码含 @ 或 : 时连接串会被截断，表现为「认证失败」这种像密码错的错）
#
# 转义用 python3 的 urllib.parse.quote（不用 quote_plus：SQLAlchemy 的密码解码
# 不把 + 还原成空格，实测空格密码会变成多一个加号 → 认证失败）。
# macOS 自带 python3，这里用它只为转义，不引入额外依赖。
_pmtool_urlquote() {
  python3 -c 'import sys,urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$1"
}

pmtool_dsn() {
  local db_name="${1:-${PMTOOL_DB_NAME:-pmtool_dev}}"
  printf 'postgresql+psycopg://%s:%s@%s:%s/%s' \
    "$(_pmtool_urlquote "$PMTOOL_DB_USER")" "$(_pmtool_urlquote "$PMTOOL_DB_PASSWORD")" \
    "$PMTOOL_DB_HOST" "$PMTOOL_DB_PORT" "$db_name"
}

# 连维护库（postgres）执行 psql —— 用来建库/删库这类不能连目标库的操作
pmtool_psql_admin() {
  psql -h "$PMTOOL_DB_HOST" -p "$PMTOOL_DB_PORT" -U "$PMTOOL_DB_USER" -d postgres "$@"
}
