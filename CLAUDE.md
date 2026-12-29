# CLAUDE.md

给在本仓库工作的 agent 的约定。**先读这里，再动手。**

## 仓库一句话

you.zi：把研发过程度量说清楚的小团队工具。后端 `src/pmtool/`（FastAPI + SQLAlchemy + PostgreSQL），
前端 `frontend/`（Vue 3 + Vite + naive-ui + vxe-table）。

- **文档说真话**：每条状态都要有可运行的证据（pytest 用例、真实浏览器回归、口径表手算对账）。
  没做的、只做了一半的、只在文档里设计过的，写明「缺口」，不写成「已实现」。
- **它写的是事实，不是评价**：个人层只出事实清单，不出比率、不排名。

---

## 提交与推送（唯一工作流）

**所有改动统一提交到 `master`，并推送到远端 `master`。** 不要开分支、不要开 PR。

```bash
git fetch youzi && git status --short          # 先看工作树，别急着 add
git add <自己改动的路径>                         # 只 add 自己的
git commit -m "..."
git push youzi master
```

- 远端是 `youzi`（`ssh://git@youzi/youzilovezp/youzi-bot.git`），`master` 的上游已配好，
  `git push` 即可。远端默认分支也是 `master`（`youzi/HEAD → master`）。
- **提交前先 `git fetch youzi && git log youzi/master..master`**：本机可能有多个 agent 同时在这个
  工作树上干活。先看清楚别人提交了什么，别把别人的半成品按自己的意思重写。
- **不要 `git add -A`**：那会把同一工作树上别人的改动一起提交。本机多 agent 并行时，
  只 add 自己改过的路径（`git status` 对着看）。
- 工作树不干净时**不要** `git reset` / `git checkout --` / `git stash` 别人的改动，那会毁掉他们正在做的事。
  只提交自己改过的行。

### 提交信息

Conventional Commits，**中文正文**：

```
type(scope): 一句话说清做了什么

- 关键改动点，每条一行
- 为什么这么做（尤其是与直觉相反的取舍）
```

`type` 取值（仓库现有分布）：`feat` `fix` `docs` `test` `chore` `style`。
`scope` 用模块名：`followup` `frontend` `backend` `repo` `undo` `auth` `brand` `readme` `infra`。

例子（取自本仓库真实历史）：

```
feat(followup): 快速跟进工单可点开详情，状态机收敛到一处

- 表格行与看板卡片都能打开工单详情弹窗；卡片补 role/tabindex 与键盘操作。
- 状态机从本页的一份副本收敛到 src/followUpState.js，与表格、弹窗、
  项目详情页共用同一张转移表；非法转移不再发给服务端。
```

**正文要点**：写「为什么」，不写「做了什么」的复述。仓库里的好例子会写清
「这不是计数器的 bug 而是派生字段」「两种口径不一样是刻意的」这类取舍。

### 提交粒度

一个提交 = 一件事。UI 改动、状态机重构、测试脚本通常分三次提交（仓库历史里就是这么分的）。
不要把无关改动混进来。

---

## 动手之前

### 先看验证命令

| 要验证什么 | 命令 |
|---|---|
| 后端单测 | `PMTOOL_TEST_DSN="postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_test_$$" .venv/bin/python -m pytest tests -q`（库不存在会自动建；**并发跑必须换库名**，见下） |
| 前端构建 | `cd frontend && npm run build` |
| 全量 UI 回归 | `bash scripts/ui_full_reset.sh && python3 scripts/ui_full_regression.py` |
| 单个 UI 脚本 | `python3 scripts/ui_stageN_*.py`（**跑之前必须重建库**，见下） |
| 隔离验证（不抢标准端口） | `bash scripts/ui_verify_isolated.sh [脚本名]`（自动选空闲端口；与别的验证并行时也可安全跑） |
| 需求驱动回归 | `python3 scripts/ui_requirement_regression.py` |

**回归脚本会消耗种子数据，每次跑之前必须重建数据库**（脚本里的 `reset_db()` 会做这件事）。

标准栈端口：后端 **18000**、前端 **18080**（docker compose）、开发模式前端 **5173**。
数据库有两个：docker compose 把 PostgreSQL 映射到 **55433**，而本机原生 PostgreSQL 跑在 **5433**。

**连接串的解析顺序**（`src/pmtool/dsn.py` 是唯一实现，shell 侧对应 `scripts/db_env.sh`）：
`DATABASE_URL` > `PMTOOL_DB_HOST`/`PORT`/`USER`/`PASSWORD`/`NAME` > 默认值（5433）。
**别在代码里再写死 `127.0.0.1:5433`** —— 5433 是本机基建的映射端口，
别人 clone 后 PostgreSQL 可能在 5432。要改端口用环境变量或 `.env`，
不是改源码。改默认值要同时改 `src/pmtool/dsn.py` 与 `scripts/db_env.sh`。

**本机 5433 上的库分三种，用途不重叠**：

