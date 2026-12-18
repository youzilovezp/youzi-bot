# V2 验证报告：飞书 OAuth 登录可行性

> **状态更新（v2.4）**：本方案已从「默认登录方式」降为**备选**。
> 默认登录改为账号密码（`POST /api/auth/login`，默认 `admin/admin`）——
> 理由与实现见 `docs/01-solution-v2.md` §2.9。本文保留，作为将来接
> 真实飞书免密登录时的可行性依据。
>
> 验证日期 2026-12-17。任务：核对飞书 OAuth 流程、scope、user_info 端点，
> 判断登录方案是否可行、T0b 该申请哪些权限。
> **结论：可行，且比预期更省——不需要自写 `httpx-oauth` provider，官方 SDK 已自带。**
> 源码出处：`/tmp/pm-research/doc-fetch/v2_*.md`（本轮抓取的官方文档原文）。

---

## 0. 结论与对方案的修正

| 项 | 评审时的假设（`08` M2） | 实测结论 |
|---|---|---|
| 是否需要自写 OAuth provider | 需自写 `httpx-oauth` 子类，0.5 人天 | ❌ **不需要**。`larksuite/oapi-sdk-python` v1.9.0 自带完整 `authen` 模块 |
| 登录是否需要通讯录权限 | 以为要 `contact:*` | ❌ **不需要**。`user_info` 接口本身**无权限要求**，官方示例 scope 只有 `offline_access` |
| `open_id` 怎么来 | 以为要 `batch_get_id` 反查 | ✅ **登录流程第三步直接返回 `open_id`** |
| 权限清单 | 消息 + 通讯录 + OAuth + bitable | 消息 + `offline_access` + bitable（**通讯录权限可省**） |

**净效果**：T0b 提审的权限清单比评审时估计的更小（少一批通讯录权限，
提审被拒风险下降），T3 的 0.5 人天 OAuth provider 工作量**可以取消**。

---

## 1. 登录流程（官方四步）

来源：`v2_login-overview.md`

```
① 获取 code        GET https://accounts.feishu.cn/open-apis/authen/v1/authorize
② 换 user_access_token   POST https://open.feishu.cn/open-apis/authen/v2/oauth/token
③ 获取用户身份     GET  authen/v1/user_info  → 返回 open_id
④ 刷新 token       （可选，需 offline_access）
```

**准备工作**：开发者后台 → **安全设置** → 把接收 code 的页面地址加入【重定向 URL】。
（这一步容易漏，漏了会拿不到 code。）

### 1.1 第一步：授权页

来源：`v2_obtain-oauth-code.md`

| 参数 | 必填 | 说明 |
|---|---|---|
| `client_id` | 是 | AppID |
| `response_type` | 是 | 固定 `code` |
| `redirect_uri` | 是 | 需 URL 编码，**且必须在后台安全设置里登记** |
| `scope` | 否 | 空格分隔，区分大小写；**最多一次 200 个**；未在后台申请的权限会报 20027 |
| `state` | 否 | **务必校验，防 CSRF**（官方原文要求） |
| `code_challenge` | 否 | PKCE，可选增强 |

**关键事实**：
- `code` **有效期 5 分钟，且只能使用一次**。
- 在飞书客户端内打开网页应用可**免确认直接跳转**（用户体验好）。
- 用户拒绝时回跳带 `error=access_denied`，要处理。

### 1.2 第二步：换 token

来源：`v2_get-user-access-token.md`

| 项 | 值 |
|---|---|
| `grant_type` | 固定 `authorization_code` |
| `expires_in` | 示例 7200 秒，**非固定值——必须按响应实际值算，不要硬编码**（官方明确要求） |
| `refresh_token` | **仅在授予 `offline_access` 时返回**，且**只能使用一次** |
| `refresh_token_expires_in` | 示例 604800 秒，同样非固定 |
| token 长度 | 1–2KB，**官方建议预留 4KB 存储容量** |

**错误码（要处理的）**：

