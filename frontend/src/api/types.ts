export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface ApiErrorBody {
  code: string
  message: string
  fields?: Record<string, string>
}

export interface ApiError {
  error: ApiErrorBody
}

export interface HealthInfo {
  status: 'ok'
  version: string
  timezone: string
}

export interface AuthState {
  initialized: boolean
  authenticated: boolean
  disclaimer: string
}

export type CookieItemStatus = 'unverified' | 'valid' | 'invalid'
export type CookieSummaryStatus = 'missing' | 'unverified' | 'valid' | 'invalid'

export interface CookieItem {
  id: number
  name: string
  enabled: boolean
  status: CookieItemStatus
  active: boolean
  logged_in: boolean
  masked: string
  cooldown_until: string | null
  updated_at: string
  checked_at: string | null
  last_used_at: string | null
  message: string | null
}

export interface CookieList {
  items: CookieItem[]
  pending_apply: boolean
}

export interface CookieSummary {
  status: CookieSummaryStatus
  total: number
  enabled: number
  invalid: number
  active: { id: number; name: string } | null
  message: string | null
}

export type SchedulePausedReason = 'cookie_missing' | 'cookie_invalid' | null

export interface DashboardSchedule {
  enabled: boolean
  next_run_at: string | null
  paused_reason: SchedulePausedReason
}

export interface DashboardDisk {
  total: number
  free: number
  min_free: number
  low: boolean
}

export interface DashboardCounts {
  subscriptions: number
  works_completed: number
  works_pending: number
  works_failed: number
  size_bytes: number
}

export interface DashboardToday {
  works: number
  subscriptions: number
}

export interface Dashboard {
  cookie: CookieSummary
  schedule: DashboardSchedule
  current_run: Run | null
  last_run: Run | null
  disk: DashboardDisk
  counts: DashboardCounts
  today: DashboardToday
  recent_works: Work[]
}

export type SubscriptionState = 'pending' | 'backfilling' | 'synced'

export interface SubscriptionCounts {
  completed: number
  pending: number
  failed: number
}

export interface Subscription {
  id: number
  sec_user_id: string
  url: string
  uid: string | null
  nickname: string | null
  avatar_url: string | null
  remark: string
  enabled: boolean
  state: SubscriptionState
  remote_count: number | null
  counts: SubscriptionCounts
  size_bytes: number
  last_checked_at: string | null
  last_error: string | null
  created_at: string
}

export interface SubscriptionOption {
  id: number
  nickname: string | null
  remark: string
}

export type ImportPreviewStatus = 'new' | 'exists' | 'duplicate' | 'invalid' | 'error'

export interface ImportPreviewCounts {
  new: number
  exists: number
  duplicate: number
  invalid: number
  error: number
}

export interface ImportPreviewItem {
  line: number
  input: string
  status: ImportPreviewStatus
  sec_user_id: string | null
  url: string | null
  nickname: string | null
  remark: string
  enabled: boolean
  subscription_id: number | null
  message: string | null
}

export interface ImportPreview {
  counts: ImportPreviewCounts
  items: ImportPreviewItem[]
}

export interface ImportCommitItem {
  sec_user_id: string
  nickname?: string | null
  remark?: string
  enabled?: boolean
}

export type ImportResultStatus = 'added' | 'exists' | 'invalid'

export interface ImportResultItem {
  sec_user_id: string
  status: ImportResultStatus
  subscription_id: number | null
  message: string | null
}

export interface ImportResult {
  added: number
  results: ImportResultItem[]
}

export type RunStatus =
  | 'queued'
  | 'running'
  | 'completed'
  | 'partial'
  | 'failed'
  | 'cancelled'
  | 'interrupted'

export type RunTrigger = 'schedule' | 'manual' | 'retry' | 'resume'

export type RunReason =
  | 'cookie_missing'
  | 'cookie_invalid'
  | 'disk_low'
  | 'network_error'
  | 'internal_error'
  | null

export interface Run {
  id: number
  trigger: RunTrigger
  status: RunStatus
  cancelling: boolean
  reason: RunReason
  message: string | null
  subscriptions_total: number
  subscriptions_done: number
  works_found: number
  works_completed: number
  works_failed: number
  bytes_downloaded: number
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface RunActiveFile {
  work_id: number
  title: string
  file_index: number
  file_count: number
  downloaded: number
  total: number | null
  attempt: number
}

export type RunItemStatus = 'queued' | 'running' | 'completed' | 'failed' | 'skipped'

export interface RunItem {
  subscription_id: number | null
  work_id: number | null
  name: string
  status: RunItemStatus
  completed: number
  failed: number
  error: string | null
}

export interface RunDetail extends Run {
  current_subscription: { id: number; name: string } | null
  speed_bps: number
  active_files: RunActiveFile[]
  items: RunItem[]
}

export type RunLogLevel = 'info' | 'warning' | 'error'

export interface RunLog {
  id: number
  time: string
  level: RunLogLevel
  message: string
}

export interface RunLogsResponse {
  items: RunLog[]
  last_id: number
  has_more: boolean
}

export type WorkStatus = 'pending' | 'downloading' | 'completed' | 'failed' | 'deleted'
export type WorkType = 'video' | 'gallery' | 'live_photo'
export type WorkFileSource = 'list' | 'original' | null

export interface Work {
  id: number
  aweme_id: string
  subscription_id: number | null
  author_name: string
  title: string
  type: WorkType
  status: WorkStatus
  published_at: string
  downloaded_at: string | null
  duration: number | null
  file_count: number
  size_bytes: number
  cover_url: string | null
  share_url: string
  error: string | null
}

export interface WorkFile {
  index: number
  name: string
  mime: string
  size_bytes: number
  url: string
  exists: boolean
  width: number | null
  height: number | null
  codec: string | null
  source: WorkFileSource
}

export interface WorkDetail extends Work {
  files: WorkFile[]
}

export interface FeedIdsResponse {
  ids: number[]
}

export interface BatchResult {
  succeeded: number[]
  failed: { id: number; message: string }[]
}

export interface RetryResult extends BatchResult {
  run: Run | null
}

export interface ScheduleSettings {
  enabled: boolean
  window_start: string
  window_end: string
  weekdays: number[]
}

export interface DownloadSettings {
  concurrency: number
  min_free_gb: number
  original_quality: boolean
}

export interface Settings {
  schedule: ScheduleSettings
  download: DownloadSettings
}

export interface NextRunPreview {
  next_run_at: string | null
}
