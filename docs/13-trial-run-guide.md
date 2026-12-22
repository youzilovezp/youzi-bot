# 试运行启动与录入说明（T8 交付）

> 面向第一次上手的人：怎么起、怎么录入、怎么验收、怎么对账。
> 依据：`docs/01-solution-v2.md`（方案 v2.3）、`docs/11-caliber-v1.md`（口径 v1）。

---

## 1. 三分钟起起来

```bash
cd <repo>
cp .env.example .env        # 端口/密码可改；飞书凭据留空也行（默认 mock）
docker compose up -d        # 起 PostgreSQL + 后端 + 前端
docker compose ps           # 三个容器都要 healthy
```

起来后：

| 入口 | 地址 |
|---|---|
| 前端页面 | http://localhost:18080 |
| 后端直连（调试用） | http://localhost:18000 |
| 健康检查 | http://localhost:18080/api/health |

> 端口为什么不是 8080：本机 `xerj` 占着 8080，默认改 18080（见 `docs/12-deploy-backup.md` 1.1）。

停止：`docker compose down`（加 `-v` 会删数据卷）。
看日志：`docker compose logs -f backend`。

---

## 2. 建号（第一步必做）

**默认登录方式是账号密码**（登录页输入账号 + 密码）。

首次部署跑迁移时（`alembic upgrade head`）已经建好四个账号，密码都是 `admin` ——
只建一次，后续重启/重新发布不会再建或覆盖：

| 账号 | 角色 |
|---|---|
| `admin` | 管理员（lead） |
| `sunhuaxiu` | 产品（pm） |
| `zhaoyuchun` | 测试（qa） |
| `xiaoquer` | 研发（dev） |

首次登录后请立刻改掉密码。要加人：管理员在「人员」页建号（没有注册入口）；
也可以在后台跑下面这段建号命令：

```bash
docker compose exec -T backend python -c "
import sys; sys.path.insert(0,'/app/src')
from pmtool.db import make_engine, make_session_factory
from pmtool.models import User
from pmtool.services.passwords import hash_password
S = make_session_factory(make_engine()); s = S()
s.add_all([
    User(name='张敏', role='pm',  username='zhangmin', password_hash=hash_password('pm123456')),
    User(name='李四', role='dev', username='lisi',     password_hash=hash_password('dev123456')),
    User(name='王芳', role='qa',  username='wangfang', password_hash=hash_password('qa123456')),
    User(name='李总', role='lead',username='lizong',  password_hash=hash_password('lead123456')),
])
s.commit(); print('ok')
"
```

拿到用户 id：

```bash
docker compose exec -T db psql -U postgres -d pmtool \
  -c "select id, name, role, username from users;"
```

> 密码只存 PBKDF2-HMAC-SHA256 派生值（`services/passwords.py`），
> 不存明文。`feishu_open_id` 仍可填，用于**通知接收人映射**（与登录无关）。

---

## 3. 登录与会话

### 3.1 飞书 OAuth（默认方式）

登录页点「用飞书登录」→ 整页跳飞书授权页 → 扫码 → 回来自动登录。

1. `GET /api/auth/feishu/login` → 拿 `authorize_url`、`state`、`redirect_uri`；
2. 浏览器整页跳 `authorize_url` → 飞书授权后回调
   `GET /api/auth/feishu/callback?code=&state=`；
3. 后端用官方 SDK `authen.v1`（client 已开 `enable_set_token`）换 token 并取
   `user_info`，白名单查到用户后**签发本系统 session token**（种 `pmtool_session`
   Cookie，并 302 回 `/settings?login=ok`）。

**白名单制**：`users.feishu_open_id` 里没预录的 open_id 直接拒（403），
不自动建号 —— 见 §2 建号。

**不持有飞书 token**（不申请 `offline_access`）。会话由本系统签发。

:::warning 回调地址必须先在飞书后台登记，否则登录页报错且后端日志看不出问题
开发者后台 → 应用 → 你的应用 → **安全设置 → 重定向 URL** → 添加
`http://127.0.0.1:18000/api/auth/feishu/callback`（本机调试地址）→ 保存。

没登记，浏览器跳授权页会看到 **「redirect_uri 请求不合法」**，
但那是**飞书返回的 JS 错误页、HTTP 200** —— 后端日志一条都没有，
从服务端看完全像「用户没点」。只有直接请求一次授权页、
从页面内嵌 JSON 里读 `code` 字段才知道是 `20029`。

