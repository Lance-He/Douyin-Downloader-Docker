import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import type { IncomingMessage, ServerResponse } from 'node:http'
import type { Plugin } from 'vite'
import type {
  AuthState,
  CookieItem,
  CookieSummary,
  Dashboard,
  ImportCommitItem,
  ImportPreview,
  ImportPreviewItem,
  ImportResultItem,
  Run,
  RunDetail,
  RunLog,
  Settings,
  Subscription,
  Work,
  WorkDetail,
} from '../src/api/types'

interface MockCookieRecord extends CookieItem {
  raw: string
}

interface MockWorkRecord extends WorkDetail {
  run_id: number | null
  orientation: 'portrait' | 'landscape'
  unplayable?: boolean
}

interface MockState {
  initialized: boolean
  authenticated: boolean
  password: string
  forceError: boolean
  diskLow: boolean
  cookies: MockCookieRecord[]
  cookiePendingApply: boolean
  settings: Settings
  subscriptions: Subscription[]
  works: MockWorkRecord[]
  runs: RunDetail[]
  logsByRun: Record<number, RunLog[]>
  nextCookieId: number
  nextSubId: number
  nextRunId: number
  nextLogId: number
  tickCount: number
}

const MOCK_ASSETS_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), 'assets')

function readMockAsset(name: string): Buffer | null {
  try {
    return fs.readFileSync(path.join(MOCK_ASSETS_DIR, name))
  } catch {
    return null
  }
}

function sendBufferWithRange(
  req: IncomingMessage,
  res: ServerResponse,
  buf: Buffer,
  contentType: string,
) {
  const total = buf.length
  const rangeHeader = req.headers.range
  res.setHeader('Accept-Ranges', 'bytes')
  res.setHeader('Content-Type', contentType)
  res.setHeader('Cache-Control', 'no-cache')

  if (rangeHeader && rangeHeader.startsWith('bytes=')) {
    const [startStr, endStr] = rangeHeader.replace(/^bytes=/, '').split('-')
    const start = startStr ? Number(startStr) : 0
    const end = endStr ? Math.min(total - 1, Number(endStr)) : total - 1
    if (!Number.isNaN(start) && !Number.isNaN(end) && start <= end && start < total) {
      const chunk = buf.subarray(start, end + 1)
      res.statusCode = 206
      res.setHeader('Content-Range', `bytes ${start}-${end}/${total}`)
      res.setHeader('Content-Length', String(chunk.length))
      res.end(chunk)
      return
    }
  }
  res.statusCode = 200
  res.setHeader('Content-Length', String(total))
  res.end(buf)
}