| 码 | 含义 | 处理 |
|---|---|---|
| 20010 | 用户没有应用使用权限 | 提示联系管理员开通 |
| 20027 | scope 含未在后台申请的权限 | 提审时把 scope 一次申请齐 |
| 20036 | grant_type 不支持 | 固定值，不应出现 |
| 20067 | scope 列表有重复 | 去重 |
| 20068 | scope 超出用户已授权范围 | 只能是授权时 scope 的子集 |

### 1.3 第三步：拿用户身份（这是最关键的一步）

来源：`v2_get.md`

**权限要求一栏写的是「无」** —— 调用该接口本身不需要申请任何权限。

**返回字段**：

| 字段 | 说明 | 权限要求 |
|---|---|---|
| `open_id` | 用户在应用内的唯一标识 | **无** ← 我们的 `user.feishu_open_id` 就用这个 |
| `union_id` | 同一 ISV 下所有应用相同 | 无 |
| `name` / `en_name` / `avatar_*` | 姓名与头像 | 无 |
| `user_id` | 用户 user_id | `contact:user.employee_id:readonly` |
| `email` / `enterprise_email` | 邮箱 | `contact:user.email:readonly` 等 |
| `mobile` | 手机号 | `contact:user.phone:readonly` |

**重要提醒（官方原文）**：`email` 与 `mobile` 是管理员导入的联系方式，
**未经过用户本人实时验证，不建议直接作为业务系统登录凭证**。
→ 我们的登录凭证只用 `open_id`，不用邮箱/手机号。

**推论**：登录只需要 `open_id` + `name` + `avatar`，这三个字段**都不需要额外权限**。
所以登录**不需要申请通讯录权限**。评审时我按「需要 `contact:user.base:readonly`」
准备清单，是过度准备。

### 1.4 第四步：刷新（可选）

需要 `offline_access` 权限，否则拿不到 `refresh_token`。
**我们的场景可能不需要**：登录只用于建立本系统会话，会话用自己的 JWT/session，
不需要长期持有飞书 `user_access_token`（通知走 `tenant_access_token`，是另一条线）。
→ **建议不申请 `offline_access`**，少一个权限、少一个提审风险点。
若后续要做「代表用户操作飞书文档」再补。

---

## 2. 官方 SDK 已自带，不需要自写 provider

实测 `larksuite/oapi-sdk-python` **v1.9.0** 的 `authen` 模块：

```
lark_oapi/api/authen/v1/version.py
├── access_token          # 换 token
├── oidc_access_token     # OIDC 版
├── oidc_refresh_access_token
├── refresh_access_token  # 刷新
└── user_info             # 拿用户身份
```

`AuthenService.v1` 下这五个能力齐备，model 层有完整的
`create_access_token_request_body` / `get_user_info_response_body` 等。

**含义**：`08` M2 里我写的「需自写 `httpx-oauth` 子类（`frankie567/httpx-oauth`，
184★）」**不成立**——用官方 SDK 直接调，省掉 0.5 人天，也少一个第三方依赖。

补充实测：`httpx-oauth` 仓库里**没有** feishu/lark provider，
GitHub 搜「httpx-oauth feishu」也无结果 → 走 SDK 是唯一合理路径。

---

## 3. 修正后的登录方案

### 3.1 推荐：飞书扫码/OAuth 登录（用官方 SDK）

```
用户点「飞书登录」
  → 重定向到 accounts.feishu.cn/open-apis/authen/v1/authorize
    （带 client_id / redirect_uri / state，scope 可留空或只带必要项）
  → 用户授权（飞书客户端内免确认）
  → 回调带 code（5 分钟有效、一次性）
  → 后端用 SDK 换 user_access_token
  → SDK 调 user_info 拿 open_id + name + avatar
  → 按 open_id 查/建 user 表记录
  → 签发本系统自己的 session/JWT（不持有飞书 token）
```

**优点**：
- 账号体系与飞书天然对齐，`feishu_open_id` 不用手工维护 → 消除 `08` 里
  「open_id 映射失败是长期运维负担」这个失败模式。