自查：`scripts/feishu_health.py` 的「飞书 OAuth 登录」那一行会直接给出结论与要登记的地址。
:::

### 3.2 账号密码（备用方式）

登录页点「改用账号密码登录」展开表单：

```
POST /api/auth/login  {"username": "admin", "password": "admin"}
```

- 成功：签发本系统 session token，种 `pmtool_session` Cookie（httponly +
  samesite=lax，有效期默认 12 小时）；
- 失败：401，提示「账号或密码不正确」。**账号不存在与密码错的提示完全一样**，
  避免被枚举出有效账号；
- 停用（`active=false`）的账号不能登录。

密码校验：`services/passwords.py`，PBKDF2-HMAC-SHA256（20 万次迭代 +
每用户随机 salt），`hmac.compare_digest` 常量时间比较。库被 dump 也不等于明文密码。

### 3.3 会话通用机制

两种登录方式签发的是同一套会话：

1. 后续请求靠 Cookie（前端 `credentials: 'include'`）或
   `Authorization: Bearer <token>`；
2. `GET /api/auth/me` 查当前登录人；`POST /api/auth/logout` 吊销会话。

会话有效期默认 12 小时（`SESSION_TTL_HOURS`）。

`GET /api/auth/mode` 返回 `{"mock": bool, "feishu_ready": bool}`：
`feishu_ready` 为 false 时登录页会禁用飞书按钮并说明原因
（凭据没配就别让人点了才吃 400）。

### 3.4 本地 mock 登录（无飞书凭据时验证飞书链路）

mock 模式（默认 `FEISHU_MOCK=1`）下 code 是一次性随机串，所以要用
`?as_user=<feishu_open_id>` 指定以谁的身份登录（该 open_id 需已在 `users` 表）：

```
http://localhost:18080/api/auth/feishu/login?as_user=ou_me_pm
```

或直接用 curl 验证整条链：

```bash
ST=$(curl -s "http://localhost:18080/api/auth/feishu/login?as_user=ou_me_pm")
CODE=$(echo "$ST" | python3 -c "import json,sys,urllib.parse as u; print(u.parse_qs(u.urlparse(json.load(sys.stdin)['authorize_url']).query)['code'][0])")
STATE=$(echo "$ST" | python3 -c "import json,sys; print(json.load(sys.stdin)['state'])")
curl -s -c /tmp/ck.txt "http://localhost:18080/api/auth/feishu/callback?code=$CODE&state=$STATE" -H "Accept: text/html"
curl -s -b /tmp/ck.txt http://localhost:18080/api/auth/me
```

页面登录页有「用飞书登录」按钮（mock 模式下身份按库里的可用账号解析；
不要再把登录入口放在设置页：「用飞书登录」「刷新登录态」已按用户 2026-12-24 红框移除）。

### 3.5 接真实飞书

`.env` 里 `FEISHU_MOCK=0` + 填 `FEISHU_APP_ID` / `FEISHU_APP_SECRET`；
重定向 URL 必须是**绝对地址**且已在飞书后台登记，用
`FEISHU_REDIRECT_URI=https://<域名>/api/auth/feishu/callback` 指定
（不设时按 `PUBLIC_BASE_URL` 或请求 Host 自动拼）。

**本机应用实测状态**（2026-12-19 23:3x，用户加上机器人能力后复测）：

| 能力 | 权限 | 状态 |
|---|---|---|
| 换取 tenant_access_token | — | **可用** |
| 应用已授权的 API 权限 | `im:message:send_as_bot` | **已授权**（grant_status=1） |
| 机器人这个应用能力 | 「添加应用能力」+ 发布版本 | **已生效**（`bot/v3/info` 返回 code=0，机器人名 `you.zi`（open_id 见飞书后台，不写在文档里）） |
| 查通讯录拿 open_id | `contact:contact.base:readonly` / `contact:user.id:readonly` | **未批** → 拿不到成员 open_id |

**群消息不做**：产品决策是「飞书只做通知给指定的同事」= **只发私聊**，
不发群消息、不做群内 @ 人。所以 `im:chat:readonly` 权限不需要申请。

**现在唯一的缺口是「目标同事的 open_id」**，不是能力问题。拿 open_id 的三条路：

