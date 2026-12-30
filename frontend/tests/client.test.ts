import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiRequest, ApiRequestError, setAuthRedirectHandler } from '@/api/client'

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('apiRequest 错误处理与会话跳转', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    setAuthRedirectHandler(null)
  })

  it('204 响应返回 undefined', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 204 })))
    const res = await apiRequest<void>('/auth/logout', { method: 'POST' })
    expect(res).toBeUndefined()
  })

  it('unauthorized 触发跳转处理器', async () => {
    const onRedirect = vi.fn()
    setAuthRedirectHandler(onRedirect)
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(401, {
          error: { code: 'unauthorized', message: '登录已过期' },
        }),
      ),
    )

    await expect(apiRequest('/dashboard')).rejects.toMatchObject({
      status: 401,
      code: 'unauthorized',
      message: '登录已过期',
    })
    expect(onRedirect).toHaveBeenCalledTimes(1)
    expect(onRedirect).toHaveBeenCalledWith('unauthorized')
  })

  it('not_initialized 触发跳转处理器', async () => {
    const onRedirect = vi.fn()
    setAuthRedirectHandler(onRedirect)
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(401, {
          error: { code: 'not_initialized', message: '请先初始化' },
        }),
      ),
    )

    await expect(apiRequest('/settings')).rejects.toBeInstanceOf(ApiRequestError)
    expect(onRedirect).toHaveBeenCalledTimes(1)
    expect(onRedirect).toHaveBeenCalledWith('not_initialized')
  })

  it('bad_password 返回 401 时绝不触发跳转', async () => {
    const onRedirect = vi.fn()
    setAuthRedirectHandler(onRedirect)
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(401, {
          error: { code: 'bad_password', message: '当前密码不正确' },
        }),
      ),
    )

    await expect(
      apiRequest('/auth/password', { method: 'POST', body: { old_password: 'x', new_password: 'y' } }),
    ).rejects.toMatchObject({
      status: 401,
      code: 'bad_password',
      message: '当前密码不正确',
    })
    expect(onRedirect).not.toHaveBeenCalled()
  })

  it('422 校验错误保留 fields 映射', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(422, {
          error: {
            code: 'validation_error',
            message: '参数校验失败',
            fields: { 'schedule.window_end': '开始时间与结束时间不能相同' },
          },
        }),
      ),
    )

    try {
      await apiRequest('/settings', { method: 'PUT', body: {} })
      expect.unreachable()
    } catch (err) {
      expect(err).toBeInstanceOf(ApiRequestError)
      const apiErr = err as ApiRequestError
      expect(apiErr.code).toBe('validation_error')
      expect(apiErr.fields?.['schedule.window_end']).toBe('开始时间与结束时间不能相同')
    }
  })

  it('网络异常返回自然中文提示而非英文报错', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(apiRequest('/dashboard')).rejects.toMatchObject({
      code: 'network_error',
      message: expect.stringContaining('无法连接到服务'),
    })
  })
})