function getTodayDateStr(): string {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function escapeXml(str: string): string {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function makeCoverSvg(
  bg: string,
  fg: string,
  title: string,
  subtitle: string,
  orientation: 'portrait' | 'landscape',
): string {
  const w = orientation === 'portrait' ? 540 : 800
  const h = orientation === 'portrait' ? 960 : 450
  const headY = orientation === 'portrait' ? 210 : 120
  const titleY = orientation === 'portrait' ? 480 : 240
  const subY = orientation === 'portrait' ? 530 : 284
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">
  <rect width="${w}" height="${h}" fill="${bg}" />
  <circle cx="${w / 2}" cy="${headY}" r="${orientation === 'portrait' ? 78 : 54}" fill="${fg}" fill-opacity="0.18" />
  <rect x="28" y="28" width="${w - 56}" height="${h - 56}" rx="18" fill="none" stroke="${fg}" stroke-opacity="0.22" stroke-width="2" />
  <text x="${w / 2}" y="${titleY}" text-anchor="middle" fill="${fg}" font-family="sans-serif" font-size="28" font-weight="600">${escapeXml(title)}</text>
  <text x="${w / 2}" y="${subY}" text-anchor="middle" fill="${fg}" fill-opacity="0.78" font-family="sans-serif" font-size="18">${escapeXml(subtitle)}</text>
  <text x="${w / 2}" y="${h - 50}" text-anchor="middle" fill="${fg}" fill-opacity="0.52" font-family="sans-serif" font-size="14">${orientation === 'portrait' ? '9:16 竖版封面' : '16:9 横版封面'}</text>
</svg>`
}

function makeAvatarSvg(bg: string, char: string): string {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96">
  <rect width="96" height="96" rx="48" fill="${bg}" />
  <text x="48" y="59" text-anchor="middle" fill="#ffffff" font-family="sans-serif" font-size="38" font-weight="600">${escapeXml(char)}</text>
</svg>`
}

function computeCookieSummary(cookies: MockCookieRecord[]): CookieSummary {
  const enabled = cookies.filter((c) => c.enabled)
  const invalid = enabled.filter((c) => c.status === 'invalid').length
  const active = cookies.find((c) => c.active) || enabled.find((c) => c.status !== 'invalid') || enabled[0] || null

  let status: CookieSummary['status']
  if (enabled.length === 0) {
    status = 'missing'
  } else if (invalid === enabled.length) {
    status = 'invalid'
  } else {
    status = active?.status ?? 'unverified'
  }

  return {
    status,
    total: cookies.length,
    enabled: enabled.length,
    invalid,
    active: active ? { id: active.id, name: active.name } : null,
    message: active?.message ?? null,
  }
}

function syncActiveCookie(cookies: MockCookieRecord[]) {
  const now = Date.now()
  for (const c of cookies) c.active = false
  const candidates = cookies.filter((c) => c.enabled && c.status !== 'invalid')
  if (candidates.length === 0) return
  const ready = candidates.find((c) => !c.cooldown_until || new Date(c.cooldown_until).getTime() <= now)
  const target = ready || candidates[0]
  if (target) target.active = true
}

function toCookieItem(c: MockCookieRecord): CookieItem {
  const { raw: _raw, ...item } = c
  return item
}

function toWorkSummary(w: MockWorkRecord): Work {
  const { files: _f, run_id: _r, orientation: _o, unplayable: _u, ...rest } = w
  return rest
}

function toWorkDetail(w: MockWorkRecord): WorkDetail {
  const { run_id: _r, orientation: _o, unplayable: _u, ...rest } = w
  return rest
}

function toRunSummary(r: RunDetail): Run {
  const { current_subscription: _c, speed_bps: _s, active_files: _a, items: _i, ...rest } = r
  return rest
}

function maskCookie(raw: string): string {
  const m = raw.match(/(sessionid_ss|ttwid|passport_csrf_token)=([^;]+)/)
  if (m && m[1] && m[2]) {
    const val = m[2]
    const head = val.slice(0, 4)
    const tail = val.length > 8 ? val.slice(-4) : ''
    return `${m[1]}=${head}****${tail}`
  }
  return `${raw.slice(0, 6)}****`
}

function buildManyLogs(runId: number, count: number): RunLog[] {
  const logs: RunLog[] = []
  const baseMs = Date.now() - 45 * 60 * 1000
  for (let i = 1; i <= count; i++) {
    const ts = new Date(baseMs + i * 1800).toISOString()
    if (i === 1) {
      logs.push({ id: runId * 1000 + i, time: ts, level: 'info', message: `定时任务 #${runId} 开始执行，使用「主账号 Cookie」` })
    } else if (i === 38) {
      logs.push({
        id: runId * 1000 + i,
        time: ts,
        level: 'warning',
        message: '「备用账号 1」遇到临时空页限制，冷却 60 分钟，60 秒后切换至「主账号 Cookie」',
      })
    } else if (i === 85) {
      logs.push({
        id: runId * 1000 + i,
        time: ts,
        level: 'error',
        message: '作品「冬季滋补萝卜牛腩煲详细火候演示」重试 3 次仍失败，已停止自动重试',
      })
    } else if (i === 170) {
      logs.push({
        id: runId * 1000 + i,
        time: ts,
        level: 'warning',
        message: '原画地址查询超时（10s），退回列表最高清晰度下载',
      })
    } else if (i === 210) {
      logs.push({
        id: runId * 1000 + i,
        time: ts,
        level: 'error',
        message: '博主「城市航拍计划」第 3 页请求超时，将在下次任务继续',
      })
    } else if (i === count) {
      logs.push({
        id: runId * 1000 + i,
        time: ts,
        level: 'info',
        message: `任务 #${runId} 结束：新增 9 个作品，失败 1 个`,
      })
    } else {
      logs.push({
        id: runId * 1000 + i,
        time: ts,
        level: 'info',
        message: `[第 ${i} 条] 检查作品列表与文件完整性（批次 ${Math.ceil(i / 20)}）`,
      })
    }
  }
  return logs
}

function createDefaultState(): MockState {
  const nowMs = Date.now()
  const nowIso = new Date(nowMs).toISOString()
  const todayStr = getTodayDateStr()
  const cooldownUntil = new Date(nowMs + 42 * 60 * 1000).toISOString()

  const cookies: MockCookieRecord[] = [
    {
      id: 1,
      name: '主账号 Cookie',
      enabled: true,
      status: 'valid',
      active: true,
      logged_in: true,
      masked: 'sessionid_ss=ab12****ef89',
      cooldown_until: null,
      updated_at: new Date(nowMs - 2 * 86400 * 1000).toISOString(),
      checked_at: new Date(nowMs - 20 * 60 * 1000).toISOString(),
      last_used_at: new Date(nowMs - 5 * 60 * 1000).toISOString(),
      message: '检测通过，可正常获取作品列表',
      raw: 'sessionid_ss=ab1234567890ef89; ttwid=mock_main_001',
    },
    {
      id: 2,
      name: '备用账号（冷却中）',
      enabled: true,
      status: 'valid',
      active: false,
      logged_in: true,
      masked: 'sessionid_ss=cd34****9910',
      cooldown_until: cooldownUntil,
      updated_at: new Date(nowMs - 5 * 86400 * 1000).toISOString(),
      checked_at: new Date(nowMs - 3 * 3600 * 1000).toISOString(),
      last_used_at: new Date(nowMs - 18 * 60 * 1000).toISOString(),
      message: '中途触发空页限制，冷却 60 分钟',
      raw: 'sessionid_ss=cd345678909910; ttwid=mock_backup_002',
    },
    {
      id: 3,
      name: '旧号（已失效）',
      enabled: true,
      status: 'invalid',
      active: false,
      logged_in: false,
      masked: 'ttwid=old9****1122',
      cooldown_until: null,
      updated_at: new Date(nowMs - 12 * 86400 * 1000).toISOString(),
      checked_at: new Date(nowMs - 6 * 3600 * 1000).toISOString(),
      last_used_at: new Date(nowMs - 24 * 3600 * 1000).toISOString(),
      message: '连续 2 位博主作品列表返回空数据，疑似已失效',
      raw: 'ttwid=old9876543211122',
    },
  ]

  const subscriptions: Subscription[] = [
    {
      id: 1,
      sec_user_id: 'MS4wLjABAAAALinkDemo001',
      url: 'https://www.douyin.com/user/MS4wLjABAAAALinkDemo001',
      uid: '10086001',
      nickname: '厨房烟火记',
      avatar_url: '/api/v1/subscriptions/1/avatar',
      remark: '家常菜教程',
      enabled: true,
      state: 'synced',
      remote_count: 41,
      counts: { completed: 42, pending: 0, failed: 1 }, // 已下载 42 · 主页 41
      size_bytes: 2_340_000_000,
      last_checked_at: new Date(nowMs - 2 * 3600 * 1000).toISOString(),
      last_error: null,
      created_at: '2026-12-20T10:00:00+08:00',
    },
    {
      id: 2,
      sec_user_id: 'MS4wLjABAAAALinkDemo002',
      url: 'https://www.douyin.com/user/MS4wLjABAAAALinkDemo002',
      uid: '10086002',
      nickname: '山野露营日记',
      avatar_url: '/api/v1/subscriptions/2/avatar',
      remark: '川西自驾风光',
      enabled: true,
      state: 'backfilling',
      remote_count: 120,
      counts: { completed: 68, pending: 52, failed: 0 },
      size_bytes: 5_820_000_000,
      last_checked_at: new Date(nowMs - 20 * 60 * 1000).toISOString(),
      last_error: null,
      created_at: '2026-12-25T15:30:00+08:00',
    },
    {
      id: 3,
      sec_user_id: 'MS4wLjABAAAALinkDemo003',
      url: 'https://www.douyin.com/user/MS4wLjABAAAALinkDemo003',
      uid: '10086003',
      nickname: '极简书桌设计',
      avatar_url: '/api/v1/subscriptions/3/avatar',
      remark: '桌面搭配灵感',
      enabled: true,
      state: 'synced',
      remote_count: 28,
      counts: { completed: 28, pending: 0, failed: 0 },
      size_bytes: 95_100_000,
      last_checked_at: new Date(nowMs - 5 * 3600 * 1000).toISOString(),
      last_error: null,
      created_at: '2026-12-26T09:00:00+08:00',
    },
    {
      id: 4,
      sec_user_id: 'MS4wLjABAAAALinkDemo004',
      url: 'https://www.douyin.com/user/MS4wLjABAAAALinkDemo004',
      uid: null,
      nickname: null,
      avatar_url: null,
      remark: '新添加待首次同步',
      enabled: false,
      state: 'pending',
      remote_count: null,
      counts: { completed: 0, pending: 0, failed: 0 },
      size_bytes: 0,
      last_checked_at: null,
      last_error: '上次获取作品列表超时，将在下次任务重试',
      created_at: '2026-12-29T18:00:00+08:00',
    },
  ]

  const works: MockWorkRecord[] = [
    {
      id: 101,
      aweme_id: '7450000000000000101',
      subscription_id: 1,
      author_name: '厨房烟火记',
      title: '10 分钟搞定外酥里嫩的糖醋排骨，家庭版零失败做法（竖版原画）',
      type: 'video',
      status: 'completed',
      published_at: `${todayStr}T09:20:00+08:00`,
      downloaded_at: new Date(nowMs - 2 * 3600 * 1000).toISOString(),
      duration: 135,
      file_count: 1,
      size_bytes: 48_600_000,
      cover_url: '/api/v1/works/101/cover',
      share_url: 'https://www.douyin.com/video/7450000000000000101',
      error: null,
      run_id: 12,
      orientation: 'portrait',
      files: [
        {
          index: 0,
          name: '2026-12-30_糖醋排骨_7450000000000000101.mp4',
          mime: 'video/mp4',
          size_bytes: 48_600_000,
          url: '/api/v1/works/101/files/0',
          exists: true,
          width: 1080,
          height: 1920,
          codec: 'h264',
          source: 'original',
        },
      ],
    },
    {
      id: 102,
      aweme_id: '7450000000000000102',
      subscription_id: 2,
      author_name: '山野露营日记',
      title: '川西秋色图集：稻城亚丁清晨第一缕阳光（3 张图集）',
      type: 'gallery',
      status: 'completed',
      published_at: `${todayStr}T08:15:00+08:00`,
      downloaded_at: new Date(nowMs - 3 * 3600 * 1000).toISOString(),
      duration: null,
      file_count: 3,
      size_bytes: 12_400_000,
      cover_url: '/api/v1/works/102/cover',
      share_url: 'https://www.douyin.com/note/7450000000000000102',
      error: null,
      run_id: 12,
      orientation: 'landscape',
      files: [
        {
          index: 0,
          name: '川西秋色_01.jpg',
          mime: 'image/svg+xml',
          size_bytes: 4_100_000,
          url: '/api/v1/works/102/files/0',
          exists: true,
          width: 1920,
          height: 1080,
          codec: null,
          source: null,
        },
        {
          index: 1,
          name: '川西秋色_02.jpg',
          mime: 'image/svg+xml',
          size_bytes: 4_300_000,
          url: '/api/v1/works/102/files/1',
          exists: true,
          width: 1920,
          height: 1080,
          codec: null,
          source: null,
        },
        {
          index: 2,
          name: '川西秋色_03.jpg',
          mime: 'image/svg+xml',
          size_bytes: 4_000_000,
          url: '/api/v1/works/102/files/2',
          exists: true,
          width: 1080,
          height: 1440,
          codec: null,
          source: null,
        },
      ],
    },
    {
      id: 103,
      aweme_id: '7450000000000000103',
      subscription_id: 2,
      author_name: '山野露营日记',
      title: '营地篝火实况照片与短视频记录（实况）',
      type: 'live_photo',
      status: 'completed',
      published_at: '2026-12-28T21:40:00+08:00',
      downloaded_at: new Date(nowMs - 4 * 3600 * 1000).toISOString(),
      duration: null,
      file_count: 2,
      size_bytes: 9_800_000,
      cover_url: '/api/v1/works/103/cover',
      share_url: 'https://www.douyin.com/note/7450000000000000103',
      error: '上次重新下载时上游链接已过期',
      run_id: 11,
      orientation: 'portrait',
      files: [
        {
          index: 0,
          name: '营地篝火实况_01.jpg',
          mime: 'image/svg+xml',
          size_bytes: 2_300_000,
          url: '/api/v1/works/103/files/0',
          exists: true,
          width: 1080,
          height: 1440,
          codec: null,
          source: null,
        },
        {
          index: 1,
          name: '营地篝火实况_02.mp4',
          mime: 'video/mp4',
          size_bytes: 7_500_000,
          url: '/api/v1/works/103/files/1',
          exists: true,
          width: 1080,
          height: 1920,
          codec: 'h264',
          source: 'list',
        },
      ],
    },
    {
      id: 104,
      aweme_id: '7450000000000000104',
      subscription_id: 1,
      author_name: '厨房烟火记',
      title: '冬季滋补萝卜牛腩煲详细火候演示（下载失败）',
      type: 'video',
      status: 'failed',
      published_at: '2026-12-27T19:00:00+08:00',
      downloaded_at: null,
      duration: 210,
      file_count: 1,
      size_bytes: 0,
      cover_url: '/api/v1/works/104/cover',
      share_url: 'https://www.douyin.com/video/7450000000000000104',
      error: '下载地址多次返回 403，重试 3 次后仍失败',
      run_id: null,
      orientation: 'portrait',
      files: [],
    },
    {
      id: 105,
      aweme_id: '7450000000000000105',
      subscription_id: 2,
      author_name: '山野露营日记',
      title: '雪山延时摄影 4K 横版（下载中）',
      type: 'video',
      status: 'downloading',
      published_at: `${todayStr}T07:00:00+08:00`,
      downloaded_at: null,
      duration: 88,
      file_count: 1,
      size_bytes: 0,
      cover_url: '/api/v1/works/105/cover',
      share_url: 'https://www.douyin.com/video/7450000000000000105',
      error: null,
      run_id: null,
      orientation: 'landscape',
      files: [],
    },
    {
      id: 106,
      aweme_id: '7450000000000000106',
      subscription_id: 3,
      author_name: '极简书桌设计',
      title: '桌搭理线技巧清单（待下载）',
      type: 'video',
      status: 'pending',
      published_at: '2026-12-28T15:30:00+08:00',
      downloaded_at: null,
      duration: 95,
      file_count: 1,
      size_bytes: 0,
      cover_url: '/api/v1/works/106/cover',
      share_url: 'https://www.douyin.com/video/7450000000000000106',
      error: null,
      run_id: null,
      orientation: 'portrait',
      files: [],
    },
    {
      id: 107,
      aweme_id: '7450000000000000107',
      subscription_id: 3,
      author_name: '极简书桌设计',
      title: '本地文件缺失示例：铝合金支架开箱评测',
      type: 'video',
      status: 'completed',
      published_at: '2026-12-26T14:20:00+08:00',
      downloaded_at: new Date(nowMs - 5 * 3600 * 1000).toISOString(),
      duration: 142,
      file_count: 1,
      size_bytes: 34_200_000,
      cover_url: '/api/v1/works/107/cover',
      share_url: 'https://www.douyin.com/video/7450000000000000107',
      error: null,
      run_id: 11,
      orientation: 'landscape',
      files: [
        {
          index: 0,
          name: '铝合金支架开箱.mp4',
          mime: 'video/mp4',
          size_bytes: 34_200_000,
          url: '/api/v1/works/107/files/0',
          exists: false,
          width: 1920,
          height: 1080,
          codec: 'h264',
          source: 'original',
        },
      ],
    },
    {
      id: 108,
      aweme_id: '7450000000000000108',
      subscription_id: 1,
      author_name: '厨房烟火记',
      title: '无法在线播放的 H.265 高码率测试视频',
      type: 'video',
      status: 'completed',
      published_at: '2026-12-25T11:10:00+08:00',
      downloaded_at: new Date(nowMs - 6 * 3600 * 1000).toISOString(),
      duration: 74,
      file_count: 1,
      size_bytes: 62_100_000,
      cover_url: '/api/v1/works/108/cover',
      share_url: 'https://www.douyin.com/video/7450000000000000108',
      error: null,
      run_id: 11,
      orientation: 'portrait',
      unplayable: true,
      files: [
        {
          index: 0,
          name: '高码率_HEVC_测试.mp4',
          mime: 'video/mp4',
          size_bytes: 62_100_000,
          url: '/api/v1/works/108/files/0',
          exists: true,
          width: 2160,
          height: 3840,
          codec: 'h265',
          source: 'original',
        },
      ],
    },
    {
      id: 109,
      aweme_id: '7450000000000000109',
      subscription_id: 1,
      author_name: '厨房烟火记',
      title: '1.0.0 旧数据示例（无 downloaded_at、width、run_id）',
      type: 'video',
      status: 'completed',
      published_at: '2026-12-18T10:00:00+08:00',
      downloaded_at: null,
      duration: 60,
      file_count: 1,
      size_bytes: 18_500_000,
      cover_url: '/api/v1/works/109/cover',
      share_url: 'https://www.douyin.com/video/7450000000000000109',
      error: null,
      run_id: null,
      orientation: 'portrait',
      files: [
        {
          index: 0,
          name: '旧数据作品.mp4',
          mime: 'video/mp4',
          size_bytes: 18_500_000,
          url: '/api/v1/works/109/files/0',
          exists: true,
          width: null,
          height: null,
          codec: null,
          source: null,
        },
      ],
    },
    {
      id: 110,
      aweme_id: '7450000000000000110',
      subscription_id: 1,
      author_name: '厨房烟火记',
      title: '已手动删除的测试作品：快手葱油拌面',
      type: 'video',
      status: 'deleted',
      published_at: '2026-12-20T12:00:00+08:00',
      downloaded_at: '2026-12-21T01:10:00+08:00',
      duration: 64,
      file_count: 1,
      size_bytes: 0,
      cover_url: null,
      share_url: 'https://www.douyin.com/video/7450000000000000110',
      error: null,
      run_id: 11,
      orientation: 'portrait',
      files: [],
    },
  ]

  // 补齐到 36 条作品（保证默认 30 条/页下有第 2 页，方便验证跨页切换）
  const extraAuthors = [
    { id: 1, name: '厨房烟火记' },
    { id: 2, name: '山野露营日记' },
    { id: 3, name: '极简书桌设计' },
  ]
  for (let i = 111; i <= 136; i++) {
    const author = extraAuthors[i % extraAuthors.length]!
    const isPortrait = i % 3 !== 0
    const isToday = i <= 113
    const dlIso = isToday
      ? new Date(nowMs - (i - 109) * 35 * 60 * 1000).toISOString()
      : new Date(nowMs - (i - 105) * 14 * 3600 * 1000).toISOString()
    works.push({
      id: i,
      aweme_id: `7450000000000000${i}`,
      subscription_id: author.id,
      author_name: author.name,
      title: `${isPortrait ? '竖版' : '横版'}存档作品 #${i}：日常记录与画面测试`,
      type: i % 5 === 0 ? 'gallery' : 'video',
      status: 'completed',
      published_at: new Date(nowMs - (i - 100) * 12 * 3600 * 1000).toISOString(),
      downloaded_at: dlIso,
      duration: i % 5 === 0 ? null : 45 + (i % 90),
      file_count: i % 5 === 0 ? 2 : 1,
      size_bytes: 22_000_000 + (i % 10) * 3_500_000,
      cover_url: `/api/v1/works/${i}/cover`,
      share_url: `https://www.douyin.com/video/7450000000000000${i}`,
      error: null,
      run_id: isToday ? 12 : 11,
      orientation: isPortrait ? 'portrait' : 'landscape',
      files:
        i % 5 === 0
          ? [
              {
                index: 0,
                name: `作品_${i}_01.jpg`,
                mime: 'image/svg+xml',
                size_bytes: 3_200_000,
                url: `/api/v1/works/${i}/files/0`,
                exists: true,
                width: isPortrait ? 1080 : 1920,
                height: isPortrait ? 1440 : 1080,
                codec: null,
                source: null,
              },
              {
                index: 1,
                name: `作品_${i}_02.jpg`,
                mime: 'image/svg+xml',
                size_bytes: 3_400_000,
                url: `/api/v1/works/${i}/files/1`,
                exists: true,
                width: isPortrait ? 1080 : 1920,
                height: isPortrait ? 1440 : 1080,
                codec: null,
                source: null,
              },
            ]
          : [
              {
                index: 0,
                name: `作品_${i}.mp4`,
                mime: 'video/mp4',
                size_bytes: 22_000_000 + (i % 10) * 3_500_000,
                url: `/api/v1/works/${i}/files/0`,
                exists: true,
                width: isPortrait ? 1080 : 1920,
                height: isPortrait ? 1920 : 1080,
                codec: 'h264',
                source: i % 2 === 0 ? 'original' : 'list',
              },
            ],
    })
  }

  const runs: RunDetail[] = [
    {
      id: 12,
      trigger: 'manual',
      status: 'running',
      cancelling: false,
      reason: null,
      message: null,
      subscriptions_total: 3,
      subscriptions_done: 1,
      works_found: 8,
      works_completed: 5,
      works_failed: 0,
      bytes_downloaded: 268_435_456,
      created_at: new Date(nowMs - 6 * 60 * 1000).toISOString(),
      started_at: new Date(nowMs - 6 * 60 * 1000 + 2000).toISOString(),
      finished_at: null,
      current_subscription: { id: 2, name: '山野露营日记' },
      speed_bps: 4_850_000,
      active_files: [
        {
          work_id: 105,
          title: '雪山延时摄影 4K 横版（下载中）',
          file_index: 0,
          file_count: 1,
          downloaded: 18_200_000,
          total: 32_000_000,
          attempt: 1,
        },
        {
          work_id: 104,
          title: '川西高海拔露营装备清单（重试示例）',
          file_index: 1,
          file_count: 4,
          downloaded: 2_100_000,
          total: 5_000_000,
          attempt: 2,
        },
      ],
      items: [
        {
          subscription_id: 1,
          work_id: null,
          name: '厨房烟火记',
          status: 'completed',
          completed: 3,
          failed: 0,
          error: null,
        },
        {
          subscription_id: 2,
          work_id: null,
          name: '山野露营日记',
          status: 'running',
          completed: 2,
          failed: 0,
          error: null,
        },
        {
          subscription_id: 3,
          work_id: null,
          name: '极简书桌设计',
          status: 'queued',
          completed: 0,
          failed: 0,
          error: null,
        },
      ],
    },
    {
      id: 11,
      trigger: 'schedule',
      status: 'partial',
      cancelling: false,
      reason: null,
      message: '已完成全部博主扫描，有 1 个作品重试耗尽失败',
      subscriptions_total: 3,
      subscriptions_done: 3,
      works_found: 10,
      works_completed: 9,
      works_failed: 1,
      bytes_downloaded: 512_000_000,
      created_at: new Date(nowMs - 4 * 3600 * 1000).toISOString(),
      started_at: new Date(nowMs - 4 * 3600 * 1000 + 1000).toISOString(),
      finished_at: new Date(nowMs - 3 * 3600 * 1000 - 42 * 60 * 1000).toISOString(),
      current_subscription: null,
      speed_bps: 0,
      active_files: [],
      items: [
        {
          subscription_id: 1,
          work_id: null,
          name: '厨房烟火记',
          status: 'completed',
          completed: 4,
          failed: 1,
          error: '1 个作品下载失败',
        },
        {
          subscription_id: 2,
          work_id: null,
          name: '山野露营日记',
          status: 'completed',
          completed: 5,
          failed: 0,
          error: null,
        },
        {
          subscription_id: 3,
          work_id: null,
          name: '极简书桌设计',
          status: 'completed',
          completed: 0,
          failed: 0,
          error: null,
        },
      ],
    },
    {
      id: 10,
      trigger: 'schedule',
      status: 'completed',
      cancelling: false,
      reason: null,
      message: null,
      subscriptions_total: 3,
      subscriptions_done: 3,
      works_found: 4,
      works_completed: 4,
      works_failed: 0,
      bytes_downloaded: 185_000_000,
      created_at: new Date(nowMs - 28 * 3600 * 1000).toISOString(),
      started_at: new Date(nowMs - 28 * 3600 * 1000 + 1000).toISOString(),
      finished_at: new Date(nowMs - 28 * 3600 * 1000 + 5 * 60 * 1000).toISOString(),
      current_subscription: null,
      speed_bps: 0,
      active_files: [],
      items: [
        { subscription_id: 1, work_id: null, name: '厨房烟火记', status: 'completed', completed: 2, failed: 0, error: null },
        { subscription_id: 2, work_id: null, name: '山野露营日记', status: 'completed', completed: 2, failed: 0, error: null },
        { subscription_id: 3, work_id: null, name: '极简书桌设计', status: 'completed', completed: 0, failed: 0, error: null },
      ],
    },
  ]

  const logsByRun: Record<number, RunLog[]> = {
    12: [
      { id: 1, time: nowIso, level: 'info', message: '任务 #12 开始执行，使用「主账号 Cookie」，共 3 位已启用博主' },
      { id: 2, time: nowIso, level: 'info', message: '开始处理博主：厨房烟火记' },
      { id: 3, time: nowIso, level: 'info', message: '厨房烟火记 本次新增 3 个作品，已全部下载完成' },
      { id: 4, time: nowIso, level: 'info', message: '开始回填博主：山野露营日记（历史作品同步中）' },
      { id: 5, time: nowIso, level: 'warning', message: '文件下载遇到连接波动，将在 5 秒后进行第 1 次重试' },
    ],
    11: buildManyLogs(11, 260),
    10: [
      { id: 1001, time: new Date(nowMs - 28 * 3600 * 1000 + 1000).toISOString(), level: 'info', message: '定时任务 #10 启动' },
      { id: 1002, time: new Date(nowMs - 28 * 3600 * 1000 + 5 * 60 * 1000).toISOString(), level: 'info', message: '任务 #10 完成：新增 4，失败 0' },
    ],
  }

  return {
    initialized: true,
    authenticated: true,
    password: 'password123',
    forceError: false,
    diskLow: false,
    cookies,
    cookiePendingApply: false,
    settings: {
      schedule: {
        enabled: true,
        window_start: '04:00',
        window_end: '07:00',
        weekdays: [1, 2, 3, 4, 5, 6, 7],
      },
      download: {
        concurrency: 3,
        min_free_gb: 10,
        original_quality: true,
      },
    },
    subscriptions,
    works,
    runs,
    logsByRun,
    nextCookieId: 4,
    nextSubId: 5,
    nextRunId: 13,
    nextLogId: 20000,
    tickCount: 0,
  }
}

function sendJson(res: ServerResponse, status: number, data: unknown) {
  res.statusCode = status
  res.setHeader('Content-Type', 'application/json; charset=utf-8')
  res.end(JSON.stringify(data))
}

function sendError(
  res: ServerResponse,
  status: number,
  code: string,
  message: string,
  fields?: Record<string, string>,
) {
  sendJson(res, status, {
    error: fields ? { code, message, fields } : { code, message },
  })
}

async function readJsonBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = []
  for await (const chunk of req) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk))
  }
  const raw = Buffer.concat(chunks).toString('utf-8').trim()
  if (!raw) return {}
  try {
    return JSON.parse(raw) as Record<string, unknown>
  } catch {
    return {}
  }
}

