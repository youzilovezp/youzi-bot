/**
 * 接口层：请求怎么发、错误怎么变成人话。
 *
 * 这三件事都是用户直接看到的：
 *   - 422 校验错误曾显示成「422 [object Object]」；
 *   - 按钮连点两次会建出两条记录（台账类接口后端没有幂等键）；
 *   - 登录态失效时页面只渲一条「加载失败：401 未登录」+ 空表。
 */
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'

import { api, setUnauthorizedHandler } from '../src/api/index.js'

const json = (body, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  statusText: `HTTP ${status}`,
  json: async () => body,
})

const errRes = (status, body) => ({
  ok: false,
  status,
  statusText: `HTTP ${status}`,
  json: async () => body,
})

let fetchMock

beforeEach(() => {
  fetchMock = vi.fn(async () => json({ ok: true }))
  vi.stubGlobal('fetch', fetchMock)
  setUnauthorizedHandler(null)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

const lastCall = () => fetchMock.mock.calls.at(-1)

describe('错误文案', () => {
  test('业务错误原样带出服务端那句话', async () => {
    fetchMock.mockResolvedValueOnce(errRes(400, { detail: '工单不存在' }))
    await expect(api.startFollowUp('f1')).rejects.toThrow('400 工单不存在')
  })

  test('422 校验错误拆成「字段: 原因」，不是 [object Object]', async () => {
    fetchMock.mockResolvedValueOnce(
      errRes(422, {
        detail: [
          { loc: ['body', 'title'], msg: '字段不能为空' },
          { loc: ['body', 'severity'], msg: '不是合法严重度' },
        ],
      }),
    )
    await expect(api.createDefect({})).rejects.toThrow(
      '422 title: 字段不能为空；severity: 不是合法严重度',
    )
  })

  test('loc 里没有 body 之外的层级时只给原因', async () => {
    fetchMock.mockResolvedValueOnce(errRes(422, { detail: [{ loc: ['body'], msg: '请求体不合法' }] }))
    await expect(api.createDefect({})).rejects.toThrow('422 请求体不合法')
  })

  test('错误体不是 JSON 时退回状态文本，不崩', async () => {
    fetchMock.mockResolvedValueOnce({
      ok: false,
      status: 500,
      statusText: 'Internal Server Error',
      json: async () => {
        throw new Error('not json')
      },
    })
    await expect(api.health()).rejects.toThrow('500 Internal Server Error')
  })

  test('网络层失败说人话，不把 Failed to fetch 扔给用户', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(api.health()).rejects.toThrow('网络连接失败，请检查网络后重试')
  })

  test('主动取消（切筛选 / 离开页面）原样抛出，调用方好忽略', async () => {
    const abort = new Error('aborted')
    abort.name = 'AbortError'
    fetchMock.mockRejectedValueOnce(abort)
    await expect(api.projects()).rejects.toBe(abort)
  })

  test('错误对象带 status，调用方能按状态码分支', async () => {
    fetchMock.mockResolvedValueOnce(errRes(409, { detail: '状态转移非法' }))
    await api.startFollowUp('f1').catch((e) => {
      expect(e.status).toBe(409)
      expect(e.message).toBe('409 状态转移非法')
    })
    expect.assertions(2)
  })
})

describe('登录态失效', () => {
  test('业务接口 401 交给路由层送登录页', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fetchMock.mockResolvedValueOnce(errRes(401, { detail: '未登录' }))
    await expect(api.projects()).rejects.toThrow('401 未登录')
    expect(handler).toHaveBeenCalledTimes(1)
  })

  test('登录接口自己报的 401 不触发跳转（否则登录页会自己跳自己）', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    fetchMock.mockResolvedValueOnce(errRes(401, { detail: '账号或密码不对' }))
    await expect(api.login('u', 'bad')).rejects.toThrow('401 账号或密码不对')
    expect(handler).not.toHaveBeenCalled()
  })
})

