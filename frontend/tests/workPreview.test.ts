import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import WorkViewer from '@/components/WorkViewer.vue'
import { api } from '@/api/endpoints'
import type { WorkDetail } from '@/api/types'

function makeWorkDetail(id: number, title: string, files: WorkDetail['files'] = []): WorkDetail {
  return {
    id,
    aweme_id: `7450000000000000${id}`,
    subscription_id: 1,
    author_name: `作者${id}`,
    title,
    type: 'gallery',
    status: 'completed',
    published_at: '2026-12-28T12:00:00+08:00',
    downloaded_at: '2026-12-29T01:00:00+08:00',
    duration: null,
    file_count: files.length,
    size_bytes: 1024,
    cover_url: null,
    share_url: `https://www.douyin.com/video/${id}`,
    error: null,
    files,
  }
}

const globalStubs = {
  Teleport: true,
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-alert': {
    props: ['title', 'description'],
    template: '<div class="alert-stub">{{ title }} {{ description }}<slot /></div>',
  },
  'el-button': {
    props: ['disabled'],
    template: '<button :disabled="disabled"><slot /></button>',
  },
  'el-dropdown': {
    emits: ['visible-change'],
    template: '<div class="dropdown-stub"><slot /><slot name="dropdown" /></div>',
  },
  'el-dropdown-menu': { template: '<div><slot /></div>' },
  'el-dropdown-item': { template: '<div><slot /></div>' },
  'el-drawer': {
    props: ['modelValue'],
    template: '<div v-if="modelValue"><slot /></div>',
  },
}

