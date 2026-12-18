/**
 * 极简 API 客户端。
 *
 * 登录态（两种，优先会话）：
 * 1. 会话 token（飞书 OAuth 登录后签发，存 localStorage；服务端支持 Bearer 与 Cookie）
 * 2. X-User-Id 头（本地验证用，无飞书凭据时）
 */
const BASE = '/api'

function currentUserId() {
  return localStorage.getItem('pmtool_user_id') || ''
}

function currentToken() {
  return localStorage.getItem('pmtool_session') || ''
}

async function request(path, options = {}) {
  const token = currentToken()
  const userHeaders = token
    ? { Authorization: `Bearer ${token}` }
    : { 'X-User-Id': currentUserId() }
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    // 带上 Cookie（飞书登录后后端种的 pmtool_session）
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...userHeaders,
      ...(options.headers || {}),
    },
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = formatDetail(body.detail) || detail
    } catch {
      /* 忽略解析失败 */
    }
    throw new Error(`${res.status} ${detail}`)
  }
  return res.status === 204 ? null : res.json()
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

  // 项目阶段（派生只读）
  projectStage: (id) => request(`/projects/${id}/stage`),
  milestone: (id, target) =>
    request(`/commands/milestone/${id}`, {
      method: 'POST',
      body: JSON.stringify({ target }),
    }),

  projects: () => request('/projects'),
  projectRounds: (id) => request(`/projects/${id}/rounds`),
  rounds: (filter = 'all') => request(`/rounds?filter=${filter}`),
  followUps: (params = {}) => {
    const q = new URLSearchParams(params).toString()
    return request(`/follow-ups${q ? `?${q}` : ''}`)
  },
  followUpEvents: (id) => request(`/follow-ups/${id}/events`),
  audit: (entity, entityId) =>
    request(`/audit?entity=${entity}&entity_id=${entityId}`),

  // 看板（T5）
  teamMetrics: (start, end) => {
    const q = new URLSearchParams()
    if (start) q.set('start', start)
    if (end) q.set('end', end)
    const qs = q.toString()
    return request(`/metrics/team${qs ? `?${qs}` : ''}`)
  },
  personalFacts: (userId, start, end) => {
    const q = new URLSearchParams()
    if (start) q.set('start', start)
    if (end) q.set('end', end)
    const qs = q.toString()
    return request(`/metrics/personal/${userId}${qs ? `?${qs}` : ''}`)
  },
  savedViews: (scope) =>
    request(`/saved-views${scope ? `?scope=${scope}` : ''}`),
  createSavedView: (body) =>
    request('/saved-views', { method: 'POST', body: JSON.stringify(body) }),
  deleteSavedView: (id) => request(`/saved-views/${id}`, { method: 'DELETE' }),

  // 项目台账（建项目 / 指派 / 里程碑 / 文档 / 流水 / 阻塞）
  users: (role) => request(`/users${role ? `?role=${role}` : ''}`),
  createProject: (body) =>
    request('/projects', { method: 'POST', body: JSON.stringify(body) }),
  projectOverview: (id) => request(`/projects/${id}/overview`),
  projectDocs: (id) => request(`/projects/${id}/docs`),
  addDoc: (id, body) =>
    request(`/projects/${id}/docs`, { method: 'POST', body: JSON.stringify(body) }),
  projectProgress: (id) => request(`/projects/${id}/progress`),
  addProgress: (id, body) =>
    request(`/projects/${id}/progress`, { method: 'POST', body: JSON.stringify(body) }),
  assignDev: (projectId, body) =>
    request(`/projects/${projectId}/assignments`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  endAssignment: (id) =>
    request(`/assignments/${id}/end`, { method: 'POST', body: '{}' }),
  addMilestone: (projectId, body) =>
    request(`/projects/${projectId}/milestones`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  addBlocker: (projectId, body) =>
    request(`/projects/${projectId}/blockers`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  clearBlocker: (id) =>
    request(`/blockers/${id}/clear`, { method: 'POST', body: '{}' }),

  // 三个命令（业绩字段只能经这些写入）
  submitAcceptance: (body) =>
    request('/commands/submit-acceptance', { method: 'POST', body: JSON.stringify(body) }),
  rejectRound: (roundId, body) =>
    request(`/commands/reject-round?round_id=${roundId}`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  passRound: (roundId) =>
    request(`/commands/pass-round/${roundId}`, { method: 'POST', body: '{}' }),
  resolveFollowUp: (id, body = {}) =>
    request(`/commands/resolve-follow-up/${id}`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  verifyFollowUp: (id, body) =>
    request(`/commands/verify-follow-up/${id}`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
}

export default api