| 库名 | 用途 | 谁能碰 |
|---|---|---|
| `pmtool_dev` | 开发库。`src/pmtool/dsn.py` 的默认库名指向它；不起 `DATABASE_URL` 的入口（起后端、跑 alembic、seed 脚本）都连它 | 只读写业务数据，**不要**跑测试 |
| `pmtool_test_$$` | 测试库。每个 pytest 进程用自己的一份（`PMTOOL_TEST_DSN` 指定） | `tests/conftest.py` 会 `DROP SCHEMA` 清库重建，跑完即可删 |
| `pmtool_verify_iso_<端口>` | 隔离验证库。`scripts/ui_verify_isolated.sh` 按端口临时建，跑完自动删 | 同上 |

`pmtool_test`（不带后缀）是 `tests/conftest.py` 的默认库名。**库不存在时 conftest 会自动建**，
所以不设 `PMTOOL_TEST_DSN` 直接跑 pytest 也能跑通（不用手动 CREATE DATABASE）。

**绝不要把 `PMTOOL_TEST_DSN` 指向 `pmtool_dev`**：conftest 第一件事就是 `DROP SCHEMA`，
会把开发库连同种子数据一起清空。

**本机常有多套验证并行**，除了 `git push` 之外也要注意：别打别人的服务。
隔离启动器会起冷端口跑自己的库，跑完自动删。冷端口是**自动挑的空闲端口**
（UI 从 5273 起、API 从 5800 起，各在 200 个端口内找），实际拿到的未必是这两个数；
库名由 API 端口派生，所以两套并行跑不会撞库。

#### 隔离验证的清理流程

隔离库「跑完自动删」的前提是启动器**正常收摊**。收摊是 `trap cleanup EXIT`：
SIGTERM 会触发，SIGKILL 不会。启动器被 `kill -9` 强杀时整段收摊不跑，
pidfile 里的 pid、隔离库、vite 全留下（vite 变 ppid=1 的孤儿继续占端口）。
手动清残留按下面三步，**顺序不能换**：

1. **先分辨「残留」和「在用」** —— 本机多套验证并行，正在用的库删了会让对方报
   `AdminShutdown` 和 `database "..." does not exist`。
   `pg_stat_activity` 看该库有无连接、`pgrep -f "ui_probe\|ui_regression\|ui_verify_isolated"`
   看有无验证在跑，两项都为空才算残留。清理脚本别写成「删掉所有 `pmtool_verify_iso_*`」，
   要按库名逐个来。
2. **杀进程（含孤儿）** —— 按 pidfile 杀进程组（负号 pid，`kill -9 -$p`），
   孤儿 vite 不在 pidfile 里，要按 cwd 认本仓的：
   `pgrep -f vite | while read p; do lsof -p $p -a -d cwd -Fn | grep -q youzi-bot && kill -9 $p; done`。
   **别只按端口杀** —— 本仓 vite 占的是随机冷端口，会漏；别的项目也有 vite，会误伤。
3. **再删库** —— 先 `pg_terminate_backend` 断掉残留连接，再
   `DROP DATABASE ... WITH (FORCE)`。静默的 `DROP` 失败会留下旧库，
   下次建库撞上，表现为怪异的连锁错误。

隔离启动器已经内置了这套保护：库名**无条件**由端口派生、不继承宿主环境的
`PMTOOL_DB_NAME`（否则多套并行会互相 DROP 对方的库），起栈时也会清掉同名旧库。

### 改后端之后

- 业绩字段（责任归属、严重度、修复/验证时间、打回时间）的写入**必须走命令接口 + 留审计**，
  不走通用 CRUD。lead 纠错**理由必填**，原记录保留并标作废，新记录用
  `superseded_by` / `supersedes_id` 形成纠错链。
- 状态流转走 `src/pmtool/state_machines.py` 里的状态机（`follow_up_can_transition` 等），
  别在 service 里手写状态判断表。
- 加表/改表要写 Alembic 迁移，**测试库用迁移建表**（不用 `create_all`），这样测试也覆盖真实迁移路径。

### 改前端之前

- 视觉规范来自 `taste/plane/`（从 Plane 反推的配色、字阶、组件状态、动效）。
  **做 UI 前先读那个画布的 `:root` 值与页首规则**，别凭印象定颜色字号。
  代码侧对应 `frontend/src/styles/plane.css` 与 `frontend/src/planeTheme.js`。
- 认证只用服务端签发的会话凭证（Bearer 或 Cookie）。
  **`X-User-Id` 旁路已彻底删除**，有测试锁死（`tests/test_t17_no_x_user_id_bypass.py`），别再加回来。
- 弹窗要能键盘操作、要有 `aria-label`、焦点态要看得见。

### 删功能（用户定：不用就删干净）

删一个功能要**一趟删到底**，不留「将来可能用」的半截：

| 层 | 要删什么 |
|---|---|
| 前端 | 按钮 / 入口、组件文件、`api/index.js` 里对应的方法、只服务它的 CSS 类与 token |
| 后端 | 路由、service 模块、model 类、写它的初始化代码（初始快照 / 回填之类） |
| 库 | 表用 Alembic 迁移删（`downgrade` 要能重建），不留空表 |
| 测试 | 对应的 pytest 文件 / 用例、UI 回归脚本里点它的断言（改成断言「它不在了」） |
| 文档 | `README.md`、`docs/*` 里描述它的话 |

