"""数据库连接串的集中解析。

为什么单独一个模块：仓库里到处散着 `127.0.0.1:5433` 这样的字面量 ——
源码默认值、alembic.ini、7 个脚本、6 个测试文件各写一份。改一次端口要动十几处，
漏一处就出现「后端连 A 库、种子写 B 库」这种难查的错。

而且 **5433 不是通用约定**：它是本机基建（agent-infra）的 PostgreSQL 映射端口。
别人 clone 下来，他的 PostgreSQL 要么在 5432（Homebrew / Docker 默认），
要么在别的端口。把 5433 焊死在源码里，等于告诉所有人「你得先把 PG 挪到 5433」。

所以规则收敛成一条：**所有连接串都从这里拼**，拼的顺序是

    DATABASE_URL（整条覆盖） → POSTGRES_* 分量拼装 → 默认值

分量来源（都是常见的环境变量名，Docker / CI / Homebrew 生态通用）：

| 变量 | 默认 | 说明 |
|---|---|---|
| `PMTOOL_DB_HOST` | `127.0.0.1` | 数据库主机 |
| `PMTOOL_DB_PORT` | `5433` | 数据库端口 |
| `PMTOOL_DB_USER` | `postgres` | 用户名 |
| `PMTOOL_DB_PASSWORD` | `postgres` | 密码 |
| `PMTOOL_DB_NAME` | `pmtool_dev` | 库名 |
| `PMTOOL_DB_URL` | — | `DATABASE_URL` 的别名 |

为什么默认端口仍是 5433 而不是 5432：5432 是 PostgreSQL 的标准端口，
但很多机器上已经被别的实例占了（Homebrew 的默认实例、别的容器映射）。
默认值改成 5432 反而更容易撞车。保持 5433 与本机现状一致，
同时**允许用环境变量改掉** —— 这才是别人 clone 后能跑起来的关键。

`POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` 也认：
那是 compose 与官方 PostgreSQL 镜像的通用变量名，
`docker-compose.yml` 已经用这三个拼 `DATABASE_URL`，两套保持一致。
优先级：`PMTOOL_DB_*` > `POSTGRES_*` > 默认值。
"""

from __future__ import annotations

import os

# 拼装后的默认开发库连接串。
# 保留成模块级常量是为了让「默认长什么样」只有一个定义处；
# 但**实际取值一律走 default_dsn()**，不要直接 import 这个常量 ——
# 它在 import 时就把环境变量读死了，之后再改 env 就来不及。
DEFAULT_DSN = "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_dev"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = "5433"
DEFAULT_USER = "postgres"
DEFAULT_PASSWORD = "postgres"
DEFAULT_DB_NAME = "pmtool_dev"


def _pick(*names: str, default: str) -> str:
    """按顺序取第一个非空的环境变量。

    `PMTOOL_DB_*` 优先于 `POSTGRES_*`：前者是本项目专用命名空间，
    不会和别的项目在同一台机器上互相干扰（`POSTGRES_PASSWORD` 是全局的）。
    """
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return default


def db_host() -> str:
    return _pick("PMTOOL_DB_HOST", default=DEFAULT_HOST)


def db_port() -> str:
    return _pick("PMTOOL_DB_PORT", default=DEFAULT_PORT)


def db_user() -> str:
    return _pick("PMTOOL_DB_USER", "POSTGRES_USER", default=DEFAULT_USER)


def db_password() -> str:
    return _pick("PMTOOL_DB_PASSWORD", "POSTGRES_PASSWORD", default=DEFAULT_PASSWORD)


def db_name() -> str:
    return _pick("PMTOOL_DB_NAME", "POSTGRES_DB", default=DEFAULT_DB_NAME)


def build_dsn(
    host: str | None = None,
    port: str | None = None,
    user: str | None = None,
    password: str | None = None,
    name: str | None = None,
) -> str:
    """拼一条 SQLAlchemy 连接串。

    密码里的特殊字符要转义 —— 否则密码含 `@` / `:` 时连接串会被截断，
    表现为「认证失败」这种看起来像密码错的错。

    用 `quote` 而不是 `quote_plus`：SQLAlchemy 的密码解码不把 `+` 还原成空格
    （实测 `p@ss word` 经 quote_plus 变成 `p%40ss+word`，解出来是 `p@ss+word`，
    多一个加号 → 认证失败）。`quote` 把空格编成 `%20`，两个方向都对。
    """
    from urllib.parse import quote

    h = host or db_host()
    p = port or db_port()
    u = quote(user or db_user(), safe="")
    pw = quote(password or db_password(), safe="")
    n = name or db_name()
    return f"postgresql+psycopg://{u}:{pw}@{h}:{p}/{n}"


def default_dsn() -> str:
    """当前生效的默认连接串（读环境变量）。"""
    return build_dsn()


def database_url() -> str:
    """最终生效的连接串：整条覆盖优先于分量拼装。

    覆盖项的别名有两个：`DATABASE_URL`（compose 与 CI 惯用）与
    `PMTOOL_DB_URL`（本项目专用，避免和别的项目抢同一个变量名）。
    `DATABASE_URL` 优先。
    """
    for name in ("DATABASE_URL", "PMTOOL_DB_URL"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return default_dsn()


__all__ = [
    "DEFAULT_DSN",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "DEFAULT_USER",
    "DEFAULT_PASSWORD",
    "DEFAULT_DB_NAME",
    "db_host",
    "db_port",
    "db_user",
    "db_password",
    "db_name",
    "build_dsn",
    "default_dsn",
    "database_url",
]