| 途径 | 代价 | 说明 |
|---|---|---|
| 飞书客户端复制 | 0 | 打开对方资料卡 → 「更多」→「复制 open_id」 |
| 飞书 OAuth 登录一次 | 0 | 登录走 `user_info`（**无权限要求**），回调里就带 open_id；`app.py:127` |
| 申请 `contact:user.id:readonly` | 一次提审 | 只给「按手机号/邮箱换 open_id」，比全量通讯录权限轻；接口 `contact/v3/users/batch_get_id` |

### 3.6 发出第一条真消息前要做的两件事（控制台操作）

官方文档（`im-v1_message_create.md` 的「前提条件」与
`bot/v3/info` 的注意事项）都写明：**应用需要开启机器人能力，开启能力后需要发布版本才能生效**。
没开就会报 `230006 Bot ability is not activated`；机器人能力没真正加上时
`bot/v3/info` 会报 `11205 app do not have bot`。

1. **开发者后台 → 应用 → 你的应用 → 左侧「应用功能 / 添加应用能力」→ 机器人 →「添加能力」**；
2. **应用发布 → 版本管理与发布 → 创建版本 → 发布**。

### 3.7 可用范围（`230013`）：配置齐全 ≠ 收件人可达

机器人能力开了、权限批了，**发给某个同事还是可能失败**，报
`230013 Bot has NO availability to this user` —— 那是**可用范围**没包含对方。

- 在「应用发布 → 版本管理与发布 → 创建版本」页面里，编辑**可用范围**，
  把要收通知的同事加进去，然后**再发布一次**（加范围也要发版才生效）；
- 也可能是管理员在管理后台把该成员设成了**禁用成员**。

### 3.8 自检脚本

仓库里有个自检脚本，一次把「凭据 / 权限 / 机器人能力 / OAuth 回调登记 / 真发一条」问清楚：

```bash
set -a && . ./.env && set +a
unset ALL_PROXY all_proxy   # 本机代理会让 httpx 走 SOCKS 而报错
# 数据库连接串：.env 里已经带了 PMTOOL_DB_*，后端/脚本会自己读。
# 端口跟本机 PostgreSQL 对（5433 是本机基建的映射端口，不是通用约定）。

.venv/bin/python scripts/feishu_health.py              # 只读：看状态 + 列出可测的人
.venv/bin/python scripts/feishu_health.py "同事姓名"      # 给这个人真发一条
.venv/bin/python scripts/feishu_health.py ou_xxxxxxx    # 或直接给 open_id 发
```

不带参数是**只读**探测；带参数会**真发消息**（有外部副作用，对方飞书里会收到）。

读法：

| 输出 | 含义 |
|---|---|
| 「能否发真消息：可以」+「发送自测：成功」 | 链路全通 |
| 「能否发真消息：可以」+「发送自测：失败 230013」 | 可用范围没包含对方（见 3.7） |
| 「机器人能力：未生效」 | 机器人能力没加上或版本没发布（见 3.6） |
| 「凭据：失败」 | `FEISHU_APP_ID` / `FEISHU_APP_SECRET` 不对 |
| 「飞书 OAuth 登录：未就绪」+ `20029` | 回调地址没在飞书后台登记（见 3.3） |
| 「找不到 X 的 open_id」 | 本地库里没有这个人的 open_id（见 3.5 的三条路） |

> **不要拿机器人自己自测**：机器人不是可用范围里的成员，
> 给它发一定报 `230013`，那是**假阴性**，不代表配置有问题。要发给真人。

**open_id 怎么来**：应用查不了通讯录（权限未批），所以由 PM/lead 从飞书后台
（成员管理页 → 成员详情 → 复制 open_id）拿到后手工填进 `users.feishu_open_id`。

**没有飞书凭据也能用**：账号密码是默认登录方式（登录页），飞书 OAuth 是备选。
凭据只有一种，服务端签发的会话（`Authorization: Bearer <token>` 或 Cookie `pmtool_session`）。
以前还有个 `X-User-Id` 头能直接当身份用（客户端自报，改一下就能变成别人），**已删除**。

### 3.9 命令行里怎么拿 token

```bash
# 账号密码登录换 token（每个角色一个）
tok() {
  curl -s -X POST http://localhost:18000/api/auth/login \
    -H "Content-Type: application/json" \
    -d "{\"username\":\"$1\",\"password\":\"$2\"}" | python3 -c "import json,sys;print(json.load(sys.stdin)['token'])"
}
DEV_TOKEN=$(tok lisi dev123456)
QA_TOKEN=$(tok wangfang qa123456)
PM_TOKEN=$(tok zhangmin pm123456)
LEAD_TOKEN=$(tok lizong lead123456)
```