describe('WorkViewer 竞态丢弃、降级与快捷键接管', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    document.body.classList.remove('app-scroll-locked')
  })

  it('快速切换作品时，后返回的旧请求响应会被丢弃，不会覆盖当前作品', async () => {
    let resolveFirst!: (v: WorkDetail) => void
    let resolveSecond!: (v: WorkDetail) => void
    const signals: AbortSignal[] = []

    vi.spyOn(api, 'getWork').mockImplementation((id: number, signal?: AbortSignal) => {
      if (signal) signals.push(signal)
      return new Promise<WorkDetail>((resolve) => {
        if (id === 101) resolveFirst = resolve
        if (id === 102) resolveSecond = resolve
      })
    })

    const wrapper = mount(WorkViewer, {
      props: { visible: true, workId: 101, currentPosition: 1, totalCount: 2, canNext: true },
      global: { stubs: globalStubs },
    })

    await wrapper.setProps({ workId: 102, currentPosition: 2 })
    expect(signals[0]?.aborted).toBe(true)

    resolveSecond(makeWorkDetail(102, '作品二（当前）'))
    await flushPromises()
    expect(wrapper.text()).toContain('作品二（当前）')

    resolveFirst(makeWorkDetail(101, '作品一（过期）'))
    await flushPromises()
    expect(wrapper.text()).toContain('作品二（当前）')
    expect(wrapper.text()).not.toContain('作品一（过期）')
    wrapper.unmount()
  })

  it('预览图片加载失败时显示降级提示而非破图', async () => {
    vi.spyOn(api, 'getWork').mockResolvedValue(
      makeWorkDetail(201, '图集测试', [
        {
          index: 0,
          name: 'bad.heic',
          mime: 'image/heic',
          size_bytes: 2048,
          url: '/api/v1/works/201/files/0',
          exists: true,
          width: 1080,
          height: 1440,
          codec: null,
          source: null,
        },
      ]),
    )

    const wrapper = mount(WorkViewer, {
      props: { visible: true, workId: 201 },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    const img = wrapper.find('img.stage-image')
    expect(img.exists()).toBe(true)

    await img.trigger('error')
    expect(wrapper.find('img.stage-image').exists()).toBe(false)
    expect(wrapper.text()).toContain('图片无法在线预览')
    expect(wrapper.text()).toContain('下载到本机查看')
    wrapper.unmount()
  })

  it('pending 状态作品显示“立即下载”按钮，文件缺失显示恢复提示', async () => {
    vi.spyOn(api, 'getWork').mockResolvedValueOnce({
      ...makeWorkDetail(301, '待下载测试作品', []),
      status: 'pending',
    })

    const wrapper = mount(WorkViewer, {
      props: { visible: true, workId: 301 },
      global: { stubs: globalStubs },
    })
    await flushPromises()
    expect(wrapper.text()).toContain('立即下载')

    vi.spyOn(api, 'getWork').mockResolvedValueOnce(
      makeWorkDetail(302, '文件缺失作品', [
        {
          index: 0,
          name: 'missing.mp4',
          mime: 'video/mp4',
          size_bytes: 1000,
          url: '/api/v1/works/302/files/0',
          exists: false,
          width: null,
          height: null,
          codec: null,
          source: null,
        },
      ]),
    )
    await wrapper.setProps({ workId: 302 })
    await flushPromises()
    expect(wrapper.text()).toContain('本地文件已缺失')
    wrapper.unmount()
  })

  it('键盘左右方向键和 Esc 统一接管，按一次触发一次，输入框内不响应', async () => {
    vi.spyOn(api, 'getWork').mockResolvedValue(makeWorkDetail(401, '快捷键测试'))

    const wrapper = mount(WorkViewer, {
      props: { visible: true, workId: 401, canPrev: true, canNext: true },
      global: { stubs: globalStubs },
    })
    await flushPromises()

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', cancelable: true }))
    expect(wrapper.emitted('next')).toHaveLength(1)

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', cancelable: true }))
    expect(wrapper.emitted('prev')).toHaveLength(1)

    // 输入框内不响应快捷键
    const input = document.createElement('input')
    document.body.appendChild(input)
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }))
    expect(wrapper.emitted('next')).toHaveLength(1)
    document.body.removeChild(input)

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }))
    expect(wrapper.emitted('update:visible')?.[0]).toEqual([false])
    wrapper.unmount()
  })

  it('切换作品加载中与加载失败时不展示旧作品详情', async () => {
    let rejectSecond!: (err: Error) => void
    vi.spyOn(api, 'getWork').mockImplementation((id: number) => {
      if (id === 501) return Promise.resolve(makeWorkDetail(501, '旧作品标题'))
      return new Promise<WorkDetail>((_resolve, reject) => {
        rejectSecond = reject
      })
    })

    const wrapper = mount(WorkViewer, {
      props: { visible: true, workId: 501, currentPosition: 1, totalCount: 2, canNext: true },
      global: { stubs: globalStubs },
    })
    await flushPromises()
    expect(wrapper.text()).toContain('旧作品标题')

    // 切换到 502（请求尚未返回）时，信息栏不应再显示旧作品标题
    await wrapper.setProps({ workId: 502, currentPosition: 2 })
    expect(wrapper.text()).not.toContain('旧作品标题')

    // 请求失败时也不残留旧详情
    rejectSecond(new Error('模拟加载失败'))
    await flushPromises()
    expect(wrapper.text()).not.toContain('旧作品标题')
    expect(wrapper.text()).toContain('模拟加载失败')
    wrapper.unmount()
  })

  it('打开“⋯”菜单时按 Esc 先关闭菜单，不关闭查看器', async () => {
    vi.spyOn(api, 'getWork').mockResolvedValue(makeWorkDetail(601, '菜单 Esc 测试'))

    const ElDropdownStub = {
      name: 'ElDropdown',
      emits: ['visible-change'],
      template: '<div class="dropdown-stub"><slot /><slot name="dropdown" /></div>',
    }

    const wrapper = mount(WorkViewer, {
      props: { visible: true, workId: 601 },
      global: {
        stubs: {
          ...globalStubs,
          'el-dropdown': ElDropdownStub,
        },
      },
    })
    await flushPromises()

    const dd = wrapper.findComponent(ElDropdownStub)
    expect(dd.exists()).toBe(true)

    dd.vm.$emit('visible-change', true)
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }))
    expect(wrapper.emitted('update:visible')).toBeUndefined()

    // 菜单关闭后再按 Esc 才关闭查看器
    dd.vm.$emit('visible-change', false)
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true }))
    expect(wrapper.emitted('update:visible')?.[0]).toEqual([false])
    wrapper.unmount()
  })

  it('视频默认有声；被浏览器拦截时静音播放并提示，点击后恢复且切换作品仍有声', async () => {
    localStorage.clear()
    localStorage.setItem('dy_viewer_muted', 'true') // 旧版本留下的默认静音不应生效
    const videoFile = (id: number): WorkDetail['files'][number] => ({
      index: 0,
      name: 'a.mp4',
      mime: 'video/mp4',
      size_bytes: 1,
      url: `/api/v1/works/${id}/files/0`,
      exists: true,
      width: 1,
      height: 1,
      codec: 'h264',
      source: null,
    })
    vi.spyOn(api, 'getWork').mockImplementation(async (id: number) =>
      makeWorkDetail(id, `视频${id}`, [videoFile(id)]),
    )
    let allowSound = false
    vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(async function (
      this: HTMLMediaElement,
    ) {
      if (!this.muted && !allowSound) throw new DOMException('blocked', 'NotAllowedError')
    })

    const wrapper = mount(WorkViewer, {
      props: { visible: true, workId: 701 },
      global: { stubs: globalStubs },
    })
    await flushPromises()
    const video = wrapper.find('video').element
    expect(video.muted).toBe(true)
    expect(localStorage.getItem('dy_viewer_muted_v2')).toBeNull()

    allowSound = true
    await wrapper.find('.stage-unmute-btn').trigger('click')
    expect(video.muted).toBe(false)
    expect(wrapper.find('.stage-unmute-btn').exists()).toBe(false)

    await wrapper.setProps({ workId: 702 })
    await flushPromises()
    const next = wrapper.find('video').element
    expect(next).toBe(video) // 复用同一个元素，保住有声播放权限
    expect(next.getAttribute('src')).toContain('/702/')
    expect(next.muted).toBe(false)
    wrapper.unmount()
  })
})
