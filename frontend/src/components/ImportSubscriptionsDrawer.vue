<template>
  <AppDrawer
    :model-value="modelValue"
    :title="drawerTitle"
    :dirty="isDirty"
    @update:model-value="onClose"
  >
    <!-- 步骤指示条（柔光胶囊风格） -->
    <div class="steps-bar" aria-label="导入步骤">
      <span class="step-pill" :class="{ active: step === 1, done: step > 1 }">1. 输入或选文件</span>
      <span class="step-sep" aria-hidden="true">›</span>
      <span class="step-pill" :class="{ active: step === 2, done: step > 2 }">2. 预览确认</span>
      <span class="step-sep" aria-hidden="true">›</span>
      <span class="step-pill" :class="{ active: step === 3 }">3. 导入结果</span>
    </div>

    <!-- 步骤 1：粘贴或上传文件（参照 LeiBox share-invite 胶囊输入行） -->
    <div v-if="step === 1" class="step-body">
      <p class="muted-text step-desc">
        支持粘贴抖音博主主页链接、短链接（v.douyin.com）、含链接的分享文本，或选择导出的 CSV / 每行一条的 TXT 文件（最多 2000 条、2 MB）。
      </p>

      <div class="file-picker-row">
        <input
          ref="fileInputRef"
          type="file"
          accept=".csv,.txt,text/csv,text/plain"
          class="sr-only"
          @change="handleFileChange"
        />
        <el-button @click="triggerFilePicker">选择 CSV / TXT 文件</el-button>
        <MetaPill v-if="selectedFileName" tone="neutral">
          {{ selectedFileName }} · {{ selectedEncoding.toUpperCase() }}
        </MetaPill>
      </div>

      <el-form label-position="top" @submit.prevent="handlePreview">
        <el-form-item label="链接或文件内容" :error="inputError">
          <el-input
            v-model="rawText"
            type="textarea"
            :rows="10"
            placeholder="每行粘贴一条博主链接，或直接粘贴 CSV 内容&#10;例如：https://www.douyin.com/user/MS4wLjABAAAA..."
          />
        </el-form-item>
      </el-form>
    </div>

    <!-- 步骤 2：预览（成员式列表行 + SegmentedPill 筛选） -->
    <div v-else-if="step === 2 && preview" class="step-body">
      <div class="preview-summary num-tabular">
        <MetaPill tone="success">新增 {{ preview.counts.new }}</MetaPill>
        <MetaPill>已存在 {{ preview.counts.exists }}</MetaPill>
        <MetaPill v-if="preview.counts.duplicate > 0">
          文件内重复 {{ preview.counts.duplicate }}
        </MetaPill>
        <MetaPill v-if="preview.counts.invalid > 0" tone="warning">
          无效 {{ preview.counts.invalid }}
        </MetaPill>
        <MetaPill v-if="preview.counts.error > 0" tone="danger">
          解析失败 {{ preview.counts.error }}
        </MetaPill>
      </div>

      <el-alert
        type="info"
        show-icon
        :closable="false"
        class="step-alert"
        title="已存在的博主将保留现有备注与启用状态；导入后不会自动下载，新增博主将在下次运行时下载全部历史作品。"
      />

      <div class="preview-filter-row">
        <SegmentedPill
          v-model="previewFilter"
          :items="previewFilterOptions"
          size="sm"
          role="radiogroup"
          aria-label="筛选预览结果"
        />
      </div>

      <ul class="preview-list">
        <li
          v-for="item in filteredPreviewItems"
          :key="`${item.line}-${item.input}`"
          class="preview-item"
        >
          <div class="preview-item-top">
            <span class="line-no num-tabular">#{{ item.line }}</span>
            <MetaPill :tone="previewStatusTone(item.status)">
              {{ previewStatusLabel(item.status) }}
            </MetaPill>
            <span class="preview-name truncate-1">
              {{ item.nickname || item.sec_user_id || item.input }}
            </span>
          </div>
          <div v-if="item.remark" class="preview-sub muted-text truncate-1">
            备注：{{ item.remark }} · {{ item.enabled ? '启用' : '停用' }}
          </div>
          <div
            v-if="item.message"
            class="preview-msg"
            :class="{ 'danger-text': item.status === 'error' || item.status === 'invalid' }"
          >
            {{ item.message }}
          </div>
        </li>
      </ul>
    </div>

    <!-- 步骤 3：导入结果 -->
    <div v-else-if="step === 3 && importResult" class="step-body">
      <el-alert
        :type="importResult.added > 0 ? 'success' : 'info'"
        show-icon
        :closable="false"
        class="step-alert"
        :title="`导入完成：成功新增 ${importResult.added} 位博主`"
        description="新增博主不会自动开始下载，下次定时任务或手动运行时会下载其全部历史作品。"
      />

      <ul class="preview-list">
        <li
          v-for="(item, idx) in importResult.results"
          :key="`${item.sec_user_id}-${idx}`"
          class="preview-item"
        >
          <div class="preview-item-top">
            <MetaPill :tone="resultStatusTone(item.status)">
              {{ resultStatusLabel(item.status) }}
            </MetaPill>
            <span class="preview-name mono-text truncate-1">{{ item.sec_user_id }}</span>
          </div>
          <div v-if="item.message" class="preview-msg muted-text">{{ item.message }}</div>
        </li>
      </ul>
    </div>

    <template #footer>
      <template v-if="step === 1">
        <el-button @click="onClose(false)">取消</el-button>
        <el-button type="primary" :loading="previewLoading" @click="handlePreview">
          下一步：预览
        </el-button>
      </template>

      <template v-else-if="step === 2">
        <el-button @click="step = 1">上一步</el-button>
        <el-button
          type="primary"
          :disabled="!preview || preview.counts.new === 0"
          :loading="commitLoading"
          @click="handleCommitImport"
        >
          确认导入 {{ preview?.counts.new ?? 0 }} 位博主
        </el-button>
      </template>

      <template v-else>
        <el-button @click="onClose(false)">完成</el-button>
        <el-button
          v-if="importResult && importResult.added > 0"
          type="primary"
          :loading="startingAdded"
          @click="runAddedSubscriptions"
        >
          立即下载新增博主
        </el-button>
      </template>
    </template>
  </AppDrawer>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '@/api/endpoints'