function csvEscape(value: string, guardFormula = false): string {
  let out = value
  if (guardFormula && /^[=+\-@\t\r]/.test(out)) {
    out = `'${out}`
  }
  if (/[",\r\n]/.test(out)) {
    return `"${out.replace(/"/g, '""')}"`
  }
  return out
}

function parseCsvLine(line: string): string[] {
  const cells: string[] = []
  let current = ''
  let inQuotes = false
  for (let i = 0; i < line.length; i++) {
    const ch = line[i]!
    if (inQuotes) {
      if (ch === '"' && line[i + 1] === '"') {
        current += '"'
        i += 1
      } else if (ch === '"') {
        inQuotes = false
      } else {
        current += ch
      }
    } else if (ch === '"') {
      inQuotes = true
    } else if (ch === ',') {
      cells.push(current)
      current = ''
    } else {
      current += ch
    }
  }
  cells.push(current)
  return cells
}

function computeNextRunIso(windowStart: string, weekdays: number[]): string | null {
  const match = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(windowStart)
  if (!match || weekdays.length === 0) return null
  const hour = Number(match[1])
  const minute = Number(match[2])
  const allowed = new Set(weekdays)
  const now = new Date()
  for (let offset = 0; offset <= 7; offset++) {
    const candidate = new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset, hour, minute, 0)
    const isoDay = candidate.getDay() === 0 ? 7 : candidate.getDay()
    if (allowed.has(isoDay) && candidate.getTime() > now.getTime()) {
      return candidate.toISOString()
    }
  }
  return null
}

