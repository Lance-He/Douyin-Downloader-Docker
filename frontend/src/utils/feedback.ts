import { h } from 'vue'
import { ElMessage, type MessageHandler } from 'element-plus'

/**
 * 7.8 反馈规范：
 * - 成功提示 2 秒消失
 * - 错误提示 5 秒，可手动关闭
 */
export function notifySuccess(message: string): MessageHandler {
  return ElMessage.success({
    message,
    duration: 2000,
    showClose: false,
  })
}

export function notifyInfo(message: string): MessageHandler {
  return ElMessage.info({
    message,
    duration: 2500,
    showClose: false,
  })
}

export function notifyWarning(message: string): MessageHandler {
  return ElMessage.warning({
    message,
    duration: 4000,
    showClose: true,
  })
}

export function notifyError(message: string): MessageHandler {
  return ElMessage.error({
    message,
    duration: 5000,
    showClose: true,
  })
}

/**
 * 带单个操作按钮的提示（例如：停用订阅 5 秒撤销、单独运行后“查看任务”）
 */
export function notifyAction(options: {
  message: string
  actionText: string
  duration?: number
  type?: 'success' | 'info' | 'warning'
  onAction: () => void
}): MessageHandler {
  let handler: MessageHandler | null = null
  const content = h(
    'span',
    { style: 'display:inline-flex;align-items:center;gap:10px;' },
    [
      h('span', options.message),
      h(
        'button',
        {
          type: 'button',
          style:
            'border:0;background:transparent;padding:0;color:var(--app-accent);font-weight:600;cursor:pointer;text-decoration:underline;font-size:inherit;',
          onClick: () => {
            handler?.close()
            options.onAction()
          },
        },
        options.actionText,
      ),
    ],
  )
  handler = ElMessage({
    type: options.type ?? 'success',
    message: content,
    duration: options.duration ?? 5000,
    showClose: true,
  })
  return handler
}
