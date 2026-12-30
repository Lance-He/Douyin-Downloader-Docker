<!--
  来源参照：LeiBox `otp-verification` (https://leibox.pantoria.cn/docs/components/otp-verification)
  设计参考：sucodee (https://x.com/bestsaasdesigns/status/2111020282551132539/video/1)
  改造说明：提取按钮内的等待 / 成功 / 失败微反馈，用于登录、首次设置与修改密码提交按钮，纯 Vue 3 + CSS 实现。
-->
<template>
  <button
    :type="nativeType"
    class="lb-feedback-btn touch-target"
    :class="[`state-${state}`, { 'is-block': block }]"
    :disabled="disabled || state === 'loading'"
    @click="$emit('click', $event)"
  >
    <span v-if="state === 'loading'" class="lb-spinner" aria-hidden="true" />
    <span v-else-if="state === 'success'" class="lb-state-icon" aria-hidden="true">✓</span>
    <span v-else-if="state === 'error'" class="lb-state-icon" aria-hidden="true">!</span>
    <span class="lb-btn-text">
      <template v-if="state === 'loading'">{{ loadingText }}</template>
      <template v-else-if="state === 'success'">{{ successText }}</template>
      <template v-else-if="state === 'error'">{{ errorText }}</template>
      <template v-else><slot /></template>
    </span>
  </button>
</template>

<script setup lang="ts">
export type FeedbackButtonState = 'idle' | 'loading' | 'success' | 'error'

withDefaults(
  defineProps<{
    state?: FeedbackButtonState
    nativeType?: 'button' | 'submit' | 'reset'
    disabled?: boolean
    block?: boolean
    loadingText?: string
    successText?: string
    errorText?: string
  }>(),
  {
    state: 'idle',
    nativeType: 'submit',
    disabled: false,
    block: true,
    loadingText: '验证中…',
    successText: '已完成',
    errorText: '请重试',
  },
)

defineEmits<{
  click: [event: MouseEvent]
}>()
</script>

<style scoped>
.lb-feedback-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  height: 42px;
  padding: 0 22px;
  border: 0;
  border-radius: var(--app-radius-pill);
  background: var(--app-primary);
  color: var(--app-primary-fg);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color var(--app-transition), transform var(--app-transition),
    opacity var(--app-transition);
}

.lb-feedback-btn.is-block {
  width: 100%;
}

.lb-feedback-btn:hover:not(:disabled) {
  background: var(--app-primary-hover);
}

.lb-feedback-btn:active:not(:disabled) {
  transform: scale(0.98);
}

.lb-feedback-btn:disabled {
  opacity: 0.72;
  cursor: not-allowed;
}

.lb-feedback-btn.state-success {
  background: var(--app-success);
  color: #ffffff;
}

.lb-feedback-btn.state-error {
  background: var(--app-danger);
  color: #ffffff;
  animation: lb-shake 280ms ease;
}

.lb-spinner {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 2px solid currentColor;
  border-right-color: transparent;
  animation: lb-spin 700ms linear infinite;
}

.lb-state-icon {
  font-weight: 700;
  font-size: 14px;
}

@keyframes lb-spin {
  to {
    transform: rotate(360deg);
  }
}

@keyframes lb-shake {
  0%,
  100% {
    transform: translateX(0);
  }
  25% {
    transform: translateX(-5px);
  }
  75% {
    transform: translateX(5px);
  }
}
</style>
