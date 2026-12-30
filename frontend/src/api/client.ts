import type { ApiError } from './types'

export type AuthRedirectReason = 'unauthorized' | 'not_initialized'

export class ApiRequestError extends Error {
  readonly status: number
  readonly code: string
  readonly fields?: Record<string, string>

  constructor(
    message: string,
    options: { status: number; code: string; fields?: Record<string, string> },
  ) {
    super(message)
    this.name = 'ApiRequestError'
    this.status = options.status
    this.code = options.code
    this.fields = options.fields
  }
}

const FALLBACK_MESSAGES: Record<string, string> = {
  not_initialized: '系统尚未完成初始化，请先设置管理员密码。',
  unauthorized: '登录状态已过期，请重新登录。',
  bad_password: '密码不正确，请重试。',
  bad_origin: '请求来源校验未通过，请刷新页面后重试。',
  not_found: '请求的资源不存在或已被删除。',
  file_missing: '文件已不在磁盘上，可尝试重新下载。',
  already_initialized: '系统已完成初始化，请直接登录。',
  busy: '当前有任务或检测正在进行，请稍后再试。',
  cookie_missing: '尚未设置可用的抖音 Cookie，请先前往“系统设置”添加或启用。',
  cookie_exists: '该 Cookie 内容已存在，请勿重复添加。',
  limit_reached: '已达到数量上限，请删除不需要的条目后再试。',
  invalid_state: '当前状态无法执行此操作，请刷新后重试。',
  validation_error: '提交的内容格式有误，请检查后重试。',
  invalid_cookie: 'Cookie 格式不正确，请重新复制完整的 Cookie 内容。',
  too_many_attempts: '尝试次数过多，请 5 分钟后再试。',
  internal_error: '服务内部发生错误，请稍后重试。',
  network_error: '无法连接到服务，请检查网络或确认服务已启动。',
  timeout_error: '请求超时，请稍后重试。',
}

type AuthRedirectHandler = (reason: AuthRedirectReason) => void

let authRedirectHandler: AuthRedirectHandler | null = null

export function setAuthRedirectHandler(handler: AuthRedirectHandler | null): void {
  authRedirectHandler = handler
}

export function getFallbackMessage(code: string, status?: number): string {
  if (FALLBACK_MESSAGES[code]) {
    return FALLBACK_MESSAGES[code]
  }
  if (status && status >= 500) {
    return '服务暂时不可用，请稍后重试。'
  }
  return '操作未能完成，请稍后重试。'
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  query?: Record<string, string | number | boolean | null | undefined>
  signal?: AbortSignal
  timeoutMs?: number
  skipAuthRedirect?: boolean
}

function buildUrl(path: string, query?: RequestOptions['query']): string {
  const base = path.startsWith('/api/') ? path : `/api/v1${path.startsWith('/') ? path : `/${path}`}`
  if (!query) return base
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null || value === '') continue
    params.set(key, String(value))
  }
  const qs = params.toString()
  return qs ? `${base}?${qs}` : base
}

function isApiError(data: unknown): data is ApiError {
  if (!data || typeof data !== 'object') return false
  const err = (data as Record<string, unknown>).error
  if (!err || typeof err !== 'object') return false
  return typeof (err as Record<string, unknown>).code === 'string'
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, query, signal, timeoutMs = 30000, skipAuthRedirect = false } = options
  const url = buildUrl(path, query)

  const controller = new AbortController()
  let timedOut = false
  const onExternalAbort = () => controller.abort()
  if (signal) {
    if (signal.aborted) {
      controller.abort()
    } else {
      signal.addEventListener('abort', onExternalAbort, { once: true })
    }
  }

  const timer =
    timeoutMs > 0
      ? setTimeout(() => {
          timedOut = true
          controller.abort()
        }, timeoutMs)
      : null

  try {
    const headers: Record<string, string> = {
      Accept: 'application/json',
    }
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json'
    }

    const response = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      credentials: 'same-origin',
      signal: controller.signal,
    })

    if (response.status === 204) {
      return undefined as T
    }

    const contentType = response.headers.get('content-type') || ''
    let parsed: unknown = null
    if (contentType.includes('application/json')) {
      try {
        parsed = await response.json()
      } catch {
        parsed = null
      }
    }

    if (!response.ok) {
      let code = response.status === 401 ? 'unauthorized' : 'internal_error'
      let message = ''
      let fields: Record<string, string> | undefined

      if (isApiError(parsed)) {
        code = parsed.error.code
        message = parsed.error.message || ''
        fields = parsed.error.fields
      }

      if (!message) {
        message = getFallbackMessage(code, response.status)
      }

      // 只有 unauthorized 或 not_initialized 才跳转；bad_password 等绝不跳转
      if (!skipAuthRedirect && (code === 'unauthorized' || code === 'not_initialized')) {
        authRedirectHandler?.(code)
      }

      throw new ApiRequestError(message, {
        status: response.status,
        code,
        fields,
      })
    }

    return parsed as T
  } catch (err) {
    if (err instanceof ApiRequestError) {
      throw err
    }
    if (timedOut) {
      throw new ApiRequestError(FALLBACK_MESSAGES.timeout_error ?? '请求超时，请稍后重试。', {
        status: 0,
        code: 'timeout_error',
      })
    }
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    throw new ApiRequestError(
      FALLBACK_MESSAGES.network_error ?? '无法连接到服务，请检查网络或确认服务已启动。',
      {
        status: 0,
        code: 'network_error',
      },
    )
  } finally {
    if (timer) clearTimeout(timer)
    if (signal) signal.removeEventListener('abort', onExternalAbort)
  }
}

export function getErrorMessage(err: unknown, fallback = '操作未能完成，请稍后重试。'): string {
  if (err instanceof ApiRequestError) {
    return err.message || fallback
  }
  if (err instanceof Error && err.message) {
    // 避免把浏览器底层英文报错直接展示给用户
    if (/failed to fetch|networkerror|load failed/i.test(err.message)) {
      return FALLBACK_MESSAGES.network_error ?? fallback
    }
    return err.message
  }
  return fallback
}