之后所有请求都带 `-H "Authorization: Bearer $XX_TOKEN"`。

---

## 4. 录入闭环（照着做一遍就懂了）

完整链路：**PM 建项目并指派 → 研发提交验收 → 验收人判打回 → 研发修完提交复验
→ 验收人不通过 → 研发再修 → 验收人通过 → 第二轮提交 → 判通过**。

### 4.1 建项目 + 指派研发（PM）

本项目**没有**通用 CRUD 路由（业绩字段只能走命令），建项目/指派属基础台账，
试运行阶段可先用一条 SQL（后续如需界面再加）：

```bash
docker compose exec -T db psql -U postgres -d pmtool -c "
INSERT INTO projects (id, name, pm_id, created_at)
VALUES ('p-demo-1', '官网改版', (select id from users where role='pm' limit 1), now());

INSERT INTO dev_assignments (id, project_id, dev_id, role, assigned_at)
VALUES ('a-demo-1', 'p-demo-1',
        (select id from users where role='dev' limit 1), '主责', now());
"
```

### 4.2 提交验收（研发）

```bash
# 先按 3.6 登录换 token：DEV_TOKEN / QA_TOKEN / PM_TOKEN / LEAD_TOKEN
# 用户 id 仍要用于 assignee_id 这类字段
DEV_ID=<研发用户id>; QA_ID=<验收人id>
curl -s -X POST http://localhost:18000/api/commands/submit-acceptance \
  -H "Content-Type: application/json" -H "Authorization: Bearer $DEV_TOKEN" \
  -d '{"project_id":"p-demo-1","assignment_id":"a-demo-1"}'
# => {"round_id":"...","round_no":1}
```

### 4.3 判打回（验收人）：一轮一结论 + n 条问题

```bash
curl -s -X POST "http://localhost:18000/api/commands/reject-round?round_id=<round_id>" \
  -H "Content-Type: application/json" -H "Authorization: Bearer $QA_TOKEN" \
  -d '{
        "summary":"首轮打回",
        "reason_category":"功能缺陷",
        "issues":[
          {"title":"状态机死锁","severity":"P0","responsibility":"研发","assignee_id":"<研发id>"},
          {"title":"需求文档缺字段","severity":"P2","responsibility":"需求"}
        ]
      }'
# => {"round_id":"...","rejection_id":"...","follow_up_ids":["...","..."]}
```

责任归属在**问题级**；`origin_assignment_id` 自动记成当轮被验收的接手记录
（转手后接手人不背前任轮次）。

### 4.4 修复 → 提交复验（研发）

```bash
curl -s -X POST http://localhost:18000/api/commands/resolve-follow-up/<follow_up_id> \
  -H "Content-Type: application/json" -H "Authorization: Bearer $DEV_TOKEN" -d '{}'
# => status: 待确认
```

### 4.5 复验不通过 / 通过（验收人）

```bash
# 不通过（记「复验不通过」事件 → reopen_count 派生 +1）；原因必填，写进事件 payload
curl -s -X POST http://localhost:18000/api/commands/verify-follow-up/<follow_up_id> \
  -H "Content-Type: application/json" -H "Authorization: Bearer $QA_TOKEN" \
  -d '{"passed": false, "reason": "导出报表还是会缺最后一列"}'

# 通过（已关闭）
curl -s -X POST http://localhost:18000/api/commands/verify-follow-up/<follow_up_id> \
  -H "Content-Type: application/json" -H "Authorization: Bearer $QA_TOKEN" -d '{"passed": true}'
```

### 4.6 第二轮提交 → 判通过

```bash
curl -s -X POST http://localhost:18000/api/commands/submit-acceptance \
  -H "Content-Type: application/json" -H "Authorization: Bearer $DEV_TOKEN" \
  -d '{"project_id":"p-demo-1","assignment_id":"a-demo-1"}'
curl -s -X POST http://localhost:18000/api/commands/pass-round/<round_id> \
  -H "Authorization: Bearer $QA_TOKEN"
```

### 4.7 看结果

