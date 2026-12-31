import { apiRequest } from './client'
import type {
  AuthState,
  BatchResult,
  CookieItem,
  CookieList,
  Dashboard,
  FeedIdsResponse,
  HealthInfo,
  ImportCommitItem,
  ImportPreview,
  ImportResult,
  NextRunPreview,
  Page,
  RetryResult,
  Run,
  RunDetail,
  RunLogsResponse,
  RunStatus,
  Settings,
  Subscription,
  SubscriptionOption,
  Work,
  WorkDetail,
  WorkStatus,
  WorkType,
} from './types'

export const api = {
  // 系统与登录
  getHealth: () => apiRequest<HealthInfo>('/health', { skipAuthRedirect: true }),
  getAuthState: () => apiRequest<AuthState>('/auth/state', { skipAuthRedirect: true }),
  setup: (password: string) =>
    apiRequest<void>('/auth/setup', {
      method: 'POST',
      body: { password, accept_disclaimer: true },
      skipAuthRedirect: true,
    }),
  login: (password: string) =>
    apiRequest<void>('/auth/login', {
      method: 'POST',
      body: { password },
      skipAuthRedirect: true,
    }),
  logout: () => apiRequest<void>('/auth/logout', { method: 'POST' }),
  changePassword: (old_password: string, new_password: string) =>
    apiRequest<void>('/auth/password', {
      method: 'POST',
      body: { old_password, new_password },
    }),
  getDashboard: (signal?: AbortSignal) => apiRequest<Dashboard>('/dashboard', { signal }),

  // 抖音 Cookie（1.1.0 多 Cookie）
  getCookies: () => apiRequest<CookieList>('/cookies'),
  createCookie: (data: { name?: string; cookie: string }) =>
    apiRequest<CookieItem>('/cookies', {
      method: 'POST',
      body: data,
    }),
  updateCookie: (id: number, data: { name?: string; enabled?: boolean; cookie?: string }) =>
    apiRequest<CookieItem>(`/cookies/${id}`, {
      method: 'PATCH',
      body: data,
    }),
  deleteCookie: (id: number) => apiRequest<void>(`/cookies/${id}`, { method: 'DELETE' }),
  reorderCookies: (ids: number[]) =>
    apiRequest<CookieList>('/cookies/order', {
      method: 'PUT',
      body: { ids },
    }),
  checkCookie: (id: number) =>
    apiRequest<CookieItem>(`/cookies/${id}/check`, {
      method: 'POST',
      timeoutMs: 100000, // 后端最多可能需要 90 秒
    }),

  // 订阅
  getSubscriptions: (params: {
    q?: string
    enabled?: boolean | ''
    sort?: 'created_at' | 'nickname' | 'last_checked_at'
    order?: 'asc' | 'desc'
    page?: number
    page_size?: number
  }) =>
    apiRequest<Page<Subscription>>('/subscriptions', {
      query: {
        q: params.q,
        enabled: params.enabled === '' ? undefined : params.enabled,
        sort: params.sort,
        order: params.order,
        page: params.page,
        page_size: params.page_size,
      },
    }),
  getSubscriptionOptions: () => apiRequest<SubscriptionOption[]>('/subscriptions/options'),
  exportSubscriptionsUrl: () => '/api/v1/subscriptions/export',
  previewImportSubscriptions: (text: string) =>
    apiRequest<ImportPreview>('/subscriptions/import/preview', {
      method: 'POST',
      body: { text },
      timeoutMs: 60000,
    }),
  importSubscriptions: (items: ImportCommitItem[]) =>
    apiRequest<ImportResult>('/subscriptions/import', {
      method: 'POST',
      body: { items },
      timeoutMs: 60000,
    }),
  getSubscription: (id: number) => apiRequest<Subscription>(`/subscriptions/${id}`),
  updateSubscription: (id: number, data: { remark?: string; enabled?: boolean }) =>
    apiRequest<Subscription>(`/subscriptions/${id}`, {
      method: 'PATCH',
      body: data,
    }),
  deleteSubscription: (id: number, deleteFiles: boolean) =>
    apiRequest<void>(`/subscriptions/${id}`, {
      method: 'DELETE',
      query: { delete_files: deleteFiles },
    }),

  // 任务
  getRuns: (
    params: { status?: RunStatus | ''; page?: number; page_size?: number },
    signal?: AbortSignal,
  ) =>
    apiRequest<Page<Run>>('/runs', {
      query: {
        status: params.status || undefined,
        page: params.page,
        page_size: params.page_size,
      },
      signal,
    }),
  createRun: (subscription_ids?: number[]) =>
    apiRequest<Run>('/runs', {
      method: 'POST',
      body: subscription_ids ? { subscription_ids } : {},
    }),
  getRun: (id: number, signal?: AbortSignal) => apiRequest<RunDetail>(`/runs/${id}`, { signal }),
  cancelRun: (id: number) => apiRequest<Run>(`/runs/${id}/cancel`, { method: 'POST' }),
  getRunLogs: (id: number, after = 0, limit = 200, signal?: AbortSignal) =>
    apiRequest<RunLogsResponse>(`/runs/${id}/logs`, {
      query: { after, limit },
      signal,
    }),

  // 作品
  getWorks: (
    params: {
      subscription_id?: number
      type?: WorkType | ''
      status?: WorkStatus | ''
      q?: string
      published_from?: string
      published_to?: string
      downloaded_from?: string
      downloaded_to?: string
      run_id?: number
      sort?: 'published_at' | 'downloaded_at' | 'size_bytes'
      order?: 'asc' | 'desc'
      page?: number
      page_size?: number
    },
    signal?: AbortSignal,
  ) =>
    apiRequest<Page<Work>>('/works', {
      query: {
        subscription_id: params.subscription_id,
        type: params.type || undefined,
        status: params.status || undefined,
        q: params.q,
        published_from: params.published_from,
        published_to: params.published_to,
        downloaded_from: params.downloaded_from,
        downloaded_to: params.downloaded_to,
        run_id: params.run_id,
        sort: params.sort,
        order: params.order,
        page: params.page,
        page_size: params.page_size,
      },
      signal,
    }),
  getWork: (id: number, signal?: AbortSignal) => apiRequest<WorkDetail>(`/works/${id}`, { signal }),
  getWorksFeed: (subscriptionId?: number, signal?: AbortSignal) =>
    apiRequest<FeedIdsResponse>('/works/feed', {
      query: { subscription_id: subscriptionId },
      signal,
    }),
  deleteWorks: (ids: number[]) =>
    apiRequest<BatchResult>('/works/delete', {
      method: 'POST',
      body: { ids },
    }),
  retryWorks: (ids: number[]) =>
    apiRequest<RetryResult>('/works/retry', {
      method: 'POST',
      body: { ids },
    }),

  // 设置
  getSettings: () => apiRequest<Settings>('/settings'),
  updateSettings: (settings: Settings) =>
    apiRequest<Settings>('/settings', {
      method: 'PUT',
      body: settings,
    }),
  getNextRunPreview: (
    params: { window_start: string; window_end: string; weekdays: number[] },
    signal?: AbortSignal,
  ) =>
    apiRequest<NextRunPreview>('/settings/next-run', {
      query: {
        window_start: params.window_start,
        window_end: params.window_end,
        weekdays: params.weekdays.join(','),
      },
      signal,
    }),
}
