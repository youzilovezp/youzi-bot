/**
 * 极简 API 客户端。
 *
 * 登录态只有一种：服务端签发的会话凭证 —— 后端登录时种下的 httponly
 * Cookie `pmtool_session`（credentials: 'include' 自动带上）。
 *
 * 曾经这里还会读 localStorage 里同名的 token 拼成 `Authorization: Bearer`。
 * 但登录流程已经不往 localStorage 写它了（存 localStorage 等于绕过 httponly
 * 的保护）；而残留的旧值在会话失效/重建库后会让每个请求都带上过期的
 * Authorization 头 → 后端优先认这个头返回 401，**登录成功也会被踢回登录页**。
 * 所以不再读它。
 *
 * 没有别的旁路。曾经这里在无 token 时会发 `X-User-Id` 头，那个头是客户端
 * 自报的身份，任何人改一下就能变成别人。
 */
const BASE = '/api'

/** 401 时的统一去处（路由层注册）：未登录不应该只当作一条接口错误。 */
let unauthorizedHandler = null
export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn
}

async function request(path, options = {}) {
  const { signal, ...rest } = options
  let res
  try {
    res = await fetch(`${BASE}${path}`, {
      ...rest,
      signal,
      // 带上 Cookie（后端登录时种的 pmtool_session）
      credentials: 'include',
      headers: {
        // FormData 由浏览器自己设 multipart 边界，不能覆盖成 JSON
        ...(rest.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
        ...(rest.headers || {}),
      },
    })
  } catch (e) {
    // AbortError 是我们主动取消（切筛选 / 离开页面），原样抛出交给调用方忽略
    if (e && e.name === 'AbortError') throw e
    // 网络层失败：不要把 "Failed to fetch" 直接扔给用户
    throw new Error('网络连接失败，请检查网络后重试')
  }
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = formatDetail(body.detail) || detail
    } catch {
      /* 忽略解析失败 */
    }
    const err = new Error(`${res.status} ${detail}`)
    err.status = res.status
    // 登录态失效（且不是登录相关接口自己报的）：交给路由层送登录页，
    // 否则页面只会渲一条「加载失败：401 未登录」+ 空表（人工复查指出）。
    if (res.status === 401 && !path.startsWith('/auth/')) {
      unauthorizedHandler?.()
    }
    throw err
  }
  return res.status === 204 ? null : res.json()
}

/**
 * 写请求的在途去重（前端幂等兜底）。
 *
 * 后端命令有状态机守卫（重复提交会 409），但台账类接口（建项目 / 登记文档 /
 * 记进展）没有幂等键。按钮连点两次就会产生两条记录。这里把「同一个 method + path
 * + body 且还没返回」的请求合并成一个 Promise，第二次拿到的是同一笔结果。
 * 只去重在途的，不缓存已完成的（业务上可能确实要连建两条同名数据）。
 */
const inFlightWrites = new Map()

function writeOnce(key, run) {
  if (inFlightWrites.has(key)) return inFlightWrites.get(key)
  const p = run().finally(() => {
    inFlightWrites.delete(key)
  })
  inFlightWrites.set(key, p)
  return p
}

/** 所有写接口走这里：方法 + 路径 + body 作为去重键。 */
function post(path, body) {
  const payload = body === undefined ? '{}' : JSON.stringify(body)
  return writeOnce(`POST ${path} ${payload}`, () =>
    request(path, { method: 'POST', body: payload })
  )
}

function del(path) {
  return writeOnce(`DELETE ${path}`, () => request(path, { method: 'DELETE' }))
}

/** 表单上传（multipart）：不走 JSON 头，让浏览器自己带 boundary。 */
function postForm(path, formData) {
  return request(path, { method: 'POST', body: formData, headers: {} })
}