```bash
# 工单列表（含派生 reopen_count）
curl -s "http://localhost:18000/api/follow-ups?project_id=p-demo-1" -H "Authorization: Bearer $QA_TOKEN"
# 工单事件（追溯）
curl -s "http://localhost:18000/api/follow-ups/<fid>/events" -H "Authorization: Bearer $QA_TOKEN"
# 审计（业绩字段改动）
curl -s "http://localhost:18000/api/audit?entity=test_round&entity_id=<round_id>" -H "Authorization: Bearer $QA_TOKEN"
# 团队看板（口径版本 v1 + 计算时间）
curl -s "http://localhost:18000/api/metrics/team" -H "Authorization: Bearer $PM_TOKEN"
# 个人事实清单（无比率无排名）
curl -s "http://localhost:18000/api/metrics/personal/<研发id>" -H "Authorization: Bearer $DEV_TOKEN"
```

### 4.8 看板拖拽改状态（浏览器操作）

前端「快速跟进」默认就是**看板视图**（URL 不带 `?view=` 时也是看板），
把卡片拖到目标列就会调对应的状态机命令
（**不是**直接改字段），成功后重新拉列表，失败时弹错并回滚视图：

| 拖到哪一列 | 实际调的命令 |
|---|---|
| 待确认（仅从「处理中」） | `POST /api/commands/resolve-follow-up/{id}` |
| 已关闭（仅从「待确认」） | `POST /api/commands/verify-follow-up/{id}`（`passed: true`）|
| 处理中（仅从「待处理」） | `POST /api/commands/start-follow-up/{id}` |
| 处理中（仅从「待确认」） | `POST /api/commands/verify-follow-up/{id}`（`passed: false` + 必填 `reason`）|
| 待处理 | 无对应命令（状态机不支持回退），提示后回滚 |

> 修正（2026-12-18）：以前「处理中」一律映射到 `verify-follow-up(passed:false)`，
> 而那条命令只接受「待确认」来源，导致「待处理 → 处理中」在界面上必被 409 拒。
> 现在新增并提交了 `start-follow-up` 命令（待处理 → 处理中，权限与 resolve 一致：
> 被指派的研发 / 验收人 / lead），看板与表格视图都能走通。
> 状态机只有合法边可选：「改状态…」菜单只列出当前状态可达的目标列，
> 键盘用户不靠拖拽也能改状态。

非法转移（如「待处理」直接拖到「已关闭」）由服务端状态机拒绝（409），
前端弹提示并回滚视图；数据库不会出现结果。已浏览器实测：
拖到「待确认」后 `status=待确认`、`resolved_at` 写入、审计与事件均有落库。

**目标列的判定看的是鼠标落在哪一列（整列都是命中区）**，不看 SortableJS
自己判定的可拖放列表元素。后者高度只有卡片高（空列甚至是 0），会导致
两种坏情况：拖到空列中部直接回弹（静默无反应）、拖到列交界处被塞进相邻列
而发出错但合法的命令。现在列表容器撑满整列（`.list` min-height），
并按指针坐标找列；已实测四个列、每个 5 个纵向落点（40/80/120/170/250px）
发出的是同一列对应的命令，不再串列。

> 注：拖拽需要真实鼠标序列（Playwright 的 `dragTo` 对 SortableJS 不生效），
> 手测时按住卡片拖到目标列再松手。

### 4.9 看个人事实清单的数据范围（PM）

权限矩阵 1.1 的「PM ✔ 所管项目」不只是「能不能看」的门禁，也是 payload 的过滤范围：
研发同时接了多个 PM 的项目时，PM 只能看到**自己管的那些项目**的接手记录、
轮次与打回事实（`facts` / `rejected_items` 都过滤）。

```bash
curl -s "http://localhost:18000/api/metrics/personal/<研发id>" \
  -H "Authorization: Bearer $PM_ID_TOKEN"
```

- PM 与该研发**无任何共管项目** → 403；
- 有共管项目 → 200，但只包含 PM 自己管的项目（已实测：两个 PM 共事同一个研发时，
  各自只能看到自己的项目名与打回，互不泄露）；
- lead / qa / 研发自己 → 不限项目。

---

## 5. 权限速查（被拒返回 403）