- 与通知共用同一个自建应用，不额外建应用。
- 不需要通讯录权限，提审面更小。
- 不持有飞书 token，无 token 刷新/过期运维负担。

**注意**：
- **必须先在后台安全设置里登记重定向 URL**，否则拿不到 code。
- `state` 必须校验（防 CSRF），官方明确要求。
- 登录只解决「谁进来」，**不解决「谁能看什么」**——权限仍按 `01` 的角色×动作矩阵走。

### 3.2 备选：邮箱 + 密码（fastapi-users 默认可用）

仅在飞书 OAuth 提审被拒或受限时的降级路径。代价：`feishu_open_id` 要手工关联，
通知的接收人映射会依赖人工维护。

**建议不做「先邮箱后飞书」**：那样用户表会经历一次 open_id 回填迁移。

### 3.3 用户首次登录的建号策略（待 T0 确认）

首次用飞书登录的用户，系统里还没有记录。两种处理：
- **白名单制**：只有 `user` 表里已存在的 open_id 才能登录（PM 预先录入）。
  安全、可控，**推荐**。
- **自动建号**：任何飞书用户都能登录并建号。方便但会失控。

我推荐白名单制——团队规模小（5–15 人），PM 预先录入成本很低。

---

## 4. 修正后的 T0b 权限清单

| 权限 | 用途 | 本期是否必需 |
|---|---|---|
| `im:message:send_as_bot` | 发通知（私聊 + 群 @） | ✅ 必需 |
| `bitable:app` | T9 需求台账镜像 | ⏸ 本期不做，**可后补** |
| ~~`contact:user.base:readonly`~~ | ~~登录取 open_id~~ | ❌ **不需要**（user_info 无权限要求） |
| ~~`contact:user.employee_id:readonly`~~ | ~~反查 user_id~~ | ❌ 不需要 |
| ~~`offline_access`~~ | ~~refresh_token~~ | ❌ 本期不需要（不持有飞书 token） |

**提审面比评审时估计的小很多** —— 只剩 1 个必需权限（消息）。
这直接降低提审被拒风险，也让「二次提审」的代价变小。

**结论：T0b 提审只需申请 `im:message:send_as_bot`（+ 可选 `bitable:app`）。**

---

## 5. 对人天与任务的影响

| 项 | `08` 评审值 | V2 后 | 说明 |
|---|---|---|---|
| T0b 飞书提审 | 0.75 人天 | **0.5 人天** | 权限清单缩小，核对工作量下降 |
| T3 登录实现 | 含 0.5 OAuth provider | **0.25 人天** | 用官方 SDK，不自写 provider |
| V2 本身 | 0.25 人天 | 0.25（已花） | 本报告 |
| **MVP 合计** | 17 人天 | **约 16.5 人天** | 区间 16–18 |

**T3 总人天**：评审时 4（含 OAuth 0.5）→ **3.75**。

---

## 6. V2 未能验证的（诚实标注）

1. **提审实际耗时与通过率** —— 文档只说流程，无法预判审核时长。
   仍是日历风险，T0b 必须第 1 周提。
2. **「飞书客户端内免确认直接跳转」的前提条件** —— 文档提到但未详述适用条件，
   实现时实测。
3. **open_id 的稳定性** —— 文档说它是「用户在应用内的唯一标识」。
   若应用迁移或重建，open_id 是否变化未核实。**白名单制能缓解这个问题**
   （重建应用后由 PM 重新录入即可）。
4. **企业是否已开通飞书 OAuth 能力** —— 取决于租户配置，需实际试一次。

---

## 7. 落地建议（下一步）

1. **T0 确认登录策略**：飞书 OAuth（推荐）+ 白名单建号制。
2. **T0b 只申请 `im:message:send_as_bot`**，`bitable:app` 等 T9 启动时再补。
3. **T3 登录实现约 0.25 人天**，用 `larksuite/oapi-sdk-python` 的 `authen.v1`，
   不引入 `httpx-oauth`。
4. **实现时注意四个坑**：重定向 URL 必须先登记、code 5 分钟一次性、
   `state` 必须校验、token 有效期按响应实际值不要硬编码。