import { ApiRequestError, getErrorMessage } from '@/api/client'
import type {
  ImportCommitItem,
  ImportPreview,
  ImportPreviewStatus,
  ImportResult,
  ImportResultStatus,
} from '@/api/types'
import { readImportFile } from '@/utils/importFile'
import { notifyError, notifySuccess } from '@/utils/feedback'
import AppDrawer from './AppDrawer.vue'
import SegmentedPill, { type SegmentedPillItem } from '@/components/leibox/SegmentedPill.vue'
import MetaPill from '@/components/leibox/MetaPill.vue'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    mode?: 'add' | 'import'
  }>(),
  {
    mode: 'add',
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  imported: []
}>()

const router = useRouter()

const step = ref<1 | 2 | 3>(1)
const rawText = ref('')
const inputError = ref('')
const fileInputRef = ref<HTMLInputElement | null>(null)
const selectedFileName = ref('')
const selectedEncoding = ref<'utf-8' | 'gb18030'>('utf-8')

const previewLoading = ref(false)
const preview = ref<ImportPreview | null>(null)
const previewFilter = ref<'all' | 'new' | 'issue'>('all')

const commitLoading = ref(false)
const importResult = ref<ImportResult | null>(null)
const startingAdded = ref(false)

const drawerTitle = computed(() => (props.mode === 'import' ? '导入订阅清单' : '添加博主'))

const isDirty = computed(() => {
  if (step.value === 1) return rawText.value.trim().length > 0
  if (step.value === 2) return Boolean(preview.value && preview.value.counts.new > 0)
  return false
})

const previewFilterOptions = computed<SegmentedPillItem[]>(() => {
  if (!preview.value) return []
  return [
    { value: 'all', label: '全部', count: preview.value.items.length },
    { value: 'new', label: '新增', count: preview.value.counts.new },
    {
      value: 'issue',
      label: '异常',
      count: preview.value.counts.invalid + preview.value.counts.error,
    },
  ]
})

const filteredPreviewItems = computed(() => {
  if (!preview.value) return []
  if (previewFilter.value === 'new') {
    return preview.value.items.filter((i) => i.status === 'new')
  }
  if (previewFilter.value === 'issue') {
    return preview.value.items.filter((i) => i.status === 'invalid' || i.status === 'error')
  }
  return preview.value.items
})

function resetState() {
  step.value = 1
  rawText.value = ''
  inputError.value = ''
  selectedFileName.value = ''
  selectedEncoding.value = 'utf-8'
  preview.value = null
  previewFilter.value = 'all'
  importResult.value = null
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) resetState()
  },
)

function triggerFilePicker() {
  if (fileInputRef.value) {
    fileInputRef.value.value = ''
    fileInputRef.value.click()
  }
}

async function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement | null
  const file = input?.files?.[0]
  if (!file) return

  inputError.value = ''
  try {
    const decoded = await readImportFile(file)
    rawText.value = decoded.text
    selectedFileName.value = file.name
    selectedEncoding.value = decoded.encoding
  } catch (err) {
    inputError.value = getErrorMessage(err, '读取文件失败，请确认文件格式正确。')
  }
}