| 动作 | 研发 | PM | 验收人 | lead |
|---|---|---|---|---|
| 提交验收 | ✔ 仅自己 assignment | ✔ 所管项目 | ✗ | ✔ |
| 判打回 / 判通过 | ✗ | ✗ | ✔ | ✔ |
| 复验（follow_up） | ✗ | ✗ | ✔ | ✔ |
| 纠错（改责任归属 / severity / resolved_at / verified_at） | ✗ | ✗ | ✗ | ✔ 且必填理由 |
| 纠 rejected_at（在 rejections 表） | ✗ | ✗ | ✗ | ✔ 走 correct-rejection-time |
| 指定 resolved_at / verified_at | ✗ | ✗ | ✗ | ✔ |
| 看团队指标 | ✗ | ✔ | ✔ | ✔ |
| 看个人事实清单 | ✔ 仅自己 | ✔ 所管项目 | ✔ | ✔ |

**业绩字段没有通用更新路由**：`PUT/PATCH /api/follow-ups/...` 一律 404，
只能走上面的命令；状态转移非法返回 409。

**业绩时间戳不能自己传**：`resolve-follow-up` / `verify-follow-up` 的
`resolved_at` / `verified_at` 只接受 lead；研发或验收人传了返回 403
（否则修复时长 / 返工周期可被伪造）。不传时命令自己取当前时间。

### 5.1 纠错（lead）

纠错不覆盖原值：新建一行 + 旧行标 `superseded_by` + 新行 `supersedes_id` 指回旧行。

**只能对当前有效行纠错**（响应里的 `follow_up_id` 就是它）。
对已经作废的行再纠会被 400 拒绝并告知当前有效行 id；
连续纠第二次请用上一次响应返回的 `follow_up_id`，不要用最初那个 id。

```bash
# 工单级纠错（责任归属 / severity / resolved_at / verified_at）
# 响应：{"follow_up_id": <当前有效行>, "superseded_by": 同, "previous_id": <被取代的行>,
#        "corrected_fields": [...]}
curl -s -X POST http://localhost:18000/api/commands/correct-follow-up/<follow_up_id> \
  -H "Content-Type: application/json" -H "Authorization: Bearer $LEAD_TOKEN" \
  -d '{"corrected_fields":{"responsibility":"需求"},"reason":"裁决：需求缺口"}'

# 再纠一次：拿上一步响应里的 follow_up_id
curl -s -X POST http://localhost:18000/api/commands/correct-follow-up/<上一步返回的 follow_up_id> \
  -H "Content-Type: application/json" -H "Authorization: Bearer $LEAD_TOKEN" \
  -d '{"corrected_fields":{"severity":"P2"},"reason":"严重度下调"}'

# rejected_at 在 rejections 表上，用单独的命令（不要把 rejected_at 传给上面那个）
curl -s -X POST http://localhost:18000/api/commands/correct-rejection-time/<rejection_id> \
  -H "Content-Type: application/json" -H "Authorization: Bearer $LEAD_TOKEN" \
  -d '{"rejected_at":"2026-01-05T00:00:00Z","reason":"手工时间错了"}'
```

纠错后的口径与追溯行为（已测）：

- 指标按**新记录**重算（`reopen_count` / 打回问题数 / 个人被打回次数都不会重复计数）；
- `reopen_count` 与事件时间线**跨整条纠错链**（旧行上的历史事件仍可见）；
- **链条不会分叉**：一条问题永远只有一行活跃记录（唯一 `superseded_by IS NULL`），
  上一次 lead 裁决不会被后续纠错静默撤销（命令层 + DB 触发器双重保障）；
- `status` / `result` **不能**经纠错改（只能走状态机命令）；
- 对**已作废的行**做任何操作（再纠 / 提交复验 / 复验）都返回 400 并指出当前有效行；
- 手写 SQL 改 `rejected_at` / 改 `superseded_by` 仍被不可变触发器拦住。

---

## 6. 自测（想复跑一遍）

```bash
# 后端单测（259 个）
.venv/bin/python -m pytest tests/ -q

# 端到端自测（对运行中的 compose 服务，自动造种子，可重复跑）
.venv/bin/python scripts/e2e_selftest.py

# 前端构建
cd frontend && npm run build
```

备份与恢复见 `docs/12-deploy-backup.md`。

---

## 7. 本期没做的（明确边界）

| 项 | 状态 |
|---|---|
| 需求台账多维表格镜像（T9） | 不进本期 |
| 真实业务数据试运行（T8 后半） | 留给用户手工做 |
| 建项目 / 指派的界面 | 本期用 SQL（业绩字段才有命令接口） |
