/**
 * 极简 API 客户端。
 * 登录态：本期用 X-User-Id 头（飞书 OAuth 接入后换 session cookie）。
 */
const BASE = '/api'

function currentUserId() {
  return localStorage.getItem('pmtool_user_id') || ''
}

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-User-Id': currentUserId(),
      ...(options.headers || {}),
    },
  })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const body = await res.json()
      detail = body.detail || detail
    } catch {
      /* 忽略解析失败 */
    }
    throw new Error(`${res.status} ${detail}`)
  }
  return res.status === 204 ? null : res.json()
}

export const api = {
  health: () => request('/health'),
  loginUrl: () => request('/auth/feishu/login'),

  projects: () => request('/projects'),
  projectRounds: (id) => request(`/projects/${id}/rounds`),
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

  // 三个命令（业绩字段只能经这些写入）
  submitAcceptance: (body) =>
    request('/commands/submit-acceptance', { method: 'POST', body: JSON.stringify(body) }),
  rejectRound: (roundId, body) =>
    request(`/commands/reject-round?round_id=${roundId}`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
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
