import { describe, expect, it, vi } from 'vitest'
import { decodeImportBytes } from '@/utils/importFile'
import {
  isDownloadDirty,
  isScheduleDirty,
  mergeDownloadSettings,
  mergeScheduleSettings,
} from '@/utils/settingsMerge'
import {
  getSavedScrollPosition,
  makeQuerySignature,
  saveScrollPosition,
  summarizeCookieList,
} from '@/state/appState'
import { copyText } from '@/utils/clipboard'
import { formatWorkFileResolution } from '@/utils/format'
import type { CookieList, Settings } from '@/api/types'

describe('1.1.0 核心工具函数', () => {
  it('decodeImportBytes 先按 UTF-8 严格解码并去 BOM，失败回退 GB18030', () => {
    // UTF-8 with BOM
    const utf8Text = '主页链接,昵称,备注,启用\nhttps://www.douyin.com/user/MS4wTest,测试博主,备注,是'
    const utf8Bytes = new Uint8Array([0xef, 0xbb, 0xbf, ...new TextEncoder().encode(utf8Text)])
    const res1 = decodeImportBytes(utf8Bytes)
    expect(res1.encoding).toBe('utf-8')
    expect(res1.text).toBe(utf8Text)

    // GB18030 编码的“中文”（0xD6 0xD0 0xCE 0xC4）在严格 UTF-8 下会失败并回退到 GB18030
    const gbBytes = new Uint8Array([0xd6, 0xd0, 0xce, 0xc4])
    const res2 = decodeImportBytes(gbBytes)
    expect(res2.encoding).toBe('gb18030')
    expect(res2.text).toBe('中文')
  })

  it('设置两组共用 PUT /settings 时互不影响', () => {
    const saved: Settings = {
      schedule: { enabled: true, window_start: '04:00', window_end: '07:00', weekdays: [1, 3, 5] },
      download: { concurrency: 3, min_free_gb: 10, original_quality: true },
    }

    const scheduleDraft = {
      enabled: false,
      window_start: '23:00',
      window_end: '02:00',
      weekdays: [7, 1],
    }
    const downloadDraft = {
      concurrency: 4,
      min_free_gb: 50,
      original_quality: false,
    }

    expect(isScheduleDirty(saved, scheduleDraft)).toBe(true)
    expect(isDownloadDirty(saved, downloadDraft)).toBe(true)

    // 只保存定时组，下载组必须保持 saved 原值
    const mergedSchedule = mergeScheduleSettings(saved, scheduleDraft)
    expect(mergedSchedule.schedule).toEqual({
      enabled: false,
      window_start: '23:00',
      window_end: '02:00',
      weekdays: [1, 7],
    })
    expect(mergedSchedule.download).toEqual(saved.download)

    // 只保存下载组，定时组必须保持 saved 原值
    const mergedDownload = mergeDownloadSettings(saved, downloadDraft)
    expect(mergedDownload.download).toEqual(downloadDraft)
    expect(mergedDownload.schedule).toEqual(saved.schedule)
  })

  it('summarizeCookieList 正确汇总多 Cookie 状态', () => {
    const emptyList: CookieList = { items: [], pending_apply: false }
    expect(summarizeCookieList(emptyList).status).toBe('missing')

    const mixedList: CookieList = {
      pending_apply: false,
      items: [
        {
          id: 1,
          name: '主号',
          enabled: true,
          status: 'valid',
          active: true,
          logged_in: true,
          masked: 'sessionid_ss=ab****',
          cooldown_until: null,
          updated_at: '2026-12-30T00:00:00+08:00',
          checked_at: null,
          last_used_at: null,
          message: null,
        },
        {
          id: 2,
          name: '旧号',
          enabled: true,
          status: 'invalid',
          active: false,
          logged_in: false,
          masked: 'ttwid=cd****',
          cooldown_until: null,
          updated_at: '2026-12-30T00:00:00+08:00',
          checked_at: null,
          last_used_at: null,
          message: '失效',
        },
      ],
    }
    const summary = summarizeCookieList(mixedList)
    expect(summary.status).toBe('valid')
    expect(summary.total).toBe(2)
    expect(summary.enabled).toBe(2)
    expect(summary.invalid).toBe(1)
    expect(summary.active).toEqual({ id: 1, name: '主号' })
  })

  it('formatWorkFileResolution 正常格式化原画、列表与旧数据空值', () => {
    expect(
      formatWorkFileResolution({ width: 1080, height: 1920, codec: 'h264', source: 'original' }),
    ).toBe('1080 × 1920 · H264 · 原画')
    expect(
      formatWorkFileResolution({ width: 1920, height: 1080, codec: 'h265', source: 'list' }),
    ).toBe('1920 × 1080 · H265 · 列表最高')
    expect(
      formatWorkFileResolution({ width: null, height: null, codec: null, source: null }),
    ).toBe('—')
  })

  it('copyText 在无 navigator.clipboard 的非安全上下文回退到 execCommand', async () => {
    const origClipboard = navigator.clipboard
    const origExecCommand = document.execCommand
    try {
      Object.defineProperty(navigator, 'clipboard', {
        value: undefined,
        configurable: true,
      })
      const execSpy = vi.fn().mockReturnValue(true)
      document.execCommand = execSpy

      await copyText('测试日志行 1\n测试日志行 2')
      expect(execSpy).toHaveBeenCalledWith('copy')
    } finally {
      Object.defineProperty(navigator, 'clipboard', {
        value: origClipboard,
        configurable: true,
      })
      document.execCommand = origExecCommand
    }
  })

  it('滚动位置恢复区分筛选条件签名，条件变化时回顶部', () => {
    const sigA = makeQuerySignature({ subscription_id: '1', page: '2' })
    const sigB = makeQuerySignature({ subscription_id: '2', page: '1' })
    expect(sigA).not.toBe(sigB)

    saveScrollPosition('works', 680, sigA)
    expect(getSavedScrollPosition('works', sigA)).toBe(680)
    expect(getSavedScrollPosition('works', sigB)).toBe(0)
  })
})
