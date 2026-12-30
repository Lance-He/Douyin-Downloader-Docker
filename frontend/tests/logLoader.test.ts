import { describe, expect, it, vi } from 'vitest'
import { createIncrementalLogLoader } from '@/utils/logLoader'
import type { RunLogsResponse } from '@/api/types'

describe('createIncrementalLogLoader 日志增量加载', () => {
  it('按 after 增量拉取并自动去重', async () => {
    const fetchLogs = vi
      .fn<(runId: number, after: number, limit: number) => Promise<RunLogsResponse>>()
      .mockResolvedValueOnce({
        items: [
          { id: 1, time: '2026-12-29T01:00:01+08:00', level: 'info', message: '开始' },
          { id: 2, time: '2026-12-29T01:00:02+08:00', level: 'info', message: '拉取第 1 页' },
        ],
        last_id: 2,
        has_more: false,
      })
      .mockResolvedValueOnce({
        items: [
          { id: 2, time: '2026-12-29T01:00:02+08:00', level: 'info', message: '拉取第 1 页' },
          { id: 3, time: '2026-12-29T01:00:05+08:00', level: 'warning', message: '重试一次' },
        ],
        last_id: 3,
        has_more: false,
      })

    const loader = createIncrementalLogLoader(fetchLogs, 200)

    const s1 = await loader.loadNext(10)
    expect(fetchLogs).toHaveBeenNthCalledWith(1, 10, 0, 200, undefined)
    expect(s1.logs.map((l) => l.id)).toEqual([1, 2])
    expect(s1.lastId).toBe(2)

    const s2 = await loader.loadNext(10)
    expect(fetchLogs).toHaveBeenNthCalledWith(2, 10, 2, 200, undefined)
    expect(s2.logs.map((l) => l.id)).toEqual([1, 2, 3])
    expect(s2.lastId).toBe(3)
  })

  it('has_more 为 true 时自动续拉下一页', async () => {
    const fetchLogs = vi
      .fn<(runId: number, after: number, limit: number) => Promise<RunLogsResponse>>()
      .mockResolvedValueOnce({
        items: [{ id: 1, time: '2026-12-29T01:00:01+08:00', level: 'info', message: 'L1' }],
        last_id: 1,
        has_more: true,
      })
      .mockResolvedValueOnce({
        items: [{ id: 2, time: '2026-12-29T01:00:02+08:00', level: 'info', message: 'L2' }],
        last_id: 2,
        has_more: false,
      })

    const loader = createIncrementalLogLoader(fetchLogs, 1)
    const state = await loader.loadNext(5)

    expect(fetchLogs).toHaveBeenCalledTimes(2)
    expect(state.logs.map((l) => l.id)).toEqual([1, 2])
    expect(state.hasMore).toBe(false)
  })

  it('切换任务 ID 时清空旧日志并从 after=0 重新拉取', async () => {
    const fetchLogs = vi
      .fn<(runId: number, after: number, limit: number) => Promise<RunLogsResponse>>()
      .mockResolvedValueOnce({
        items: [{ id: 10, time: '2026-12-29T01:00:01+08:00', level: 'info', message: 'Run 1' }],
        last_id: 10,
        has_more: false,
      })
      .mockResolvedValueOnce({
        items: [{ id: 1, time: '2026-12-29T02:00:01+08:00', level: 'info', message: 'Run 2' }],
        last_id: 1,
        has_more: false,
      })

    const loader = createIncrementalLogLoader(fetchLogs, 200)
    await loader.loadNext(1)
    const s2 = await loader.loadNext(2)

    expect(fetchLogs).toHaveBeenNthCalledWith(2, 2, 0, 200, undefined)
    expect(s2.runId).toBe(2)
    expect(s2.logs.map((l) => l.message)).toEqual(['Run 2'])
  })
})