function previewStatusLabel(status: ImportPreviewStatus): string {
  switch (status) {
    case 'new':
      return '新增'
    case 'exists':
      return '已存在'
    case 'duplicate':
      return '重复'
    case 'invalid':
      return '无效'
    case 'error':
      return '解析失败'
  }
}

function previewStatusTone(
  status: ImportPreviewStatus,
): 'success' | 'neutral' | 'warning' | 'danger' {
  switch (status) {
    case 'new':
      return 'success'
    case 'exists':
    case 'duplicate':
      return 'neutral'
    case 'invalid':
      return 'warning'
    case 'error':
      return 'danger'
  }
}

function resultStatusLabel(status: ImportResultStatus): string {
  switch (status) {
    case 'added':
      return '已添加'
    case 'exists':
      return '已存在'
    case 'invalid':
      return '无效'
  }
}

function resultStatusTone(status: ImportResultStatus): 'success' | 'neutral' | 'warning' {
  switch (status) {
    case 'added':
      return 'success'
    case 'exists':
      return 'neutral'
    case 'invalid':
      return 'warning'
  }
}

async function handlePreview() {
  inputError.value = ''
  if (!rawText.value.trim()) {
    inputError.value = '请粘贴至少一条博主链接，或选择 CSV / TXT 文件。'
    return
  }

  previewLoading.value = true
  try {
    const res = await api.previewImportSubscriptions(rawText.value)
    preview.value = res
    previewFilter.value = 'all'
    step.value = 2
  } catch (err) {
    if (err instanceof ApiRequestError && err.fields?.text) {
      inputError.value = err.fields.text
    } else {
      inputError.value = getErrorMessage(err, '解析失败，请检查内容格式。')
    }
  } finally {
    previewLoading.value = false
  }
}

async function handleCommitImport() {
  if (!preview.value) return
  const toCommit: ImportCommitItem[] = preview.value.items
    .filter((i) => i.status === 'new' && i.sec_user_id)
    .map((i) => ({
      sec_user_id: i.sec_user_id!,
      nickname: i.nickname,
      remark: i.remark,
      enabled: i.enabled,
    }))

  if (toCommit.length === 0) return

  commitLoading.value = true
  try {
    const res = await api.importSubscriptions(toCommit)
    importResult.value = res
    step.value = 3
    if (res.added > 0) {
      notifySuccess(`成功导入 ${res.added} 位博主`)
      emit('imported')
    }
  } catch (err) {
    notifyError(getErrorMessage(err, '导入失败，请稍后重试。'))
  } finally {
    commitLoading.value = false
  }
}

async function runAddedSubscriptions() {
  if (!importResult.value) return
  const ids = importResult.value.results
    .filter((r) => r.status === 'added' && r.subscription_id !== null)
    .map((r) => r.subscription_id as number)
  if (ids.length === 0) return

  startingAdded.value = true
  try {
    const run = await api.createRun(ids)
    emit('update:modelValue', false)
    notifySuccess(`已为新增订阅创建任务 #${run.id}`)
    await router.push({ name: 'runs', query: { id: String(run.id) } })
  } catch (err) {
    notifyError(getErrorMessage(err, '启动下载任务失败，请稍后重试。'))
  } finally {
    startingAdded.value = false
  }
}

function onClose(val: boolean) {
  emit('update:modelValue', val)
}
</script>

<style scoped>
.steps-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 16px;
  font-size: 13px;
}

.step-pill {
  padding: 4px 10px;
  border-radius: 9999px;
  color: var(--app-text-muted);
  font-weight: 500;
}

.step-pill.active {
  background: var(--app-primary);
  color: var(--app-primary-fg);
  font-weight: 600;
}

.step-pill.done {
  background: var(--app-surface-muted);
  color: var(--app-text-secondary);
}

.step-sep {
  color: var(--app-text-muted);
}

.step-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.step-desc {
  margin: 0;
  line-height: 1.6;
}

.file-picker-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.preview-summary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.step-alert {
  margin: 0;
}

.preview-filter-row {
  display: flex;
  align-items: center;
}

.preview-list {
  list-style: none;
  margin: 0;
  padding: 6px;
  border: 1px solid var(--app-border);
  border-radius: 18px;
  background: var(--app-surface-muted);
  max-height: 48vh;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.preview-item {
  padding: 10px 12px;
  border-radius: 14px;
  background: var(--app-surface);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.preview-item-top {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.line-no {
  font-size: 12px;
  color: var(--app-text-muted);
  flex-shrink: 0;
}

.preview-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--app-text);
  min-width: 0;
  flex: 1;
}

.preview-sub,
.preview-msg {
  font-size: 12px;
}
</style>
