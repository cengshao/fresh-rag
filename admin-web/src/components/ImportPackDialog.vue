<script setup lang="ts">
/** 学校数据包导入：选择 zip → 校验预览 → 执行导入 → 展示结果与管理员密码。 */
import { computed, ref, watch } from 'vue'
import { CheckCircle2, Copy, FileArchive, Loader2, Upload } from 'lucide-vue-next'
import UiButton from '@/components/ui/UiButton.vue'
import UiModal from '@/components/ui/UiModal.vue'
import { api } from '@/lib/api'
import {
  createdAdmins, hasWarnings, PACK_STATUS_LABEL, sectionText, summarizeImport,
  validationHint, type PackImportResponse, type PackResult,
} from '@/lib/pack'
import { reportError, toast } from '@/lib/toast'
import { passwordProblem } from '@shared/validation'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'imported'): void
}>()

type Phase = 'pick' | 'preview' | 'done'

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const file = ref<File | null>(null)
const update = ref(false)
const adminPassword = ref('')
const loading = ref(false)
const phase = ref<Phase>('pick')
const response = ref<PackImportResponse | null>(null)
const dragOver = ref(false)

const totals = computed(() => summarizeImport(response.value))
const admins = computed(() => createdAdmins(response.value))

const STATUS_CLASS: Record<string, string> = {
  created: 'bg-teal-50 text-teal-700',
  updated: 'bg-brand-50 text-brand-600',
  skipped: 'bg-ink-900/5 text-slateish-500',
  failed: 'bg-red-50 text-red-600',
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) reset()
  },
)

function reset(): void {
  file.value = null
  update.value = false
  adminPassword.value = ''
  phase.value = 'pick'
  response.value = null
  dragOver.value = false
}

function applyFile(picked: File | null): void {
  if (!picked) return
  if (!picked.name.toLowerCase().endsWith('.zip')) {
    toast.error('只支持 .zip 数据包')
    return
  }
  if (picked.size > 200 * 1024 * 1024) {
    toast.error('数据包过大', '单个 zip 不能超过 200MB')
    return
  }
  if (!picked.size) {
    toast.error('文件是空的', '请重新导出数据包')
    return
  }
  file.value = picked
  phase.value = 'pick'
  response.value = null
}

function onPick(event: Event): void {
  const input = event.target as HTMLInputElement
  applyFile(input.files?.[0] || null)
}

function onDrop(event: DragEvent): void {
  dragOver.value = false
  applyFile(event.dataTransfer?.files?.[0] || null)
}

function humanSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

async function run(dryRun: boolean): Promise<void> {
  if (!file.value) {
    toast.error('请先选择 zip 数据包')
    return
  }
  if (adminPassword.value.trim()) {
    const problem = passwordProblem(adminPassword.value)
    if (problem) {
      toast.error('管理员初始密码不合规', problem)
      return
    }
  }
  const form = new FormData()
  form.append('file', file.value)
  form.append('dry_run', dryRun ? 'true' : 'false')
  form.append('update', update.value ? 'true' : 'false')
  form.append('admin_password', adminPassword.value)

  loading.value = true
  try {
    const res = await api.upload<PackImportResponse>('/admin/schools/import-pack', form)
    response.value = res
    phase.value = dryRun ? 'preview' : 'done'
    if (dryRun) {
      toast.info('校验完成', '确认无误后点击「开始导入」')
    } else {
      toast.success('导入完成')
      emit('imported')
    }
  } catch (err) {
    reportError(err, dryRun ? '校验失败' : '导入失败')
  } finally {
    loading.value = false
  }
}

async function copy(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text)
    toast.success('已复制')
  } catch {
    toast.error('复制失败，请手动选择文本')
  }
}

function rowTone(item: PackResult): string {
  return STATUS_CLASS[item.status] || STATUS_CLASS.skipped
}
</script>