export function createMockApiPlugin(): Plugin {
  let state = createDefaultState()

  return {
    name: 'douyin-downloader-mock-api',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const rawUrl = req.url || ''
        if (!rawUrl.startsWith('/api/v1')) {
          next()
          return
        }

        const url = new URL(rawUrl, 'http://localhost')
        const pathname = url.pathname.replace(/^\/api\/v1/, '') || '/'
        const method = (req.method || 'GET').toUpperCase()

        // 开发测试场景切换端点
        if (pathname === '/__mock/scenario' && method === 'POST') {
          const body = await readJsonBody(req)
          const scenario = String(body.scenario || 'default')
          if (scenario === 'reset' || scenario === 'default') {
            state = createDefaultState()
          } else if (scenario === 'uninitialized') {
            state = createDefaultState()
            state.initialized = false
            state.authenticated = false
          } else if (scenario === 'logged_out') {
            state = createDefaultState()
            state.authenticated = false
          } else if (scenario === 'session_expired') {
            state.authenticated = false
          } else if (scenario === 'empty') {
            state = createDefaultState()
            state.subscriptions = []
            state.works = []
            state.runs = []
            state.logsByRun = {}
          } else if (scenario === 'error') {
            state.forceError = true
          } else if (scenario === 'clear_error') {
            state.forceError = false
          } else if (scenario === 'cookie_invalid') {
            for (const c of state.cookies) {
              if (c.enabled) {
                c.status = 'invalid'
                c.message = '所有已启用 Cookie 均已失效，请更新或重新检测'
              }
            }
          } else if (scenario === 'disk_low') {
            state.diskLow = true
          } else if (scenario === 'no_running') {
            for (const r of state.runs) {
              if (r.status === 'running' || r.status === 'queued') {
                r.status = 'completed'
                r.finished_at = new Date().toISOString()
                r.active_files = []
                r.speed_bps = 0
              }
            }
          }
          sendJson(res, 200, { ok: true, scenario })
          return
        }

        if (pathname === '/health' && method === 'GET') {
          sendJson(res, 200, { status: 'ok', version: '1.2.2-mock', timezone: 'Asia/Shanghai' })
          return
        }

        if (pathname === '/auth/state' && method === 'GET') {
          const auth: AuthState = {
            initialized: state.initialized,
            authenticated: state.authenticated,
            disclaimer:
              '本工具仅供个人在局域网内备份与学习使用，请遵守相关法律法规与平台使用规范。请勿将下载内容用于商业分发或侵犯原作者权益。',
          }
          sendJson(res, 200, auth)
          return
        }

        if (pathname === '/auth/setup' && method === 'POST') {
          if (state.initialized) {
            sendError(res, 409, 'already_initialized', '系统已完成初始化，请直接登录。')
            return
          }
          const body = await readJsonBody(req)
          const pwd = String(body.password || '')
          if (pwd.length < 8 || pwd.length > 128) {
            sendError(res, 422, 'validation_error', '密码长度需在 8 到 128 位之间。', {
              password: '密码长度需在 8 到 128 位之间',
            })
            return
          }
          if (body.accept_disclaimer !== true) {
            sendError(res, 422, 'validation_error', '请先同意免责声明。', {
              accept_disclaimer: '请先同意免责声明',
            })
            return
          }
          state.password = pwd
          state.initialized = true
          state.authenticated = true
          res.statusCode = 204
          res.end()
          return
        }

        if (pathname === '/auth/login' && method === 'POST') {
          if (!state.initialized) {
            sendError(res, 401, 'not_initialized', '请先完成系统初始化。')
            return
          }
          const body = await readJsonBody(req)
          if (String(body.password || '') !== state.password) {
            sendError(res, 401, 'bad_password', '管理员密码不正确，请重试。')
            return
          }
          state.authenticated = true
          res.statusCode = 204
          res.end()
          return
        }

        if (!state.initialized) {
          sendError(res, 401, 'not_initialized', '系统尚未初始化，请先设置管理员密码。')
          return
        }
        if (!state.authenticated) {
          sendError(res, 401, 'unauthorized', '登录状态已过期，请重新登录。')
          return
        }
        if (state.forceError) {
          sendError(res, 500, 'internal_error', '模拟服务内部错误，请点击重新加载重试。')
          return
        }

        if (pathname === '/auth/logout' && method === 'POST') {
          state.authenticated = false
          res.statusCode = 204
          res.end()
          return
        }

        if (pathname === '/auth/password' && method === 'POST') {
          const body = await readJsonBody(req)
          const oldPwd = String(body.old_password || '')
          const newPwd = String(body.new_password || '')
          if (oldPwd !== state.password) {
            sendError(res, 401, 'bad_password', '当前密码不正确。', {
              old_password: '当前密码不正确',
            })
            return
          }
          if (newPwd.length < 8 || newPwd.length > 128) {
            sendError(res, 422, 'validation_error', '新密码长度需在 8 到 128 位之间。', {
              new_password: '新密码长度需在 8 到 128 位之间',
            })
            return
          }
          state.password = newPwd
          res.statusCode = 204
          res.end()
          return
        }

        // Dashboard
        if (pathname === '/dashboard' && method === 'GET') {
          const currentRun =
            state.runs.find((r) => r.status === 'running') ||
            state.runs.find((r) => r.status === 'queued') ||
            null
          const lastRun =
            state.runs.find((r) => r.status !== 'running' && r.status !== 'queued') || null

          const cookieSummary = computeCookieSummary(state.cookies)
          const completedWorks = state.works.filter((w) => w.status === 'completed')
          const todayStr = getTodayDateStr()
          const todayWorks = completedWorks.filter((w) => (w.downloaded_at || '').slice(0, 10) === todayStr)
          const todaySubSet = new Set(todayWorks.map((w) => w.subscription_id).filter(Boolean))

          const recentWorks = [...completedWorks]
            .sort((a, b) => (b.downloaded_at || '').localeCompare(a.downloaded_at || ''))
            .slice(0, 12)
            .map(toWorkSummary)

          const minFreeBytes = state.settings.download.min_free_gb * 1_073_741_824
          const freeBytes = state.diskLow ? Math.floor(minFreeBytes * 0.5) : 1_280_000_000_000

          const dashboard: Dashboard = {
            cookie: cookieSummary,
            schedule: {
              enabled: state.settings.schedule.enabled,
              next_run_at: state.settings.schedule.enabled
                ? computeNextRunIso(
                    state.settings.schedule.window_start,
                    state.settings.schedule.weekdays,
                  )
                : null,
              paused_reason:
                cookieSummary.status === 'missing'
                  ? 'cookie_missing'
                  : cookieSummary.status === 'invalid'
                    ? 'cookie_invalid'
                    : null,
            },
            current_run: currentRun ? toRunSummary(currentRun) : null,
            last_run: lastRun ? toRunSummary(lastRun) : null,
            disk: {
              total: 4_000_000_000_000,
              free: freeBytes,
              min_free: minFreeBytes,
              low: state.diskLow || freeBytes < minFreeBytes,
            },
            counts: {
              subscriptions: state.subscriptions.length,
              works_completed: completedWorks.length,
              works_pending: state.works.filter((w) => w.status === 'pending').length,
              works_failed: state.works.filter((w) => w.status === 'failed').length,
              size_bytes: state.works.reduce((sum, w) => sum + w.size_bytes, 0),
            },
            today: {
              works: todayWorks.length,
              subscriptions: todaySubSet.size,
            },
            recent_works: recentWorks,
          }
          sendJson(res, 200, dashboard)
          return
        }

        // Cookies (v1.3)
        if (pathname === '/cookies' && method === 'GET') {
          sendJson(res, 200, {
            items: state.cookies.map(toCookieItem),
            pending_apply: state.cookiePendingApply,
          })
          return
        }

        if (pathname === '/cookies' && method === 'POST') {
          if (state.cookies.length >= 10) {
            sendError(res, 409, 'limit_reached', '最多只能保存 10 个 Cookie。')
            return
          }
          const body = await readJsonBody(req)
          const raw = String(body.cookie || '').trim()
          const name = typeof body.name === 'string' ? body.name.trim() : ''
          if (name.length > 30) {
            sendError(res, 422, 'validation_error', '名称不能超过 30 个字。', {
              name: '名称不能超过 30 个字',
            })
            return
          }
          if (!raw || !raw.includes('=')) {
            sendError(res, 422, 'invalid_cookie', 'Cookie 格式不正确，请粘贴完整的键值对字符串。', {
              cookie: 'Cookie 必须包含有效的键值内容',
            })
            return
          }
          if (state.cookies.some((c) => c.raw === raw)) {
            sendError(res, 409, 'cookie_exists', '该 Cookie 内容已存在，请勿重复添加。')
            return
          }
          const id = state.nextCookieId++
          const record: MockCookieRecord = {
            id,
            name: name || `Cookie ${id}`,
            enabled: true,
            status: 'unverified',
            active: false,
            logged_in: raw.includes('sessionid_ss='),
            masked: maskCookie(raw),
            cooldown_until: null,
            updated_at: new Date().toISOString(),
            checked_at: null,
            last_used_at: null,
            message: '已添加，可点击检测验证可用性',
            raw,
          }
          state.cookies.push(record)
          syncActiveCookie(state.cookies)
          sendJson(res, 201, toCookieItem(record))
          return
        }

        if (pathname === '/cookies/order' && method === 'PUT') {
          const body = await readJsonBody(req)
          const ids = Array.isArray(body.ids) ? body.ids.map(Number) : []
          if (
            ids.length !== state.cookies.length ||
            !state.cookies.every((c) => ids.includes(c.id))
          ) {
            sendError(res, 422, 'validation_error', '排序列表必须包含全部 Cookie ID。')
            return
          }
          const byId = new Map(state.cookies.map((c) => [c.id, c]))
          state.cookies = ids.map((id) => byId.get(id)!).filter(Boolean)
          syncActiveCookie(state.cookies)
          sendJson(res, 200, {
            items: state.cookies.map(toCookieItem),
            pending_apply: state.cookiePendingApply,
          })
          return
        }

        const cookieCheckMatch = pathname.match(/^\/cookies\/(\d+)\/check$/)
        if (cookieCheckMatch && method === 'POST') {
          const id = Number(cookieCheckMatch[1])
          const target = state.cookies.find((c) => c.id === id)
          if (!target) {
            sendError(res, 404, 'not_found', 'Cookie 不存在')
            return
          }
          if (state.runs.some((r) => r.status === 'running' || r.status === 'queued')) {
            sendError(res, 409, 'busy', '当前有任务正在运行或排队，请等待任务结束后再检测。')
            return
          }
          if (state.subscriptions.length === 0) {
            target.status = 'unverified'
            target.checked_at = new Date().toISOString()
            target.message = '当前还没有订阅博主，暂无法验证 Cookie 可用性。'
          } else if (target.raw.includes('invalid')) {
            target.status = 'invalid'
            target.checked_at = new Date().toISOString()
            target.message = '检测失败：抖音返回空列表，Cookie 可能已失效'
          } else {
            target.status = 'valid'
            target.cooldown_until = null
            target.checked_at = new Date().toISOString()
            target.message = '检测通过，可正常获取作品列表'
          }
          syncActiveCookie(state.cookies)
          sendJson(res, 200, toCookieItem(target))
          return
        }

        const cookieMatch = pathname.match(/^\/cookies\/(\d+)$/)
        if (cookieMatch) {
          const id = Number(cookieMatch[1])
          const idx = state.cookies.findIndex((c) => c.id === id)
          if (idx === -1) {
            sendError(res, 404, 'not_found', 'Cookie 不存在')
            return
          }
          const target = state.cookies[idx]!
          const hasRunning = state.runs.some((r) => r.status === 'running')

          if (method === 'PATCH') {
            const body = await readJsonBody(req)
            if (typeof body.name === 'string') {
              const trimmed = body.name.trim()
              if (trimmed.length < 1 || trimmed.length > 30) {
                sendError(res, 422, 'validation_error', '名称需在 1–30 字之间。', {
                  name: '名称需在 1–30 字之间',
                })
                return
              }
              target.name = trimmed
            }
            if (typeof body.enabled === 'boolean') {
              target.enabled = body.enabled
              if (hasRunning && target.active) state.cookiePendingApply = true
            }
            if (typeof body.cookie === 'string') {
              const raw = body.cookie.trim()
              if (!raw || !raw.includes('=')) {
                sendError(res, 422, 'invalid_cookie', 'Cookie 格式不正确。', {
                  cookie: 'Cookie 必须包含有效的键值内容',
                })
                return
              }
              if (state.cookies.some((c) => c.id !== id && c.raw === raw)) {
                sendError(res, 409, 'cookie_exists', '该 Cookie 内容已存在，请勿重复。')
                return
              }
              target.raw = raw
              target.masked = maskCookie(raw)
              target.logged_in = raw.includes('sessionid_ss=')
              target.status = 'unverified'
              target.cooldown_until = null
              target.updated_at = new Date().toISOString()
              target.message = '已更新内容，待检测'
              if (hasRunning && target.active) state.cookiePendingApply = true
            }
            syncActiveCookie(state.cookies)
            sendJson(res, 200, toCookieItem(target))
            return
          }

          if (method === 'DELETE') {
            if (hasRunning && target.active) state.cookiePendingApply = true
            state.cookies.splice(idx, 1)
            syncActiveCookie(state.cookies)
            res.statusCode = 204
            res.end()
            return
          }
        }

        // Subscriptions
        if (pathname === '/subscriptions/options' && method === 'GET') {
          sendJson(
            res,
            200,
            state.subscriptions.map((s) => ({
              id: s.id,
              nickname: s.nickname,
              remark: s.remark,
            })),
          )
          return
        }

        if (pathname === '/subscriptions/export' && method === 'GET') {
          const todayCompact = getTodayDateStr().replace(/-/g, '')
          const header = '主页链接,昵称,备注,启用'
          const rows = state.subscriptions.map((s) =>
            [
              csvEscape(s.url),
              csvEscape(s.nickname || '', true),
              csvEscape(s.remark || '', true),
              s.enabled ? '是' : '否',
            ].join(','),
          )
          const csv = `\uFEFF${[header, ...rows].join('\r\n')}\r\n`
          res.statusCode = 200
          res.setHeader('Content-Type', 'text/csv; charset=utf-8')
          res.setHeader(
            'Content-Disposition',
            `attachment; filename="douyin-subscriptions-${todayCompact}.csv"`,
          )
          res.end(csv)
          return
        }

        if (pathname === '/subscriptions/import/preview' && method === 'POST') {
          const body = await readJsonBody(req)
          const rawText = String(body.text || '').replace(/^\uFEFF/, '')
          if (!rawText.trim()) {
            sendError(res, 422, 'validation_error', '请输入至少一条链接或选择非空文件。', {
              text: '请输入至少一条链接或选择非空文件',
            })
            return
          }
          if (Buffer.byteLength(rawText, 'utf-8') > 2 * 1024 * 1024) {
            sendError(res, 422, 'validation_error', '导入内容超过 2 MB 上限。', {
              text: '导入内容超过 2 MB 上限',
            })
            return
          }

          const rawLines = rawText
            .split(/\r?\n/)
            .map((l) => l.trim())
            .filter(Boolean)

          const firstCells = parseCsvLine(rawLines[0] || '')
          const isCsv = firstCells.includes('主页链接')
          let dataLines = rawLines
          let urlCol = 0
          let nickCol = -1
          let remarkCol = -1
          let enabledCol = -1

          if (isCsv) {
            urlCol = firstCells.indexOf('主页链接')
            nickCol = firstCells.indexOf('昵称')
            remarkCol = firstCells.indexOf('备注')
            enabledCol = firstCells.indexOf('启用')
            dataLines = rawLines.slice(1)
          }

          if (dataLines.length === 0) {
            sendError(res, 422, 'validation_error', '未检测到有效的数据行。', {
              text: '未检测到有效的数据行',
            })
            return
          }
          if (dataLines.length > 2000) {
            sendError(
              res,
              422,
              'validation_error',
              `单次最多导入 2000 条，当前共 ${dataLines.length} 条。`,
              { text: `单次最多导入 2000 条，当前共 ${dataLines.length} 条` },
            )
            return
          }

          const counts = { new: 0, exists: 0, duplicate: 0, invalid: 0, error: 0 }
          const items: ImportPreviewItem[] = []
          const seenSecIds = new Set<string>()
          let shortCount = 0

          dataLines.forEach((rawLine, idx) => {
            const lineNo = idx + 1
            let inputUrl = rawLine
            let nickname: string | null = null
            let remark = ''
            let enabled = true

            if (isCsv) {
              const cells = parseCsvLine(rawLine)
              inputUrl = (cells[urlCol] || '').trim()
              const rawNick = nickCol >= 0 ? (cells[nickCol] || '').trim() : ''
              nickname = rawNick ? rawNick.replace(/^'(?=[=+\-@\t\r])/, '') : null
              const rawRemark = remarkCol >= 0 ? (cells[remarkCol] || '').trim() : ''
              remark = rawRemark.replace(/^'(?=[=+\-@\t\r])/, '')
              const rawEnabled = enabledCol >= 0 ? (cells[enabledCol] || '').trim() : ''
              enabled = rawEnabled !== '否'
            }

            const truncatedInput = rawLine.length > 200 ? `${rawLine.slice(0, 200)}…` : rawLine

            if (inputUrl.includes('/user/self')) {
              counts.invalid += 1
              items.push({
                line: lineNo,
                input: truncatedInput,
                status: 'invalid',
                sec_user_id: null,
                url: null,
                nickname: null,
                remark,
                enabled,
                subscription_id: null,
                message: '不能订阅个人主页链接',
              })
              return
            }

            const secMatch = inputUrl.match(/(MS4w[A-Za-z0-9_-]+)/)
            const isShort = inputUrl.includes('v.douyin.com/')
            let secId: string | null = secMatch ? secMatch[1]! : null

            if (!secId && isShort) {
              shortCount += 1
              if (shortCount > 50) {
                counts.error += 1
                items.push({
                  line: lineNo,
                  input: truncatedInput,
                  status: 'error',
                  sec_user_id: null,
                  url: null,
                  nickname: null,
                  remark,
                  enabled,
                  subscription_id: null,
                  message: '短链接单次最多解析 50 条，超出部分请分批导入',
                })
                return
              }
              if (inputUrl.includes('fail') || inputUrl.includes('timeout')) {
                counts.error += 1
                items.push({
                  line: lineNo,
                  input: truncatedInput,
                  status: 'error',
                  sec_user_id: null,
                  url: null,
                  nickname: null,
                  remark,
                  enabled,
                  subscription_id: null,
                  message: '短链接解析失败，请稍后重试',
                })
                return
              }
              const shortCode = inputUrl.match(/v\.douyin\.com\/([A-Za-z0-9]+)/)?.[1] || `S${lineNo}`
              secId = `MS4wLjABAAAAShort_${shortCode}`
            }

            if (!secId) {
              counts.invalid += 1
              items.push({
                line: lineNo,
                input: truncatedInput,
                status: 'invalid',
                sec_user_id: null,
                url: null,
                nickname: null,
                remark,
                enabled,
                subscription_id: null,
                message: '未识别到有效的抖音博主主页链接',
              })
              return
            }

            if (seenSecIds.has(secId)) {
              counts.duplicate += 1
              items.push({
                line: lineNo,
                input: truncatedInput,
                status: 'duplicate',
                sec_user_id: secId,
                url: `https://www.douyin.com/user/${secId}`,
                nickname,
                remark,
                enabled,
                subscription_id: null,
                message: '与前面行重复',
              })
              return
            }
            seenSecIds.add(secId)

            const existing = state.subscriptions.find((s) => s.sec_user_id === secId)
            if (existing) {
              counts.exists += 1
              items.push({
                line: lineNo,
                input: truncatedInput,
                status: 'exists',
                sec_user_id: secId,
                url: existing.url,
                nickname: existing.nickname,
                remark: existing.remark,
                enabled: existing.enabled,
                subscription_id: existing.id,
                message: '已在订阅列表中，将保留现有备注与状态',
              })
              return
            }

            counts.new += 1
            items.push({
              line: lineNo,
              input: truncatedInput,
              status: 'new',
              sec_user_id: secId,
              url: `https://www.douyin.com/user/${secId}`,
              nickname,
              remark,
              enabled,
              subscription_id: null,
              message: null,
            })
          })

          const preview: ImportPreview = { counts, items }
          sendJson(res, 200, preview)
          return
        }

        if (pathname === '/subscriptions/import' && method === 'POST') {
          const body = await readJsonBody(req)
          const rawItems = Array.isArray(body.items) ? (body.items as ImportCommitItem[]) : []
          if (rawItems.length === 0 || rawItems.length > 2000) {
            sendError(res, 422, 'validation_error', '导入条目数需在 1–2000 之间。')
            return
          }
          let added = 0
          const results: ImportResultItem[] = []
          for (const item of rawItems) {
            const secId = String(item.sec_user_id || '').trim()
            if (!secId) {
              results.push({
                sec_user_id: secId,
                status: 'invalid',
                subscription_id: null,
                message: '缺少有效的 sec_user_id',
              })
              continue
            }
            const existing = state.subscriptions.find((s) => s.sec_user_id === secId)
            if (existing) {
              results.push({
                sec_user_id: secId,
                status: 'exists',
                subscription_id: existing.id,
                message: '该博主已在订阅列表中',
              })
              continue
            }
            const newId = state.nextSubId++
            const newSub: Subscription = {
              id: newId,
              sec_user_id: secId,
              url: `https://www.douyin.com/user/${secId}`,
              uid: null,
              nickname: item.nickname || null,
              avatar_url: null,
              remark: item.remark || '',
              enabled: item.enabled !== false,
              state: 'pending',
              remote_count: null,
              counts: { completed: 0, pending: 0, failed: 0 },
              size_bytes: 0,
              last_checked_at: null,
              last_error: null,
              created_at: new Date().toISOString(),
            }
            state.subscriptions.unshift(newSub)
            added += 1
            results.push({
              sec_user_id: secId,
              status: 'added',
              subscription_id: newId,
              message: null,
            })
          }
          sendJson(res, 200, { added, results })
          return
        }

        if (pathname === '/subscriptions' && method === 'GET') {
          const q = (url.searchParams.get('q') || '').trim().toLowerCase()
          const enabledParam = url.searchParams.get('enabled')
          const sort = url.searchParams.get('sort') || 'created_at'
          const order = url.searchParams.get('order') || 'desc'
          const page = Math.max(1, Number(url.searchParams.get('page') || 1))
          const pageSize = Math.min(100, Math.max(1, Number(url.searchParams.get('page_size') || 20)))

          let filtered = [...state.subscriptions]
          if (q) {
            filtered = filtered.filter(
              (s) =>
                (s.nickname || '').toLowerCase().includes(q) ||
                s.remark.toLowerCase().includes(q),
            )
          }
          if (enabledParam === 'true') filtered = filtered.filter((s) => s.enabled)
          if (enabledParam === 'false') filtered = filtered.filter((s) => !s.enabled)

          filtered.sort((a, b) => {
            const dir = order === 'asc' ? 1 : -1
            if (sort === 'nickname') {
              return (a.nickname || '').localeCompare(b.nickname || '') * dir
            }
            if (sort === 'last_checked_at') {
              return (a.last_checked_at || '').localeCompare(b.last_checked_at || '') * dir
            }
            return a.created_at.localeCompare(b.created_at) * dir
          })

          const start = (page - 1) * pageSize
          sendJson(res, 200, {
            items: filtered.slice(start, start + pageSize),
            total: filtered.length,
            page,
            page_size: pageSize,
          })
          return
        }

        const subAvatarMatch = pathname.match(/^\/subscriptions\/(\d+)\/avatar$/)
        if (subAvatarMatch && method === 'GET') {
          const id = Number(subAvatarMatch[1])
          const sub = state.subscriptions.find((s) => s.id === id)
          if (!sub) {
            sendError(res, 404, 'not_found', '头像不存在')
            return
          }
          const colors = ['#2563eb', '#15803d', '#b45309', '#6d28d9']
          const svg = makeAvatarSvg(colors[id % colors.length] || '#2563eb', (sub.nickname || '博').slice(0, 1))
          res.statusCode = 200
          res.setHeader('Content-Type', 'image/svg+xml')
          res.setHeader('Cache-Control', 'no-cache')
          res.end(svg)
          return
        }

        const subMatch = pathname.match(/^\/subscriptions\/(\d+)$/)
        if (subMatch) {
          const id = Number(subMatch[1])
          const idx = state.subscriptions.findIndex((s) => s.id === id)
          if (idx === -1) {
            sendError(res, 404, 'not_found', '订阅不存在')
            return
          }
          const sub = state.subscriptions[idx]!

          if (method === 'GET') {
            sendJson(res, 200, sub)
            return
          }
          if (method === 'PATCH') {
            const body = await readJsonBody(req)
            if (typeof body.remark === 'string') sub.remark = body.remark
            if (typeof body.enabled === 'boolean') sub.enabled = body.enabled
            sendJson(res, 200, sub)
            return
          }
          if (method === 'DELETE') {
            const deleteFiles = url.searchParams.get('delete_files') === 'true'
            state.subscriptions.splice(idx, 1)
            if (deleteFiles) {
              state.works = state.works.filter((w) => w.subscription_id !== id)
            } else {
              for (const w of state.works) {
                if (w.subscription_id === id) w.subscription_id = null
              }
            }
            res.statusCode = 204
            res.end()
            return
          }
        }

        // Runs
        if (pathname === '/runs' && method === 'GET') {
          const status = url.searchParams.get('status') || ''
          const page = Math.max(1, Number(url.searchParams.get('page') || 1))
          const pageSize = Math.min(100, Math.max(1, Number(url.searchParams.get('page_size') || 20)))

          const filtered = status ? state.runs.filter((r) => r.status === status) : state.runs
          const start = (page - 1) * pageSize
          sendJson(res, 200, {
            items: filtered.slice(start, start + pageSize).map(toRunSummary),
            total: filtered.length,
            page,
            page_size: pageSize,
          })
          return
        }

        if (pathname === '/runs' && method === 'POST') {
          const summary = computeCookieSummary(state.cookies)
          if (summary.status === 'missing') {
            sendError(res, 409, 'cookie_missing', '尚未设置可用的抖音 Cookie，请先前往系统设置添加或启用。')
            return
          }
          const body = await readJsonBody(req)
          const subIds = Array.isArray(body.subscription_ids)
            ? body.subscription_ids.map(Number).filter((n) => n > 0)
            : undefined

          if (!subIds) {
            const existing = state.runs.find(
              (r) =>
                (r.status === 'running' || r.status === 'queued') &&
                (r.trigger === 'manual' || r.trigger === 'schedule'),
            )
            if (existing) {
              sendJson(res, 200, toRunSummary(existing))
              return
            }
          }

          const targetSubs = subIds
            ? state.subscriptions.filter((s) => subIds.includes(s.id))
            : state.subscriptions.filter((s) => s.enabled)

          const id = state.nextRunId++
          const nowIso = new Date().toISOString()
          const newRun: RunDetail = {
            id,
            trigger: 'manual',
            status: 'running',
            cancelling: false,
            reason: null,
            message: null,
            subscriptions_total: targetSubs.length,
            subscriptions_done: 0,
            works_found: 0,
            works_completed: 0,
            works_failed: 0,
            bytes_downloaded: 0,
            created_at: nowIso,
            started_at: nowIso,
            finished_at: null,
            current_subscription: targetSubs[0]
              ? { id: targetSubs[0].id, name: targetSubs[0].nickname || targetSubs[0].remark || '待获取' }
              : null,
            speed_bps: 3_200_000,
            active_files: [],
            items: targetSubs.map((s, index) => ({
              subscription_id: s.id,
              work_id: null,
              name: s.nickname || s.remark || '待获取',
              status: index === 0 ? 'running' : 'queued',
              completed: 0,
              failed: 0,
              error: null,
            })),
          }
          state.runs.unshift(newRun)
          state.logsByRun[id] = [
            {
              id: state.nextLogId++,
              time: nowIso,
              level: 'info',
              message: `手动任务 #${id} 已启动，待处理 ${targetSubs.length} 位博主`,
            },
          ]
          sendJson(res, 201, toRunSummary(newRun))
          return
        }

        const runLogsMatch = pathname.match(/^\/runs\/(\d+)\/logs$/)
        if (runLogsMatch && method === 'GET') {
          const id = Number(runLogsMatch[1])
          const run = state.runs.find((r) => r.id === id)
          if (!run) {
            sendError(res, 404, 'not_found', '任务不存在')
            return
          }
          const after = Math.max(0, Number(url.searchParams.get('after') || 0))
          const limit = Math.min(500, Math.max(1, Number(url.searchParams.get('limit') || 200)))
          const allLogs = state.logsByRun[id] || []

          if (run.status === 'running' && after > 0) {
            state.tickCount += 1
            if (state.tickCount % 2 === 1 && allLogs.length < 18) {
              allLogs.push({
                id: state.nextLogId++,
                time: new Date().toISOString(),
                level: 'info',
                message: `正在拉取作品分片（已下载 ${Math.round(run.bytes_downloaded / 1_048_576)} MB）`,
              })
              state.logsByRun[id] = allLogs
            }
          }

          const newer = allLogs.filter((l) => l.id > after)
          const slice = newer.slice(0, limit)
          const lastId = slice.length > 0 ? slice[slice.length - 1]!.id : after
          sendJson(res, 200, {
            items: slice,
            last_id: lastId,
            has_more: newer.length > limit,
          })
          return
        }

        const runCancelMatch = pathname.match(/^\/runs\/(\d+)\/cancel$/)
        if (runCancelMatch && method === 'POST') {
          const id = Number(runCancelMatch[1])
          const run = state.runs.find((r) => r.id === id)
          if (!run) {
            sendError(res, 404, 'not_found', '任务不存在')
            return
          }
          if (run.status !== 'running' && run.status !== 'queued') {
            sendError(res, 409, 'invalid_state', '任务已结束，无法取消。')
            return
          }
          run.cancelling = false
          run.status = 'cancelled'
          run.speed_bps = 0
          run.active_files = []
          run.finished_at = new Date().toISOString()
          run.message = '任务已由用户手动取消'
          const logs = state.logsByRun[id] || []
          logs.push({
            id: state.nextLogId++,
            time: new Date().toISOString(),
            level: 'warning',
            message: '收到取消指令，任务已停止，未完成作品已回到待下载状态。',
          })
          state.logsByRun[id] = logs
          sendJson(res, 202, toRunSummary(run))
          return
        }

        const runMatch = pathname.match(/^\/runs\/(\d+)$/)
        if (runMatch && method === 'GET') {
          const id = Number(runMatch[1])
          const run = state.runs.find((r) => r.id === id)
          if (!run) {
            sendError(res, 404, 'not_found', '任务不存在')
            return
          }
          if (run.status === 'running') {
            run.bytes_downloaded += 1_500_000
            for (const f of run.active_files) {
              if (f.total && f.downloaded < f.total) {
                f.downloaded = Math.min(f.total, f.downloaded + 1_200_000)
              }
            }
          }
          sendJson(res, 200, run)
          return
        }

        // Works
        if (pathname === '/works/feed' && method === 'GET') {
          const subId = url.searchParams.get('subscription_id')
          let completed = state.works.filter((w) => w.status === 'completed')
          if (subId) {
            completed = completed.filter((w) => w.subscription_id === Number(subId))
          }
          completed.sort((a, b) => {
            const cmp = b.published_at.localeCompare(a.published_at)
            return cmp !== 0 ? cmp : b.id - a.id
          })
          sendJson(res, 200, { ids: completed.map((w) => w.id) })
          return
        }

        if (pathname === '/works' && method === 'GET') {
          const subId = url.searchParams.get('subscription_id')
          const type = url.searchParams.get('type') || ''
          const status = url.searchParams.get('status') || ''
          const q = (url.searchParams.get('q') || '').trim().toLowerCase()
          const pubFrom = url.searchParams.get('published_from') || ''
          const pubTo = url.searchParams.get('published_to') || ''
          const dlFrom = url.searchParams.get('downloaded_from') || ''
          const dlTo = url.searchParams.get('downloaded_to') || ''
          const runId = url.searchParams.get('run_id')
          const sort = url.searchParams.get('sort') || 'published_at'
          const order = url.searchParams.get('order') || 'desc'
          const page = Math.max(1, Number(url.searchParams.get('page') || 1))
          const pageSize = Math.min(100, Math.max(1, Number(url.searchParams.get('page_size') || 30)))

          let filtered = [...state.works]
          if (!status) {
            filtered = filtered.filter((w) => w.status !== 'deleted')
          } else {
            filtered = filtered.filter((w) => w.status === status)
          }
          if (subId) filtered = filtered.filter((w) => w.subscription_id === Number(subId))
          if (type) filtered = filtered.filter((w) => w.type === type)
          if (q) {
            filtered = filtered.filter(
              (w) =>
                w.title.toLowerCase().includes(q) || w.author_name.toLowerCase().includes(q),
            )
          }
          if (pubFrom) filtered = filtered.filter((w) => w.published_at.slice(0, 10) >= pubFrom)
          if (pubTo) filtered = filtered.filter((w) => w.published_at.slice(0, 10) <= pubTo)
          if (dlFrom) {
            filtered = filtered.filter((w) => Boolean(w.downloaded_at) && w.downloaded_at!.slice(0, 10) >= dlFrom)
          }
          if (dlTo) {
            filtered = filtered.filter((w) => Boolean(w.downloaded_at) && w.downloaded_at!.slice(0, 10) <= dlTo)
          }
          if (runId) filtered = filtered.filter((w) => w.run_id === Number(runId))

          filtered.sort((a, b) => {
            const dir = order === 'asc' ? 1 : -1
            if (sort === 'size_bytes') return (a.size_bytes - b.size_bytes) * dir
            if (sort === 'downloaded_at') {
              return (a.downloaded_at || '').localeCompare(b.downloaded_at || '') * dir
            }
            return a.published_at.localeCompare(b.published_at) * dir
          })

          const start = (page - 1) * pageSize
          sendJson(res, 200, {
            items: filtered.slice(start, start + pageSize).map(toWorkSummary),
            total: filtered.length,
            page,
            page_size: pageSize,
          })
          return
        }

        if (pathname === '/works/delete' && method === 'POST') {
          const body = await readJsonBody(req)
          const ids = Array.isArray(body.ids) ? body.ids.map(Number) : []
          const succeeded: number[] = []
          const failed: { id: number; message: string }[] = []

          for (const id of ids) {
            const w = state.works.find((item) => item.id === id)
            if (!w) {
              failed.push({ id, message: '作品不存在' })
            } else if (w.status === 'downloading') {
              failed.push({ id, message: '作品正在下载中，无法删除' })
            } else if (w.status === 'deleted') {
              failed.push({ id, message: '作品已处于删除状态' })
            } else {
              w.status = 'deleted'
              w.size_bytes = 0
              w.cover_url = null
              w.files = []
              succeeded.push(id)
            }
          }
          sendJson(res, 200, { succeeded, failed })
          return
        }

        if (pathname === '/works/retry' && method === 'POST') {
          const summary = computeCookieSummary(state.cookies)
          if (summary.status === 'missing') {
            sendError(res, 409, 'cookie_missing', '尚未设置可用的抖音 Cookie，无法重试下载。')
            return
          }
          const body = await readJsonBody(req)
          const ids = Array.isArray(body.ids) ? body.ids.map(Number) : []
          const succeeded: number[] = []
          const failed: { id: number; message: string }[] = []

          for (const id of ids) {
            const w = state.works.find((item) => item.id === id)
            if (!w) {
              failed.push({ id, message: '作品不存在' })
            } else if (w.status === 'downloading') {
              failed.push({ id, message: '作品正在下载中，无需重复提交' })
            } else {
              w.status = 'pending'
              w.error = null
              succeeded.push(id)
            }
          }

          let run: Run | null = null
          if (succeeded.length > 0) {
            const runId = state.nextRunId++
            const nowIso = new Date().toISOString()
            const retryRun: RunDetail = {
              id: runId,
              trigger: 'retry',
              status: 'queued',
              cancelling: false,
              reason: null,
              message: null,
              subscriptions_total: 0,
              subscriptions_done: 0,
              works_found: succeeded.length,
              works_completed: 0,
              works_failed: 0,
              bytes_downloaded: 0,
              created_at: nowIso,
              started_at: null,
              finished_at: null,
              current_subscription: null,
              speed_bps: 0,
              active_files: [],
              items: succeeded.map((wid) => {
                const w = state.works.find((x) => x.id === wid)
                return {
                  subscription_id: null,
                  work_id: wid,
                  name: w?.title || `作品 #${wid}`,
                  status: 'queued',
                  completed: 0,
                  failed: 0,
                  error: null,
                }
              }),
            }
            state.runs.unshift(retryRun)
            state.logsByRun[runId] = [
              { id: state.nextLogId++, time: nowIso, level: 'info', message: `已创建重试任务 #${runId}` },
            ]
            run = toRunSummary(retryRun)
          }

          sendJson(res, 200, { succeeded, failed, run })
          return
        }

        const workCoverMatch = pathname.match(/^\/works\/(\d+)\/cover$/)
        if (workCoverMatch && method === 'GET') {
          const id = Number(workCoverMatch[1])
          const work = state.works.find((w) => w.id === id)
          if (!work || !work.cover_url) {
            sendError(res, 404, 'not_found', '封面不存在')
            return
          }
          // 优先使用真实测试封面图片，兼顾竖版与横版区分
          const coverName = work.orientation === 'portrait' ? 'cover_a.jpeg' : 'cover_b.jpeg'
          const realCover = readMockAsset(coverName)
          if (realCover) {
            res.statusCode = 200
            res.setHeader('Content-Type', 'image/jpeg')
            res.setHeader('Cache-Control', 'no-cache')
            res.end(realCover)
            return
          }
          const palettes: [string, string][] = [
            ['#1e3a5f', '#e0f2fe'],
            ['#14532d', '#dcfce7'],
            ['#3b2266', '#ede9fe'],
            ['#6c2c14', '#ffedd5'],
            ['#1f2937', '#f3f4f6'],
          ]
          const [bg, fg] = palettes[id % palettes.length]!
          const svg = makeCoverSvg(bg, fg, work.author_name, work.title.slice(0, 16), work.orientation)
          res.statusCode = 200
          res.setHeader('Content-Type', 'image/svg+xml')
          res.setHeader('Cache-Control', 'no-cache')
          res.end(svg)
          return
        }

        const workFileMatch = pathname.match(/^\/works\/(\d+)\/files\/(\d+)$/)
        if (workFileMatch && method === 'GET') {
          const id = Number(workFileMatch[1])
          const idx = Number(workFileMatch[2])
          const work = state.works.find((w) => w.id === id)
          const file = work?.files.find((f) => f.index === idx)
          if (!work || !file || !file.exists) {
            sendError(res, 404, 'file_missing', '文件不存在')
            return
          }
          if (url.searchParams.get('download') === '1') {
            res.setHeader(
              'Content-Disposition',
              `attachment; filename*=UTF-8''${encodeURIComponent(file.name)}`,
            )
          }
          if (file.mime.startsWith('image/')) {
            const imgAsset = readMockAsset(`image_${(idx % 4) + 1}.jpeg`)
            if (imgAsset) {
              res.statusCode = 200
              res.setHeader('Content-Type', 'image/jpeg')
              res.setHeader('Cache-Control', 'no-cache')
              res.end(imgAsset)
              return
            }
            const svg = makeCoverSvg(
              '#1f2937',
              '#f9fafb',
              `${work.author_name} · 第 ${idx + 1} 张`,
              work.title.slice(0, 20),
              work.orientation,
            )
            res.statusCode = 200
            res.setHeader('Content-Type', 'image/svg+xml')
            res.end(svg)
            return
          }
          // 无法播放的编码测试案例（id=108）返回空字节触发解码降级提示
          if (work.unplayable) {
            res.statusCode = 200
            res.setHeader('Content-Type', file.mime)
            res.end(Buffer.alloc(0))
            return
          }
          // 其余视频返回真实可播放的 MP4 素材（支持 Range）
          const videoName =
            work.type === 'live_photo'
              ? 'live_clip.mp4'
              : work.orientation === 'portrait'
                ? 'video_a.mp4'
                : 'video_b.mp4'
          const videoBuf = readMockAsset(videoName)
          if (videoBuf) {
            sendBufferWithRange(req, res, videoBuf, 'video/mp4')
            return
          }
          res.statusCode = 200
          res.setHeader('Content-Type', file.mime)
          res.end(Buffer.alloc(0))
          return
        }

        const workMatch = pathname.match(/^\/works\/(\d+)$/)
        if (workMatch && method === 'GET') {
          const id = Number(workMatch[1])
          const work = state.works.find((w) => w.id === id)
          if (!work) {
            sendError(res, 404, 'not_found', '作品不存在')
            return
          }
          sendJson(res, 200, toWorkDetail(work))
          return
        }

        // Settings
        if (pathname === '/settings' && method === 'GET') {
          sendJson(res, 200, state.settings)
          return
        }
        if (pathname === '/settings/next-run' && method === 'GET') {
          const windowStart = url.searchParams.get('window_start') || ''
          const windowEnd = url.searchParams.get('window_end') || ''
          const weekdaysRaw = url.searchParams.get('weekdays') || ''
          const weekdays = weekdaysRaw
            .split(',')
            .map((s) => Number(s.trim()))
            .filter((n) => Number.isInteger(n) && n >= 1 && n <= 7)
          if (!windowStart || !windowEnd || windowStart === windowEnd || weekdays.length === 0) {
            sendError(res, 422, 'validation_error', '定时参数无效。')
            return
          }
          sendJson(res, 200, { next_run_at: computeNextRunIso(windowStart, weekdays) })
          return
        }
        if (pathname === '/settings' && method === 'PUT') {
          const body = (await readJsonBody(req)) as unknown as Settings
          if (!body.schedule || !body.download) {
            sendError(res, 422, 'validation_error', '请提交完整的设置项。')
            return
          }
          if (body.schedule.window_start === body.schedule.window_end) {
            sendError(res, 422, 'validation_error', '开始时间与结束时间不能相同。', {
              'schedule.window_end': '开始时间与结束时间不能相同',
            })
            return
          }
          if (!Array.isArray(body.schedule.weekdays) || body.schedule.weekdays.length === 0) {
            sendError(res, 422, 'validation_error', '请至少选择一天运行。', {
              'schedule.weekdays': '请至少选择一天运行',
            })
            return
          }
          state.settings = {
            schedule: {
              enabled: Boolean(body.schedule.enabled),
              window_start: String(body.schedule.window_start),
              window_end: String(body.schedule.window_end),
              weekdays: body.schedule.weekdays.map(Number),
            },
            download: {
              concurrency: Math.min(4, Math.max(1, Number(body.download.concurrency || 3))),
              min_free_gb: Math.min(1000, Math.max(1, Number(body.download.min_free_gb || 10))),
              original_quality: body.download.original_quality !== false,
            },
          }
          sendJson(res, 200, state.settings)
          return
        }

        sendError(res, 404, 'not_found', '接口不存在')
      })
    },
  }
}
