<template>
  <div class="auth-page">
    <main class="auth-card">
      <AppLogo :size="40" class="auth-logo" />
      <h1 class="auth-title">抖音订阅下载器</h1>
      <p class="auth-subtitle">请输入管理员密码继续访问。</p>

      <el-form
        ref="formRef"
        :model="form"
        :rules="rules"
        label-position="top"
        @submit.prevent="handleSubmit"
      >
        <el-form-item label="管理员密码" prop="password">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            autocomplete="current-password"
            placeholder="请输入管理员密码"
          />
        </el-form-item>

        <el-alert
          v-if="submitError"
          :title="submitError"
          type="error"
          show-icon
          :closable="false"
          class="form-alert"
        />

        <ActionFeedbackButton
          :state="btnState"
          loading-text="验证中…"
          success-text="已登录"
          error-text="密码错误"
        >
          登录
        </ActionFeedbackButton>
      </el-form>

      <p class="reset-hint">
        忘记密码？可在 NAS 终端执行：
        <code class="mono-text">docker exec -it &lt;容器名&gt; python -m app.cli reset-password</code>
      </p>
    </main>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { FormInstance, FormRules } from 'element-plus'
import { api } from '@/api/endpoints'
import { getErrorMessage } from '@/api/client'
import { loadAuthState, refreshCookieBanner } from '@/state/appState'
import { notifySuccess } from '@/utils/feedback'
import ActionFeedbackButton, {
  type FeedbackButtonState,
} from '@/components/leibox/ActionFeedbackButton.vue'
import AppLogo from '@/components/AppLogo.vue'

const route = useRoute()
const router = useRouter()
const formRef = ref<FormInstance>()
const btnState = ref<FeedbackButtonState>('idle')
const submitError = ref('')

const form = reactive({
  password: '',
})

const rules: FormRules<typeof form> = {
  password: [{ required: true, message: '请输入管理员密码', trigger: 'blur' }],
}

async function handleSubmit() {
  submitError.value = ''
  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return

  btnState.value = 'loading'
  try {
    await api.login(form.password)
    await loadAuthState(true)
    await refreshCookieBanner()
    btnState.value = 'success'
    notifySuccess('登录成功')
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    const safeRedirect = redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : '/'
    await router.replace(safeRedirect)
  } catch (err) {
    btnState.value = 'error'
    submitError.value = getErrorMessage(err, '登录失败，请检查密码后重试。')
    setTimeout(() => {
      btnState.value = 'idle'
    }, 1000)
  }
}
</script>

<style scoped>
.auth-page {
  min-height: 100vh;
  min-height: 100dvh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: calc(20px + env(safe-area-inset-top, 0px))
    calc(16px + env(safe-area-inset-right, 0px))
    calc(20px + env(safe-area-inset-bottom, 0px))
    calc(16px + env(safe-area-inset-left, 0px));
}

.auth-card {
  width: 100%;
  max-width: 400px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-dialog);
  box-shadow: var(--app-panel-shadow);
  padding: 32px 28px;
}

.auth-logo {
  margin-bottom: 14px;
}

.auth-title {
  margin: 0 0 6px;
  font-size: 20px;
  font-weight: 600;
}

.auth-subtitle {
  margin: 0 0 22px;
  font-size: 13px;
  color: var(--app-text-muted);
}

.form-alert {
  margin-bottom: 14px;
}

.reset-hint {
  margin: 20px 0 0;
  font-size: 12px;
  color: var(--app-text-muted);
  line-height: 1.6;
  overflow-wrap: anywhere;
}
</style>
