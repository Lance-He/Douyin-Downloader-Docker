import { ElMessageBox } from 'element-plus'
import { lockPageScroll } from './scrollLock'

export interface ConfirmOptions {
  title: string
  message: string
  confirmText?: string
  cancelText?: string
  type?: 'info' | 'warning'
}

export interface DangerConfirmOptions {
  title: string
  message: string
  confirmText: string
  cancelText?: string
}

/**
 * 简单确认（7.4 操作分级）
 */
export async function confirmAction(options: ConfirmOptions): Promise<boolean> {
  const unlock = lockPageScroll()
  try {
    await ElMessageBox.confirm(options.message, options.title, {
      confirmButtonText: options.confirmText ?? '确定',
      cancelButtonText: options.cancelText ?? '取消',
      type: options.type ?? 'info',
      closeOnClickModal: false,
    })
    return true
  } catch {
    return false
  } finally {
    unlock()
  }
}

/**
 * 危险确认（红色主按钮，写明后果）
 */
export async function confirmDanger(options: DangerConfirmOptions): Promise<boolean> {
  const unlock = lockPageScroll()
  try {
    await ElMessageBox.confirm(options.message, options.title, {
      confirmButtonText: options.confirmText,
      cancelButtonText: options.cancelText ?? '取消',
      type: 'warning',
      confirmButtonClass: 'el-button--danger',
      closeOnClickModal: false,
    })
    return true
  } catch {
    return false
  } finally {
    unlock()
  }
}

/**
 * 未保存修改放弃确认
 */
export async function confirmDiscardChanges(
  message = '当前有未保存的内容，关闭后将会丢失。确定放弃修改吗？',
): Promise<boolean> {
  return confirmDanger({
    title: '放弃未保存的修改',
    message,
    confirmText: '放弃修改',
    cancelText: '继续编辑',
  })
}
