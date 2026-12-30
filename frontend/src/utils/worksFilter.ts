import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import type { WorkStatus, WorkType } from '@/api/types'

export type WorkSortField = 'published_at' | 'downloaded_at' | 'size_bytes'
export type SortOrder = 'asc' | 'desc'

export interface WorksFilterState {
  subscription_id: number | null
  type: WorkType | ''
  status: WorkStatus | ''
  q: string
  published_from: string
  published_to: string
  downloaded_from: string
  downloaded_to: string
  run_id: number | null
  sort: WorkSortField
  order: SortOrder
  page: number
  page_size: number
}

export const DEFAULT_WORKS_PAGE_SIZE = 30

const VALID_TYPES = new Set<WorkType>(['video', 'gallery', 'live_photo'])
const VALID_STATUSES = new Set<WorkStatus>([
  'pending',
  'downloading',
  'completed',
  'failed',
  'deleted',
])
const VALID_SORTS = new Set<WorkSortField>(['published_at', 'downloaded_at', 'size_bytes'])
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/

function firstQueryValue(value: LocationQuery[string] | undefined): string {
  if (Array.isArray(value)) {
    return typeof value[0] === 'string' ? value[0] : ''
  }
  return typeof value === 'string' ? value : ''
}

export function defaultWorksFilter(): WorksFilterState {
  return {
    subscription_id: null,
    type: '',
    status: '',
    q: '',
    published_from: '',
    published_to: '',
    downloaded_from: '',
    downloaded_to: '',
    run_id: null,
    sort: 'published_at',
    order: 'desc',
    page: 1,
    page_size: DEFAULT_WORKS_PAGE_SIZE,
  }
}

export function parseWorksFilterFromQuery(query: LocationQuery): WorksFilterState {
  const state = defaultWorksFilter()

  const subRaw = firstQueryValue(query.subscription_id)
  if (subRaw && /^\d+$/.test(subRaw)) {
    const parsed = Number(subRaw)
    if (parsed > 0) state.subscription_id = parsed
  }

  const typeRaw = firstQueryValue(query.type) as WorkType
  if (VALID_TYPES.has(typeRaw)) {
    state.type = typeRaw
  }

  const statusRaw = firstQueryValue(query.status) as WorkStatus
  if (VALID_STATUSES.has(statusRaw)) {
    state.status = statusRaw
  }

  const qRaw = firstQueryValue(query.q).trim()
  if (qRaw) state.q = qRaw

  const fromRaw = firstQueryValue(query.published_from)
  if (DATE_RE.test(fromRaw)) state.published_from = fromRaw

  const toRaw = firstQueryValue(query.published_to)
  if (DATE_RE.test(toRaw)) state.published_to = toRaw

  const dlFromRaw = firstQueryValue(query.downloaded_from)
  if (DATE_RE.test(dlFromRaw)) state.downloaded_from = dlFromRaw

  const dlToRaw = firstQueryValue(query.downloaded_to)
  if (DATE_RE.test(dlToRaw)) state.downloaded_to = dlToRaw

  const runRaw = firstQueryValue(query.run_id)
  if (runRaw && /^\d+$/.test(runRaw)) {
    const parsed = Number(runRaw)
    if (parsed > 0) state.run_id = parsed
  }

  const sortRaw = firstQueryValue(query.sort) as WorkSortField
  if (VALID_SORTS.has(sortRaw)) state.sort = sortRaw

  const orderRaw = firstQueryValue(query.order)
  if (orderRaw === 'asc' || orderRaw === 'desc') state.order = orderRaw

  const pageRaw = firstQueryValue(query.page)
  if (pageRaw && /^\d+$/.test(pageRaw)) {
    const parsed = Number(pageRaw)
    if (parsed >= 1) state.page = parsed
  }

  const pageSizeRaw = firstQueryValue(query.page_size)
  if (pageSizeRaw && /^\d+$/.test(pageSizeRaw)) {
    const parsed = Number(pageSizeRaw)
    if (parsed >= 1 && parsed <= 100) state.page_size = parsed
  }

  return state
}

export function serializeWorksFilterToQuery(state: WorksFilterState): LocationQueryRaw {
  const query: LocationQueryRaw = {}
  if (state.subscription_id !== null) {
    query.subscription_id = String(state.subscription_id)
  }
  if (state.type) query.type = state.type
  if (state.status) query.status = state.status
  if (state.q.trim()) query.q = state.q.trim()
  if (state.published_from) query.published_from = state.published_from
  if (state.published_to) query.published_to = state.published_to
  if (state.downloaded_from) query.downloaded_from = state.downloaded_from
  if (state.downloaded_to) query.downloaded_to = state.downloaded_to
  if (state.run_id !== null) query.run_id = String(state.run_id)
  if (state.sort !== 'published_at') query.sort = state.sort
  if (state.order !== 'desc') query.order = state.order
  if (state.page > 1) query.page = String(state.page)
  if (state.page_size !== DEFAULT_WORKS_PAGE_SIZE) query.page_size = String(state.page_size)
  return query
}

/**
 * 统计“更多筛选”或移动端折叠区中已生效的条件数量（不含关键词 q 与分页）
 */
export function countActiveAdvancedFilters(state: WorksFilterState): number {
  let count = 0
  if (state.subscription_id !== null) count += 1
  if (state.type) count += 1
  if (state.status) count += 1
  if (state.published_from || state.published_to) count += 1
  if (state.downloaded_from || state.downloaded_to) count += 1
  if (state.run_id !== null) count += 1
  if (state.sort !== 'published_at' || state.order !== 'desc') count += 1
  return count
}

export function hasAnyWorkFilter(state: WorksFilterState): boolean {
  return Boolean(
    state.subscription_id !== null ||
      state.type ||
      state.status ||
      state.q.trim() ||
      state.published_from ||
      state.published_to ||
      state.downloaded_from ||
      state.downloaded_to ||
      state.run_id !== null,
  )
}