- **不留无调用方的接口**：后端端点若只有测试在调、界面不调，就连端点一起删。
- **删完自查**：`rg` 关键词全仓（含 `scripts/`、`alembic/`），命中数应为 0；
  `frontend/src/api/index.js` 里不应有零调用方的方法；`frontend/src` 里不应有没人 import 的 `.vue`。
- 删了就是删了，**不要写「后端接口仍在，需要时再加回来」** —— 那正是上次留下一堆死代码的原因。

### 写测试之后

- `users.username` 有唯一约束。测试里造账号**用带随机后缀的名字**，
  否则上一轮残留（进程被强杀、库被别人共用）会让本轮插入直接 `UniqueViolation`，后面全挂。
- 清理自己造的数据时，**最后那句 `DELETE FROM users` 要有保护**：删不掉就明确失败，
  不静默留残留。参考 `tests/test_t18_undo_follow_up.py` 的 `_cleanup_users`。
- 新增测试要能抓住「用户真能看见的问题」，别测接线、别测源码文本、别写恒真断言。

---

## 常见坑

| 现象 | 原因 |
|---|---|
| UI 回归跑到一半 `Connection refused` | 有人跑了 `scripts/ui_full_reset.sh`，它的 `pkill` 会打到你 |
| 隔离验证跑到一半 `database "..." does not exist` | 另一套隔离验证用了**同样的默认端口**，启动时把你的库 DROP 了。端口现在自动选空闲的；手动指定时务必带 `PMTOOL_UI_PORT` / `PMTOOL_API_PORT` |
| `pytest` 报 `DeadlockDetected` / `DROP SCHEMA` 互锁 / 几百个 error | 两个 pytest 进程共用同一个测试库。**必须**给独立库：`PMTOOL_TEST_DSN="postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_test_$$" .venv/bin/python -m pytest tests -q` |
| `pytest` 报 `database "pmtool_test" does not exist` | 老版本的 conftest 不建库。**现在会自动建**，若仍报这个错说明 `PMTOOL_TEST_DSN` 指到了没有建库权限的库 |
| `UniqueViolation ... ix_users_username` | 测试库有上一轮的残留账号 |
| 单独跑全过、一起跑随机挂 | 两个进程共用同一个测试库。给隔离库起独立名字（`PMTOOL_TEST_DSN`） |
| 隔离验证跑完端口还占着、vite 进程越攒越多 | 启动器被 `kill -9` 强杀时收摊不跑（`trap cleanup EXIT` 只认 SIGTERM 不认 SIGKILL），pidfile 里的 pid 和 vite 全留下，vite 变 ppid=1 的孤儿。清理步骤见上面「隔离验证的清理流程」 |
| 清理残留时把别人正在跑的验证搞挂 | 清理脚本写成「删掉所有 `pmtool_verify_iso_*`」，把别人正在用的库也删了，对方报 `AdminShutdown` 和 `database "..." does not exist`。**先分辨「残留」和「在用」**再动手，步骤见上面「隔离验证的清理流程」 |
| 前端构建缺文件 | 有文件从未入库。`git status` 看一眼，别假设 HEAD 是完整的 |
| 改了前端代码，页面没变化（连硬刷新也没用） | **本机 vite 的文件监听不可靠**：vite 8（rolldown-vite）用 Rust 的 notify crate 走 macOS FSEvents mach service，agent 沙箱没放行那个 mach service，于是 vite 完全收不到文件变更、不重编译。`server.watch.watcher.usePolling` 不管用（rolldown 的 dev 监听不走 chokidar）。**改完前端代码必须重启 vite**。自查：`curl http://127.0.0.1:5173/src/xxx.vue` 看编译产物里有没有你的改动 |
| UI 脚本静默挂死（不发请求、连超时都不抛） | 多进程 Chromium 的 `new_page()` 永不返回：沙箱 profile 只放行了 `mach-register` 没放行 `mach-lookup`，network service 无限重启。根因已在沙箱侧修好（agent-infra `50e0c3f`，register 与 lookup 成对放行）；**本机 profile 要 `agent-stack install` 或手动同步 `~/.agents/agent-parity/agent_sandbox.py` 才生效**。**UI 脚本一律用 `ui_browser.launch_browser(p)`，不要再直接 `p.chromium.launch()`** —— 它默认多进程，并给起浏览器 / 开页面套了看门狗（`PMTOOL_BROWSER_TIMEOUT`，默认 60s）把挂死变成响亮的 `TimeoutError`；profile 还没更新的机器用 `PMTOOL_CHROMIUM_MODE=single` 走单进程兜底。详见 `docs/14-ui-review.md` 2026-12-25 那节 |

---

## 文档

改行为就要改文档，`README.md`（对外）、`docs/README.md`（内部分析与状态台账）、
`docs/11-caliber-v1.md`（指标口径，**铁律**）、`docs/14-ui-review.md`（UI 复查报告）。

口径变更必须升版本并记录原因。改了 UI 就更新 `docs/14-ui-review.md` 的遗留清单。