/**
 * FastAPI 的错误 detail 有两种形状：
 *   - 字符串：业务错误（`{"detail":"工单不存在"}`）
 *   - 数组：422 校验错误（`[{loc:[...], msg:"..."}]`）
 * 直接拼成字符串会让用户看到「422 [object Object]」（功能测试发现），
 * 这里把数组拆成人看得懂的「字段: 原因」形式。
 */
function formatDetail(detail) {
  if (!detail) return ''
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const loc = Array.isArray(d.loc) ? d.loc.filter((x) => x !== 'body').join('.') : ''
        return loc ? `${loc}: ${d.msg}` : d.msg
      })
      .join('；')
  }
  return JSON.stringify(detail)
}

export const api = {
  health: () => request('/health'),
  // 登录（飞书 OAuth）
  loginUrl: (q = '') => request(`/auth/feishu/login${q}`),
  logout: () => request('/auth/logout', { method: 'POST' }),
  me: () => request('/auth/me'),
  authMode: () => request('/auth/mode'),
  /** 账号密码登录：服务端种 Cookie，返回的 token 备用（Cookie 优先） */
  login: (username, password) =>
    post('/auth/login', { username, password }),

  milestone: (id, target) => post(`/commands/milestone/${id}`, { target }),

  // 读接口都接一个可选的 signal：切筛选/离开页面时取消上一笔（见 useAsyncList）
  projects: (opts = {}) => request('/projects', opts),
  projectRounds: (id, opts = {}) => request(`/projects/${id}/rounds`, opts),
  rounds: (filter = 'all', opts = {}) =>
    request(`/rounds?filter=${filter}`, opts),
  followUps: (params = {}, opts = {}) => {
    const q = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v != null && v !== '')
    ).toString()
    return request(`/follow-ups${q ? `?${q}` : ''}`, opts)
  },
  followUpEvents: (id) => request(`/follow-ups/${id}/events`),
  audit: (entity, entityId) =>
    request(`/audit?entity=${entity}&entity_id=${entityId}`),

  // 缺陷管理（需求 1:N 缺陷；缺陷挂在需求文档下）
  defects: (params = {}, opts = {}) => {
    const q = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v != null && v !== '')
    ).toString()
    return request(`/defects${q ? `?${q}` : ''}`, opts)
  },
  createDefect: (body) => post('/defects', body),
  updateDefect: (id, body) => post(`/defects/${id}/update`, body),
  projectBoard: (id, opts = {}) => request(`/projects/${id}/board`, opts),
  projectTable: (id, opts = {}) => request(`/projects/${id}/table`, opts),
  updateProjectTable: (id, body) => post(`/projects/${id}/table/update`, body),

  // 看板（T5）
  /** 看板式任务统计（度量页「快速跟进」）：总数/已完成/到期/逾期 + 趋势 + 成员 */
  taskStats: (params = {}, opts = {}) => {
    const q = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v != null && v !== '')
    ).toString()
    return request(`/metrics/tasks${q ? `?${q}` : ''}`, opts)
  },
  /** 需求统计（度量页「需求」）：处理时长 / 打回次数与率 / 打回问题数与均值 */
  requirementStats: (params = {}, opts = {}) => {
    const q = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v != null && v !== '')
    ).toString()
    return request(`/metrics/requirements${q ? `?${q}` : ''}`, opts)
  },
  teamMetrics: (start, end, opts = {}) => {
    const q = new URLSearchParams()
    if (start) q.set('start', start)
    if (end) q.set('end', end)
    const qs = q.toString()
    return request(`/metrics/team${qs ? `?${qs}` : ''}`, opts)
  },
  personalFacts: (userId, start, end, opts = {}) => {
    const q = new URLSearchParams()
    if (start) q.set('start', start)
    if (end) q.set('end', end)
    const qs = q.toString()
    return request(`/metrics/personal/${userId}${qs ? `?${qs}` : ''}`, opts)
  },
  savedViews: (scope, opts = {}) =>
    request(`/saved-views${scope ? `?scope=${scope}` : ''}`, opts),
  createSavedView: (body) => post('/saved-views', body),
  deleteSavedView: (id) => del(`/saved-views/${id}`),

  // 项目台账（建项目 / 指派 / 里程碑 / 文档 / 流水 / 阻塞）
  users: (role) => request(`/users${role ? `?role=${role}` : ''}`),
  createProject: (body) => post('/projects', body),
  projectOverview: (id, opts = {}) => request(`/projects/${id}/overview`, opts),
  projectDocs: (id, opts = {}) => request(`/projects/${id}/docs`, opts),
  projectRequirements: (id, opts = {}) => request(`/projects/${id}/requirements`, opts),
  createRequirement: (id, body) => post(`/projects/${id}/requirements`, body),
  updateRequirement: (id, body) => post(`/requirements/${id}/update`, body),
  uploadRequirementDoc: (id, formData) => postForm(`/requirements/${id}/upload`, formData),
  createRequirementWithFile: (projectId, formData) =>
    postForm(`/projects/${projectId}/requirements/upload`, formData),
  deleteRequirement: (id) => post(`/requirements/${id}/delete`, {}),
  // 存量需求补一张卡片（需求 : 卡片 = 1 : 1；新需求建的时候已经自带）
  ensureRequirementCard: (id) => post(`/requirements/${id}/card`, {}),
  addDoc: (id, body) => post(`/projects/${id}/docs`, body),
  uploadDoc: (id, formData) => postForm(`/projects/${id}/docs/upload`, formData),
  docVersions: (projectId, docId, opts = {}) =>
    request(`/projects/${projectId}/docs/${docId}/versions`, opts),
  addDocVersion: (projectId, docId, body) =>
    post(`/projects/${projectId}/docs/${docId}/versions`, body),
  docVersionDetail: (projectId, docId, versionId, opts = {}) =>
    request(`/projects/${projectId}/docs/${docId}/versions/${versionId}`, opts),
  docVersionDiff: (projectId, docId, fromId, toId, opts = {}) =>
    request(
      `/projects/${projectId}/docs/${docId}/diff?from_id=${encodeURIComponent(fromId)}&to_id=${encodeURIComponent(toId)}`,
      opts
    ),
  projectProgress: (id, opts = {}) => request(`/projects/${id}/progress`, opts),
  addProgress: (id, body) => post(`/projects/${id}/progress`, body),
  assignDev: (projectId, body) => post(`/projects/${projectId}/assignments`, body),
  endAssignment: (id) => post(`/assignments/${id}/end`, {}),
  addMilestone: (projectId, body) => post(`/projects/${projectId}/milestones`, body),
  addBlocker: (projectId, body) => post(`/projects/${projectId}/blockers`, body),
  clearBlocker: (id) => post(`/blockers/${id}/clear`, {}),

  // 人员管理（仅 lead）
  adminUsers: (opts = {}) =>
    request(`/admin/users${opts.includeInactive ? '?include_inactive=true' : ''}`, {
      signal: opts.signal,
    }),
  createUser: (body) => post('/admin/users', body),
  updateUser: (id, body) => post(`/admin/users/${id}/update`, body),
  /** 设 / 取消管理员（任何角色成员都可以被设为管理员） */
  setAdmin: (id, isAdmin) => post(`/admin/users/${id}/admin`, { is_admin: isAdmin }),
  deactivateUser: (id) => post(`/admin/users/${id}/deactivate`, {}),
  activateUser: (id) => post(`/admin/users/${id}/activate`, {}),
  resetPassword: (id, body) => post(`/admin/users/${id}/password`, body),

  // 空间（我的团队，仅管理员）与看板设置（概览）
  spaces: (opts = {}) => request('/spaces', { signal: opts.signal }),
  /**
   * 我所属的空间（含里面的看板）：看板页「空间 / 项目」筛选的选项。
   * 不是管理接口 —— 只看自己在的空间，所以普通成员也能调。
   */
  mySpaces: (opts = {}) => request('/spaces/mine', { signal: opts.signal }),
  createSpace: (body) => post('/spaces', body),
  renameSpace: (id, name) => post(`/spaces/${id}/update`, { name }),
  deleteSpace: (id) => post(`/spaces/${id}/delete`, {}),
  addSpaceMember: (id, userId) => post(`/spaces/${id}/members`, { user_id: userId }),
  removeSpaceMember: (id, userId) => post(`/spaces/${id}/members/${userId}/remove`, {}),
  /** 把看板挪进 / 挪出空间（spaceId 传 null = 挪出） */
  setProjectSpace: (projectId, spaceId) =>
    post(`/projects/${projectId}/space`, { space_id: spaceId }),
  /** 关联看板负责人（管理员或空间创建者） */
  setBoardOwner: (projectId, pmId) =>
    post(`/projects/${projectId}/owner`, { pm_id: pmId }),
  /** 看板状态四档（暂无状态 / 正常进度 / 存在风险 / 偏离进度） */
  setBoardStatus: (projectId, status) =>
    post(`/projects/${projectId}/board-status`, { status }),

  // 测试执行记录（test_runs）
  recordTestRun: (body) => post('/test-runs', body),
  roundRuns: (roundId, opts = {}) => request(`/rounds/${roundId}/runs`, opts),
  projectTestCounts: (id, opts = {}) => request(`/projects/${id}/test-counts`, opts),

  // lead 纠错（仅 lead，必须填理由）
  /** 设工单截止日期（负责人本人或 pm/qa/lead）；null 表示清掉 */
  setFollowUpDue: (id, dueAt) =>
    post(`/commands/set-follow-up-due/${id}`, { due_at: dueAt }),
  correctFollowUp: (id, body) => post(`/commands/correct-follow-up/${id}`, body),
  correctRejectionTime: (id, body) =>
    post(`/commands/correct-rejection-time/${id}`, body),
  rejections: (params = {}, opts = {}) => {
    const q = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v != null && v !== '')
    ).toString()
    return request(`/rejections${q ? `?${q}` : ''}`, opts)
  },

  // 发送记录（通知只在指派时发，没有订阅矩阵）
  notificationOutbox: (params = {}, opts = {}) => {
    const q = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v != null && v !== '')
    ).toString()
    return request(`/notification/outbox${q ? `?${q}` : ''}`, opts)
  },
  retryNotification: (id) => post(`/notification/outbox/${id}/retry`, {}),

  // 四个命令（业绩字段只能经这些写入）
  createFollowUp: (body) => post('/commands/create-follow-up', body),
  submitAcceptance: (body) => post('/commands/submit-acceptance', body),
  rejectRound: (roundId, body) =>
    post(`/commands/reject-round?round_id=${roundId}`, body),
  passRound: (roundId) => post(`/commands/pass-round/${roundId}`, {}),
  /** 待处理 → 处理中（看板把卡片拖到「处理中」时调它） */
  startFollowUp: (id) => post(`/commands/start-follow-up/${id}`, {}),
  resolveFollowUp: (id, body = {}) => post(`/commands/resolve-follow-up/${id}`, body),
  verifyFollowUp: (id, body) => post(`/commands/verify-follow-up/${id}`, body),
  // 看板移动可逆：撤销上一次状态变更（理由必填，服务端会留审计）
  undoFollowUp: (id, body) => post(`/commands/undo-follow-up/${id}`, body),

  // 项目级成员：谁在这个项目里、是什么身份（权限随项目走）
  projectMembers: (projectId, opts = {}) =>
    request(`/project-members/${projectId}`, { signal: opts.signal }),
  addProjectMember: (projectId, body) =>
    post(`/project-members/${projectId}`, body),
  setProjectMemberRole: (projectId, userId, role) =>
    post(`/project-members/${projectId}/${userId}/role`, { role }),
  removeProjectMember: (projectId, userId) =>
    del(`/project-members/${projectId}/${userId}`),
}

export default api