<template>
  <UiModal v-model="visible" title="导入学校数据包" subtitle="先校验、后写入；管理员密码只在导入结果里出现一次" width="lg">
    <div class="space-y-4">
      <p class="rounded-lg bg-paper-soft px-3 py-2 text-[11px] leading-relaxed text-slateish-500">
        压缩包解压后应是「每所学校一个目录」，目录内包含
        <code class="rounded bg-white px-1">meta.json</code> 与可选的
        <code class="rounded bg-white px-1">departments.csv</code>、
        <code class="rounded bg-white px-1">dorms.csv</code>、
        <code class="rounded bg-white px-1">flow.json</code>、
        <code class="rounded bg-white px-1">map.json</code>、
        <code class="rounded bg-white px-1">faqs.csv</code>、
        <code class="rounded bg-white px-1">students.csv</code>。
        数据包里的 <code class="rounded bg-white px-1">admin</code> 只声明用户名，密码不落盘。
      </p>

      <!-- 选择文件 -->
      <label
        class="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed px-4 py-6 text-center transition"
        :class="dragOver ? 'border-brand-400 bg-brand-50/60' : 'border-paper-line bg-paper-soft/40 hover:border-brand-200'"
        @dragover.prevent="dragOver = true"
        @dragleave.prevent="dragOver = false"
        @drop.prevent="onDrop"
      >
        <input type="file" accept=".zip,application/zip" class="hidden" @change="onPick" />
        <FileArchive v-if="file" class="h-6 w-6 text-brand-500" />
        <Upload v-else class="h-6 w-6 text-slateish-400" />
        <span v-if="file" class="text-[13px] font-medium text-ink-900">{{ file.name }}</span>
        <span v-if="file" class="num text-xs text-slateish-500">{{ humanSize(file.size) }}</span>
        <span v-else class="text-[12px] text-slateish-500">点击选择或拖拽 zip 到此处</span>
      </label>

      <div class="grid gap-3 sm:grid-cols-2">
        <label class="flex items-start gap-2 rounded-lg border border-paper-line px-3 py-2.5">
          <input v-model="update" type="checkbox" class="mt-0.5" />
          <span>
            <span class="block text-[12px] font-medium text-ink-800">覆盖已存在的学校</span>
            <span class="block text-xs text-slateish-500">不勾选时已存在的学校整体跳过</span>
          </span>
        </label>
        <label class="block rounded-lg border border-paper-line px-3 py-2.5">
          <span class="mb-1 block text-[12px] font-medium text-ink-800">管理员初始密码</span>
          <input
            v-model="adminPassword"
            class="field py-1 text-[12px]"
            maxlength="64"
            placeholder="留空则随机生成"
            autocomplete="new-password"
          />
        </label>
      </div>

      <!-- 结果 -->
      <div v-if="response" class="space-y-2">
        <div class="flex flex-wrap items-center gap-3 rounded-lg bg-paper-soft px-3 py-2 text-xs text-slateish-500">
          <span>数据包 {{ response.packages }} 所</span>
          <span>文件 {{ response.files }} 个</span>
          <span>新增 {{ totals.created }}</span>
          <span>更新 {{ totals.updated }}</span>
          <span>跳过 {{ totals.skipped }}</span>
          <span :class="totals.failed ? 'text-red-600' : ''">失败 {{ totals.failed }}</span>
          <span class="ml-auto">{{ response.dry_run ? '仅校验，未写库' : '已写入数据库' }}</span>
        </div>

        <div
          v-for="item in response.results"
          :key="item.code"
          class="rounded-lg border border-paper-line px-3 py-2.5"
        >
          <div class="flex flex-wrap items-center gap-2">
            <span class="rounded px-1.5 py-0.5 text-[10px] font-medium" :class="rowTone(item)">
              {{ PACK_STATUS_LABEL[item.status] }}
            </span>
            <span class="text-[13px] font-medium text-ink-900">{{ item.name || item.code }}</span>
            <span class="num text-xs text-slateish-500">{{ item.code }}</span>
            <span v-if="hasWarnings(item)" class="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] text-amber-700">
              有待确认项
            </span>
          </div>
          <p class="mt-1 text-xs text-slateish-500">{{ validationHint(item) }}</p>
          <div class="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-slateish-500">
            <span v-for="(section, name) in item.sections" :key="name" class="num">
              {{ name }} {{ sectionText(section) || '—' }}
            </span>
          </div>
          <p v-for="err in item.errors.slice(0, 3)" :key="err" class="mt-1 text-[11px] text-red-500">
            {{ err }}
          </p>
        </div>

        <div v-if="admins.length" class="rounded-xl border border-amber-100 bg-amber-50/70 px-3 py-3">
          <p class="text-[12px] font-medium text-amber-800">本次创建的管理员（密码仅显示一次）</p>
          <div
            v-for="admin in admins"
            :key="admin.username"
            class="mt-2 flex flex-wrap items-center gap-2 text-[12px] text-ink-900"
          >
            <CheckCircle2 class="h-3.5 w-3.5 text-teal-600" />
            <span class="num">{{ admin.code }}</span>
            <span class="num font-medium">{{ admin.username }}</span>
            <span class="num">/ {{ admin.password }}</span>
            <span v-if="admin.generated" class="rounded bg-white px-1.5 py-0.5 text-[10px] text-amber-700">随机生成</span>
            <button class="btn-outline !py-0.5 text-[10px]" @click="copy(`${admin.username} / ${admin.password}`)">
              <Copy class="h-3 w-3" />
              复制
            </button>
          </div>
          <p class="mt-2 text-[10px] text-amber-700">首次登录会强制修改密码，请及时转交。</p>
        </div>
      </div>
    </div>

    <template #footer>
      <UiButton variant="ghost" @click="visible = false">关闭</UiButton>
      <UiButton v-if="phase === 'pick'" :loading="loading" variant="outline" @click="run(true)">
        <template #icon><Loader2 v-if="loading" class="h-3.5 w-3.5 animate-spin" /></template>
        校验数据包
      </UiButton>
      <UiButton v-else-if="phase === 'preview'" :loading="loading" @click="run(false)">
        开始导入
      </UiButton>
      <UiButton v-else :loading="loading" variant="outline" @click="reset">再导一批</UiButton>
    </template>
  </UiModal>
</template>