describe('写请求在途去重', () => {
  test('同一个 method + path + body 连点两次只发一笔', async () => {
    let resolve
    fetchMock.mockImplementationOnce(() => new Promise((r) => (resolve = r)))
    const body = { title: '同名需求' }
    const p1 = api.createRequirement('p1', body)
    const p2 = api.createRequirement('p1', body)
    resolve(json({ id: 'r1' }))
    await expect(p1).resolves.toEqual({ id: 'r1' })
    await expect(p2).resolves.toEqual({ id: 'r1' })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  test('body 不同就是两笔（不能把两条不同数据合并）', async () => {
    fetchMock.mockResolvedValue(json({ id: 'r' }))
    await Promise.all([
      api.createRequirement('p1', { title: 'A' }),
      api.createRequirement('p1', { title: 'B' }),
    ])
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  test('path 不同就是两笔', async () => {
    fetchMock.mockResolvedValue(json({ id: 'r' }))
    await Promise.all([api.createRequirement('p1', {}), api.createRequirement('p2', {})])
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  test('只去重在途的：上一笔回来后再点仍会发新请求', async () => {
    fetchMock.mockResolvedValue(json({ id: 'r' }))
    await api.createProject({ name: '甲' })
    await api.createProject({ name: '甲' })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  test('在途那笔失败后，同键的下一笔还能再发（不会永久卡住）', async () => {
    fetchMock.mockResolvedValueOnce(errRes(500, { detail: '炸了' }))
    await expect(api.createProject({ name: '甲' })).rejects.toThrow('500 炸了')
    fetchMock.mockResolvedValueOnce(json({ id: 'p1' }))
    await expect(api.createProject({ name: '甲' })).resolves.toEqual({ id: 'p1' })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  test('DELETE 也去重', async () => {
    let resolve
    fetchMock.mockImplementationOnce(() => new Promise((r) => (resolve = r)))
    const p1 = api.removeProjectMember('p1', 'u1')
    const p2 = api.removeProjectMember('p1', 'u1')
    resolve(json(null, 204))
    await Promise.all([p1, p2])
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(lastCall()[1].method).toBe('DELETE')
  })
})

describe('请求形状', () => {
  test('都带 Cookie，且默认 JSON 头', async () => {
    fetchMock.mockResolvedValue(json({}))
    await api.projects()
    const [url, init] = lastCall()
    expect(url).toBe('/api/projects')
    expect(init.credentials).toBe('include')
    expect(init.headers['Content-Type']).toBe('application/json')
  })

  test('读接口把 signal 传下去（切筛选能取消上一笔）', async () => {
    fetchMock.mockResolvedValue(json([]))
    const ac = new AbortController()
    await api.followUps({ project_id: 'p1' }, { signal: ac.signal })
    expect(lastCall()[1].signal).toBe(ac.signal)
  })

  test('空值筛选项不进查询串', async () => {
    fetchMock.mockResolvedValue(json([]))
    await api.followUps({ project_id: 'p1', status: '', assignee_id: null })
    expect(lastCall()[0]).toBe('/api/follow-ups?project_id=p1')
  })

  test('上传文件不覆盖 Content-Type（浏览器要自己带 boundary）', async () => {
    fetchMock.mockResolvedValue(json({ id: 'd1' }))
    const fd = new FormData()
    fd.append('file', new Blob(['x']), 'a.txt')
    await api.uploadRequirementDoc('r1', fd)
    const init = lastCall()[1]
    expect(init.body).toBe(fd)
    expect(init.headers['Content-Type']).toBeUndefined()
  })

  test('204 返回 null，不去解析空响应体', async () => {
    fetchMock.mockResolvedValueOnce({
      ok: true,
      status: 204,
      statusText: 'No Content',
      json: async () => {
        throw new Error('不该解析')
      },
    })
    await expect(api.deleteSavedView('v1')).resolves.toBeNull()
  })

  test('命令路径与 body 形状对得上后端', async () => {
    fetchMock.mockResolvedValue(json({}))
    await api.verifyFollowUp('f1', { passed: false, reason: '还崩' })
    const [url, init] = lastCall()
    expect(url).toBe('/api/commands/verify-follow-up/f1')
    expect(JSON.parse(init.body)).toEqual({ passed: false, reason: '还崩' })

    await api.rejectRound('r1', { summary: '打回' })
    expect(lastCall()[0]).toBe('/api/commands/reject-round?round_id=r1')

    await api.setProjectSpace('p1', null)
    expect(JSON.parse(lastCall()[1].body)).toEqual({ space_id: null })
  })
})
