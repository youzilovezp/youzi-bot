# 参与 you.zi 的开发

这份文档面向想改代码、报问题、提建议的人。
**上手跑起来**看 [README](README.md#快速开始)，这里只讲怎么改。

## 环境要求

| 依赖 | 版本 | 说明 |
|---|---|---|
| Python | ≥ 3.12 | `pyproject.toml` 里 `requires-python` 写死了 |
| Node.js | `^20.19.0 \|\| >=22.12.0` | vite 8 的硬要求；`frontend/.nvmrc` 里有具体版本 |
| PostgreSQL | ≥ 14 | 装在哪都行，端口用 `PMTOOL_DB_PORT` 指 |

不需要装数据库容器 —— 你机器上已有的 PostgreSQL 就行。

## 跑起来

```bash
# 1. Python 环境
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# 2. 前端依赖
cd frontend && npm install && cd ..

# 3. 数据库连接（按你的 PostgreSQL 改端口/密码）
cp .env.example .env
#    编辑 .env 里的 PMTOOL_DB_PORT / PMTOOL_DB_PASSWORD 等

# 4. 建表 + 起后端 + 起前端
.venv/bin/python -m alembic upgrade head
PORT=18000 .venv/bin/python -m pmtool    # 后端 18000（不设 PORT 时默认 8000）
cd frontend && npm run dev                # 前端 5173
```

> 后端默认监听 **8000**。前端 dev server 把 `/api` 代理到 `http://127.0.0.1:18000`，
> 所以要让后端跑在 18000 就得显式设 `PORT=18000`（或改 `frontend/vite.config.js` 里的
> `VITE_API_TARGET`）。

打开 http://localhost:5173 ，用 `admin` / `admin` 登录（首次登录请改掉密码）。

### 数据库连不上时

连接串的解析顺序是 **`DATABASE_URL` > `PMTOOL_DB_*` 分量 > 默认值**，
默认指向 `127.0.0.1:5433`（本机基建的映射端口，不是通用约定）。

改端口有三种方式，任选其一：

```bash
export PMTOOL_DB_PORT=5432                      # 改端口
export DATABASE_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5432/pmtool_dev"  # 整条覆盖
```

也可以直接改 `.env`（`.env` 会被后端、迁移、脚本、测试一起读到）。

## 跑测试

```bash
# 单元测试（529 条）
.venv/bin/python -m pytest -q

# UI 回归（真实浏览器，需要 playwright 的 chromium）
.venv/bin/python -m playwright install chromium
bash scripts/ui_verify_isolated.sh ui_test_sla.py
```

**并行跑测试必须用不同的库**。两个 pytest 进程共用一个库会互相 `DROP SCHEMA`，
表现为「单独跑全过、一起跑随机挂」：

```bash
PMTOOL_TEST_DSN="postgresql+psycopg://postgres:postgres@127.0.0.1:5433/pmtool_test_$$" \
  .venv/bin/python -m pytest -q
```

UI 回归用隔离启动器 `scripts/ui_verify_isolated.sh`：它自己挑冷端口、
建独立库（`pmtool_verify_iso_<端口>`）、跑完自动删，不碰你的开发库。

## 提交闸门（pre-commit）

仓库里有一份提交闸门 `.githooks/pre-commit`，**克隆后要自己装一次**（钩子不入库，
所以不会跟着 clone 自动生效）：

```bash
bash scripts/install_git_hooks.sh          # 装进 .git/hooks/
bash scripts/install_git_hooks.sh --check  # 只看装没装
```

它拦两件事：

| 暂存了什么 | 跑什么 |
|---|---|
| 任何 `.py` | `ruff check`（逐个文件喂**暂存内容**，不是工作树） |
| `frontend/src/**` 或 `frontend/tests/**` | `vitest run`（纯逻辑单测，毫秒级） |

三条设计约束：

- **只查暂存内容**（`git show :path`）。本机多 agent 共用工作树，别人未暂存的
  半成品不该拦你的提交。
- **工具找不到就失败**，不静默跳过 —— 静默跳过等于闸门又没了。
  ruff 在 `.[dev]` 里；vitest 靠 `cd frontend && npm install`。
- **装在 `.git/hooks/`，不设 `core.hooksPath`**。本机全局 hooksPath 指向
  secret-guard，它的 pre-commit 跑完 gitleaks 会 exec 仓库自己的
  `$git_dir/hooks/pre-commit` —— 装在那里是**追加**一道闸门；设本地 hooksPath
  会把密钥守卫整个顶掉。

逃生口：`git commit --no-verify`。闸门拦的是「明知有问题还提交」，
不是「明知道要跳过还跳过」—— 但用了就在提交信息里说清为什么。

## 代码约定

- **提交到 `master`，不要开分支、不要开 PR**（这是本项目的当前约定）。
- 提交信息用 Conventional Commits，正文写中文，重点写**为什么**：

  ```
  feat(followup): 快速跟进工单可点开详情，状态机收敛到一处

  - 表格行与看板卡片都能打开工单详情弹窗；卡片补 role/tabindex 与键盘操作。
  - 状态机从本页的一份副本收敛到 src/followUpState.js，与表格、弹窗、
    项目详情页共用同一张转移表；非法转移不再发给服务端。
  ```

- 前端视觉规范来自 `taste/plane/`（从 Plane 反推的配色、字阶、组件状态），
  代码侧对应 `frontend/src/styles/plane.css` 与 `frontend/src/planeTheme.js`。
  **改 UI 前先读那里的 `:root` 值**，别凭印象定颜色字号。
- 改后端：状态流转走 `src/pmtool/state_machines.py` 里的状态机，
  别在 service 里手写状态判断表；业绩字段（责任归属、严重度、修好/验收时间）
  的写入必须走命令接口 + 留审计，不走通用 CRUD。
- 加表/改表要写 Alembic 迁移。测试库用迁移建表（不用 `create_all`），
  这样测试也覆盖真实迁移路径。
- 认证只用服务端签发的会话凭证（Bearer 或 Cookie）。
  `X-User-Id` 旁路已删除，有测试锁死（`tests/test_t17_no_x_user_id_bypass.py`），
  别再加回来。

## 文档与代码要一致

改了行为就要改文档。这份仓库的规矩是「**文档说真话**」：

- 每条状态都要有可运行的证据（pytest 用例、真实浏览器回归、口径表手算对账）。
- 没做的、只做了一半的、只在文档里设计过的，写明「缺口」，不写成「已实现」。
- 指标口径改了必须升版本并记录原因（`docs/11-caliber-v1.md` 是铁律）。
- 改了 UI 就更新 `docs/14-ui-review.md` 的遗留清单。

## 报告问题

带上这几样，能省掉一轮来回：

- 你用的命令和完整输出；
- Python / Node / PostgreSQL 版本；
- 涉及哪个页面或接口；
- 是不是只在某台机器上出现。

## 许可

贡献的代码以 [Apache-2.0](LICENSE) 授权。
