<template>
  <div class="auth-page">
    <main class="auth-card">
      <AppLogo :size="40" class="auth-logo" />
      <h1 class="auth-title">初始化设置</h1>
      <p class="auth-subtitle">首次使用请设置管理员密码，并阅读确认免责声明。</p>

      <StateView
        :loading="loadingState"
        :error="loadError"
        error-title="无法获取系统状态"
        @retry="fetchState"
      >
        <el-form
          ref="formRef"
          :model="form"
          :rules="rules"
          label-position="top"
          @submit.prevent="handleSubmit"
        >
          <el-form-item label="管理员密码" prop="password" :error="fieldErrors.password">
            <el-input
              v-model="form.password"
              type="password"
              show-password
              autocomplete="new-password"
              placeholder="请输入 8–128 位密码"
            />
          </el-form-item>

          <el-form-item label="确认密码" prop="confirmPassword">
            <el-input
              v-model="form.confirmPassword"
              type="password"
              show-password
              autocomplete="new-password"
              placeholder="请再次输入管理员密码"
            />
          </el-form-item>

          <div class="disclaimer-section">
            <div class="disclaimer-label">免责声明</div>
            <div class="disclaimer-box" tabindex="0" aria-label="免责声明内容">
              {{ disclaimerText }}
            </div>
          </div>

          <el-form-item prop="acceptDisclaimer" :error="fieldErrors.accept_disclaimer">
            <el-checkbox v-model="form.acceptDisclaimer">
              我已阅读并同意上述免责声明
            </el-checkbox>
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
            loading-text="正在初始化…"
            success-text="已完成"
            error-text="请检查表单"
          >
            完成设置并进入
          </ActionFeedbackButton>
        </el-form>
      </StateView>
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import type { FormInstance, FormRules } from 'element-plus'
import { api } from '@/api/endpoints'
import { ApiRequestError, getErrorMessage } from '@/api/client'
import { appState, loadAuthState, refreshCookieBanner } from '@/state/appState'
import { notifySuccess } from '@/utils/feedback'
import StateView from '@/components/StateView.vue'
import ActionFeedbackButton, {
  type FeedbackButtonState,
} from '@/components/leibox/ActionFeedbackButton.vue'
import AppLogo from '@/components/AppLogo.vue'

const router = useRouter()
const formRef = ref<FormInstance>()
const loadingState = ref(true)
const loadError = ref<string | null>(null)
const btnState = ref<FeedbackButtonState>('idle')
const submitError = ref('')
const fieldErrors = reactive<{ password?: string; accept_disclaimer?: string }>({})

const form = reactive({
  password: '',
  confirmPassword: '',
  acceptDisclaimer: false,
})

const disclaimerText = computed(() => {
  return (
    appState.auth?.disclaimer ||
    '本工具仅供个人在局域网内备份与学习使用，请遵守相关法律法规及平台服务协议，勿用于商业用途或侵犯他人权益。'
  )
})

const rules: FormRules<typeof form> = {
  password: [
    { required: true, message: '请输入管理员密码', trigger: 'blur' },
    { min: 8, max: 128, message: '密码长度需在 8 到 128 位之间', trigger: 'blur' },
  ],
  confirmPassword: [
    { required: true, message: '请再次输入密码', trigger: 'blur' },
    {
      validator: (_rule, value: string, callback) => {
        if (value !== form.password) {
          callback(new Error('两次输入的密码不一致'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
  acceptDisclaimer: [
    {
      validator: (_rule, value: boolean, callback) => {
        if (!value) {
          callback(new Error('请先阅读并同意免责声明'))
        } else {
          callback()
        }
      },
      trigger: 'change',
    },
  ],
}

async function fetchState() {
  loadingState.value = true
  loadError.value = null
  try {
    const auth = await loadAuthState(true)
    if (auth.initialized) {
      await router.replace(auth.authenticated ? { name: 'dashboard' } : { name: 'login' })
    }
  } catch (err) {
    loadError.value = getErrorMessage(err, '无法连接到服务，请稍后重试。')
  } finally {
    loadingState.value = false
  }
}

async function handleSubmit() {
  submitError.value = ''
  fieldErrors.password = undefined
  fieldErrors.accept_disclaimer = undefined

  const valid = await formRef.value?.validate().catch(() => false)
  if (!valid) return

  btnState.value = 'loading'
  try {
    await api.setup(form.password)
    await loadAuthState(true)
    await refreshCookieBanner()
    btnState.value = 'success'
    notifySuccess('初始化完成，已自动登录')
    await router.replace({ name: 'dashboard' })
  } catch (err) {
    btnState.value = 'error'
    if (err instanceof ApiRequestError && err.fields) {
      fieldErrors.password = err.fields.password
      fieldErrors.accept_disclaimer = err.fields.accept_disclaimer
    }
    submitError.value = getErrorMessage(err, '初始化失败，请重试。')
    setTimeout(() => {
      btnState.value = 'idle'
    }, 1000)
  }
}

onMounted(() => {
  void fetchState()
})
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
  max-width: 460px;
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

.disclaimer-section {
  margin-bottom: 12px;
}

.disclaimer-label {
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 6px;
  color: var(--app-text);
}

.disclaimer-box {
  max-height: 150px;
  overflow-y: auto;
  padding: 12px 14px;
  border-radius: 16px;
  border: 1px solid var(--app-border);
  background: var(--app-surface-muted);
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.6;
  white-space: pre-wrap;
}

.form-alert {
  margin-bottom: 14px;
}
</style>
